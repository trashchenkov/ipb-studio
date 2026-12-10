"""Replay one archived interval from two original ZIPs. No network or solver required."""
import argparse
import json
from pathlib import Path
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "femm"))
import kg_courant_fields as local
import kg_courant_log as logged
import kg_restart_fields as restart
import openfoam_kg_directional as study
import openfoam_kg_directional_source as source
from workflow_artifacts import extract_checked, timestamp


def audit(metadata, archives, work):
    run, job = metadata["run"], metadata["job"]
    assert metadata["repository"] == source.REPOSITORY
    assert run["name"] == source.WORKFLOW and run["path"] == source.WORKFLOW_PATH
    assert run["head_branch"] == "main" and run["event"] == "workflow_dispatch"
    assert run["url"] == source.source_url(run, repo=source.REPOSITORY)
    assert job["conclusion"] == "success"
    level, end = metadata["level"], metadata["end_freefall"]
    assert level in study.LEVELS and type(end) is int and end in range(30, 511, 30)
    items = metadata["artifacts"]
    assert len(items) == 2 and items[0]["id"] != items[1]["id"]
    for kind, artifact in zip(("checkpoint", "report"), items):
        name = f"kg-directional-{kind}-{level}-{end}-a{run['run_attempt']}"
        assert artifact["name"] == name and artifact["id"] > 0
        assert timestamp(job["started_at"]) <= timestamp(artifact["created_at"]) <= timestamp(job["completed_at"])
        archive = archives / (name + ".zip")
        assert archive.stat().st_size == artifact["size_in_bytes"]
        extract_checked(archive, work / kind, artifact["digest"])
    case, report = work / "checkpoint", work / "report"
    result = study.replay(case)
    assert result == study.gs.read(report / "result.json")
    assert result["level"] == level and result["end_freefall"] == end
    assert (case / "checkpoint-field.npz").read_bytes() == (report / "field.npz").read_bytes()
    receipt = study.gs.read(report / "receipt.json")
    assert receipt["checkpoint"] == dict(level=level, end=end, run=run["id"],
                                         attempt=run["run_attempt"], sha=run["head_sha"],
                                         id=items[0]["id"], digest=items[0]["digest"])
    assert receipt["advanced"] is True and receipt["previous"]["end"] == end - study.STAGE
    details = {}
    if end > study.STAGE:
        previous, proof = receipt["previous"], study.gs.read(report / "input.json")
        assert proof["zip_sha256_verified"] is True
        assert proof["level"] == previous["level"] == level
        assert proof["end_freefall"] == previous["end"]
        assert proof["producing_run_id"] == previous["run"]
        assert proof["producing_run_attempt"] == previous["attempt"]
        assert proof["producing_commit_sha"] == previous["sha"]
        assert proof["consuming_run_url"] == run["url"]
        for key in ("id", "digest"):
            assert proof["artifact"][key] == previous[key]
        parent = case / "history" / f"checkpoint-{previous['end']}.json"
        paths = [p for p in study.gs.read(parent)["manifest"] if p.split("/")[0][0].isdigit()
                 and p.split("/")[0] != "0"]
        details = dict(pressure_anchor=result["stages"][-1]["pressure_anchor"],
                       previous_checkpoint_sha256=study.temporal.file_hash(parent),
                       unchanged_saved_files=len(paths))
    fields, co, cells = restart.verify(case), logged.summarize(case), local.summarize(case)
    assert fields["steps"] == co["full_history"]["samples"]
    assert fields["saved_times"] == len(cells["snapshots"]) == end // 10
    assert co["last_20_freefall"]["samples"] == result["actual_steps"]["samples"]
    sha = study.temporal.file_hash
    return dict(schema="ipb-kg-interval-review-v1", checkpoint_sha256=sha(case / "checkpoint.json"),
                manifest_files=len(study.gs.read(case / "checkpoint.json")["manifest"]),
                result_sha256=sha(report / "result.json"), field_sha256=sha(report / "field.npz"),
                receipt=receipt, snapshots=result["snapshots"], checks=result["checks"],
                complete=result["complete"], native=result["native_wall_gradient"], restart=fields,
                logged_Courant=co, reconstructed_Courant=cells, **details)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True, help="Archived source.json")
    parser.add_argument("--archives", type=Path, required=True, help="Folder containing both ZIP files")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        summary = audit(study.gs.read(args.source), args.archives, Path(tmp))
    print(json.dumps(summary, indent=2, allow_nan=False))
