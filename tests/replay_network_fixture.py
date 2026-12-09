#!/usr/bin/env python3
"""Replay the retained real network envelope without an expiring download."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import platform
import stat
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
PROVENANCE = ROOT / "tests/fixtures/cli-network-48099657516.json"


def unpack(destination):
    meta = json.loads(PROVENANCE.read_text(encoding="utf-8"))
    assert meta["schema"] == "ipb-offline-calculation-fixture-v1"
    assert meta["run_id"] == 48099657516 and meta["artifact_id"] == 16185911202
    assert meta["source_commit_sha"] == "d69629f09c4847cbd62b67884f52335e39e6984c"
    assert meta["source_status"] == "completed" and meta["source_conclusion"] == "success"
    assert meta["archive_file"] == "cli-network-48099657516.zip"
    archive = PROVENANCE.parent / meta["archive_file"]
    assert archive.stat().st_size == meta["archive_bytes"]
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == meta["archive_sha256"]
    with zipfile.ZipFile(archive) as source:
        entries = source.infolist()
        assert len(entries) == meta["file_count"]
        assert sum(entry.file_size for entry in entries) == meta["uncompressed_bytes"]
        for entry in entries:
            path = PurePosixPath(entry.filename)
            assert not path.is_absolute() and ".." not in path.parts and "\\" not in entry.filename
            assert not stat.S_ISLNK(entry.external_attr >> 16)
        destination.mkdir(parents=True, exist_ok=False)
        source.extractall(destination)
    manifest = json.loads((destination / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["status"] == "verified" and manifest["kind"] == "femm_shell_network"
    assert manifest["request_sha256"] == meta["request_sha256"]
    assert manifest["result_sha256"] == meta["result_sha256"]
    return meta


def replay(destination, report=False):
    meta = unpack(destination)
    result = dict(architecture=platform.machine(), system=platform.system(),
                  python=platform.python_version(), source_run_id=meta["run_id"],
                  fixture_sha256=meta["archive_sha256"])
    for action in (("verify", "report") if report else ("verify",)):
        command = [sys.executable, str(ROOT / "femm/ipb_cli.py"), action, "--out", str(destination)]
        process = subprocess.run(command, cwd=ROOT, text=True, encoding="utf-8", capture_output=True)
        if process.returncode:
            sys.stderr.write(process.stderr)
            sys.stderr.write(process.stdout)
            raise RuntimeError(f"ipb_cli {action} failed: {process.returncode}")
        output = json.loads(process.stdout)
        assert output["status"] == "verified" and output["kind"] == "femm_shell_network"
        assert output["request_sha256"] == meta["request_sha256"]
        assert output["result_sha256"] == meta["result_sha256"]
        if action == "report":
            assert output["pages"] >= 3 and output["report_path"] == "report.pdf"
            assert hashlib.sha256((destination / "report.pdf").read_bytes()).hexdigest() == output["report_sha256"]
        result[action] = output
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--report", action="store_true")
    args = parser.parse_args()
    print(json.dumps(replay(args.out.resolve(), args.report), ensure_ascii=False, indent=2))
