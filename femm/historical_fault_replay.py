#!/usr/bin/env python3
"""Offline replay of the one explicitly allowlisted pre-WST FEMM result."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests/fixtures/historical-fault-45641343638"
RUN_ID = 45641343638
SOURCE_SHA = "d1dc05cba370ed4a9b5ecd953b75466c4e5667b8"
ARCHIVE_SHA = "7910a64633eaefa0bb27ae92551e1074fb0f20f1dbb862c2357762496c1dfdbc"


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unpack_fixture(destination, archive=None, manifest=None):
    archive = archive or FIXTURE / "raw.zip"
    manifest = manifest or FIXTURE / "provenance.json"
    meta = json.loads(manifest.read_text(encoding="utf-8"))
    assert meta["schema"] == "ipb-frozen-raw-fixture-v1"
    assert meta["run_id"] == RUN_ID and meta["source_commit_sha"] == SOURCE_SHA
    assert meta["artifact_id"] == 15034794516 and meta["artifact_name"] == "ipb-femm-result-9"
    assert meta["run_conclusion"] == "success"
    assert digest(archive.read_bytes()) == meta["archive_sha256"] == ARCHIVE_SHA, "Historical archive digest mismatch"
    with zipfile.ZipFile(archive) as zipped:
        names = zipped.namelist()
        assert len(names) == len(set(names)) and set(names) == set(meta["files"])
        assert all(Path(name).name == name and not name.startswith(".") for name in names)
        contents = {name: zipped.read(name) for name in names}
    assert all(digest(data) == meta["files"][name] for name, data in contents.items()), "Historical member digest mismatch"
    destination.mkdir(parents=True, exist_ok=False)
    for name, data in contents.items():
        (destination / name).write_bytes(data)
    return meta


def check(case, historical=False):
    args = [sys.executable, str(ROOT / "femm/process.py"), "--dir", str(case), "--check-only"]
    if historical:
        args += ["--historical-run", str(RUN_ID)]
    return subprocess.run(args, text=True, capture_output=True, check=False)


def replay(out):
    out.mkdir(parents=True, exist_ok=False)
    raw = out / "original"
    meta = unpack_fixture(raw)
    standard = check(raw)
    assert standard.returncode != 0 and "require FEMM weighted stress tensor outputs" in standard.stderr, \
        "Modern validation must reject the missing WST, not an unrelated error"
    historical = check(raw, historical=True)
    assert historical.returncode == 0, historical.stdout + historical.stderr
    assert "Historical Lorentz-only result" in historical.stdout
    changed = out / "changed-result"
    shutil.copytree(raw, changed)
    path = changed / "ipb_result.json"
    result = json.loads(path.read_text(encoding="utf-8"))
    result["result"]["regions"][0]["P_W_per_m"] += 1
    path.write_text(json.dumps(result), encoding="utf-8")
    tampered = check(changed, historical=True)
    assert tampered.returncode != 0 and "Historical archive identity mismatch" in tampered.stderr
    report = dict(run_id=RUN_ID, archive_sha256=meta["archive_sha256"],
                  modern_missing_WST_rejected=True, historical_replay_passed=True,
                  changed_result_rejected=True, network_access_required=False)
    (out / "replay.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    replay(parser.parse_args().out)
