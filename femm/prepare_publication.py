#!/usr/bin/env python3
"""Pin legacy publication inputs to one successful, still-current attempt."""
import argparse
import json
import os
from pathlib import Path
import tempfile

import workflow_artifacts as wa

RESULT_WORKFLOWS = {
    "femm.yml": "Calculate IPB using FEMM (Windows)",
    "agrawal-outdoor.yml": "Calculate Agrawal outdoor heating (FEMM)",
    "four-angle-pilot.yml": "Four-angle IPB electromagnetic pilot",
    "four-angle-triangle.yml": "Four-angle IPB triangle pilot",
}
NETWORK_WORKFLOWS = {
    "shell-network.yml": "IPB arbitrary-geometry shell network",
    "return-network.yml": "IPB arbitrary-geometry metallic return network",
}
PILOTS = {RESULT_WORKFLOWS[name] for name in ("four-angle-pilot.yml", "four-angle-triangle.yml")}


def check_result_run(run, repo):
    wa.check_source(run, repo, RESULT_WORKFLOWS)
    assert run["event"] == "workflow_dispatch" or run["name"] in PILOTS, "Unexpected result publication event"
    return run


def result_artifact_name(run):
    if run["name"] == RESULT_WORKFLOWS["agrawal-outdoor.yml"]:
        return f"ipb-femm-outdoor-{wa.positive_integer(run['id'])}"
    return f"ipb-femm-result-{wa.positive_integer(run['run_number'])}"


def download_source(kind, run, repo, available, stage):
    if kind == "results":
        check_result_run(run, repo)
        return [wa.download_attempt_artifact(run, repo, available, result_artifact_name(run), stage / "result")]
    import publish_network as publisher
    publisher.check_run(run, repo)
    selected = [wa.download_attempt_artifact(run, repo, available, "network-inputs", stage / "inputs")]
    names = publisher.expected_cases(run, stage)
    # Select every result before downloading any: an expired/incomplete run
    # cannot masquerade as a complete archive just because its inputs survive.
    for name in names:
        wa.select_attempt_artifact(run, repo, available, "network-" + name)
    for name in names:
        selected.append(wa.download_attempt_artifact(run, repo, available, "network-" + name, stage / ("network-" + name)))
    return selected


def prepare(kind, repo, metadata, source, *, event=None, run_id=None):
    assert kind in ("results", "network")
    workflows = RESULT_WORKFLOWS if kind == "results" else NETWORK_WORKFLOWS
    explicit = event is not None or run_id is not None
    assert not source.exists(), f"Refusing to replace downloaded evidence: {source}"
    source.parent.mkdir(parents=True, exist_ok=True)
    metadata.parent.mkdir(parents=True, exist_ok=True)
    for run in wa.source_candidates(repo, workflows, event=event, run_id=run_id):
        if event is None:
            run = wa.exact_attempt(run, repo)
        wa.check_source(run, repo, workflows)
        try:
            wa.require_current(run, repo)
            available = wa.list_artifacts(repo, run["id"])
            with tempfile.TemporaryDirectory(prefix="ipb-publication-", dir=source.parent) as directory:
                stage = Path(directory) / "incoming"
                stage.mkdir()
                selection = download_source(kind, run, repo, available, stage)
                # A new attempt may have started while large artifacts were downloading.
                wa.require_current(run, repo)
                stage.replace(source)
        except (wa.SupersededAttempt, wa.ArtifactUnavailable) as exc:
            if explicit:
                raise
            print(f"Skipping unavailable source {run['id']} attempt {run['run_attempt']}: {exc}", flush=True)
            continue
        metadata.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
        wa.write_selection(metadata, run, selection)
        wa.output("run_id", run["id"])
        wa.output("run_attempt", run["run_attempt"])
        wa.output("ready", "true")
        print(f"Selected {kind} run {run['id']} attempt {run['run_attempt']} with {len(selection)} immutable artifacts", flush=True)
        return run
    raise wa.ArtifactUnavailable("No current successful run with a complete, unexpired publication bundle; re-run all jobs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=("results", "network"))
    parser.add_argument("--repo", required=True)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--source-run", default="")
    args = parser.parse_args()
    event = None
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_run":
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    run_id = int(args.source_run) if args.source_run else None
    try:
        prepare(args.kind, args.repo, args.metadata, args.source, event=event, run_id=run_id)
    except wa.SupersededAttempt as exc:
        wa.output("ready", "false")
        print(str(exc), flush=True)
        if "GITHUB_STEP_SUMMARY" in os.environ:
            with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as stream:
                stream.write(str(exc) + ". The newer attempt owns publication.\n")


if __name__ == "__main__":
    main()
