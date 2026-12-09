#!/usr/bin/env python3
"""Obtain real CLI envelopes from one successful smoke for PDF/browser replay."""
import argparse
import json
import os
from pathlib import Path

import workflow_artifacts as artifacts

KINDS = dict(zip(artifacts.MODES, (
    "femm_harmonic", "femm_harmonic_fault", "femm_lumped_thermal",
    "femm_distributed_thermal", "femm_shell_network", "femm_return_network",
    "femm_shell_network_thermal", "femm_return_network_thermal")))
THERMAL = ("network-thermal", "return-network-thermal")


def prepare(repo, root, metadata, *, event=None, run_id=None, thermal_only=False, archive=None):
    modes = THERMAL if thermal_only else artifacts.MODES
    run, available = artifacts.smoke_source(repo, modes, event=event, run_id=run_id)
    root.mkdir(parents=True, exist_ok=False)
    selection = []
    for mode in modes:
        dest = root / mode
        selection.append(artifacts.download_attempt_artifact(run, repo, available, "cli-" + mode, dest))
        manifest = json.loads((dest / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["schema"] == "ipb-calculation-envelope-v1" and manifest["status"] == "verified"
        assert manifest["kind"] == KINDS[mode]
        assert manifest["source_version"]["repository_commit_sha"] == run["head_sha"]
    # Downloads use immutable IDs, and every selected record belongs to one
    # attempt. A rerun starting during replay supersedes the whole selection.
    artifacts.require_current_smoke(run, repo)
    metadata.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    metadata.with_name("source-artifacts.json").write_text(json.dumps(dict(
        schema="ipb-workflow-artifact-selection-v1", run_id=run["id"], run_attempt=run["run_attempt"],
        source_commit_sha=run["head_sha"], modes=list(modes), artifacts=selection), indent=2) + "\n", encoding="utf-8")
    if archive is not None:
        assert set(THERMAL) <= set(modes)
        import publish_shell_network_thermal as publisher
        entries = publisher.publish_cases(run, [(mode, root / mode) for mode in THERMAL], archive, repo)
        assert {e["kind"] for e in entries} == {KINDS[mode] for mode in THERMAL}
        assert len(entries) == 2
        for entry in entries:
            assert publisher.read_publication(archive, entry)["converged"]
    artifacts.require_current_smoke(run, repo)
    artifacts.output("ready", "true")
    print(f"Selected real smoke {run['id']} attempt {run['run_attempt']} at {run['head_sha']}: " + ", ".join(modes), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--source-run", default="")
    parser.add_argument("--thermal-only", action="store_true")
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    event = None
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_run":
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    run_id = int(args.source_run) if args.source_run else None
    try:
        prepare(args.repo, args.root, args.metadata, event=event, run_id=run_id,
                thermal_only=args.thermal_only, archive=args.archive)
    except artifacts.SupersededAttempt as exc:
        artifacts.output("ready", "false")
        print(str(exc), flush=True)
        if "GITHUB_STEP_SUMMARY" in os.environ:
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
                stream.write(str(exc) + ". The completed rerun will trigger its own replay.\n")


if __name__ == "__main__":
    main()
