"""Byte reproducibility of real archived reports, including thermal images.

Each pass starts a new interpreter and moves both inputs and outputs.  The
clock, timezone, hash seed and SOURCE_DATE_EPOCH differ deliberately.  No
solver, network request, historical PDF rewrite or new binary fixture is used.
"""
import datetime
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
PDF_AVAILABLE = all(importlib.util.find_spec(m) for m in
                    ("reportlab", "matplotlib", "numpy", "scipy", "PIL", "fitz"))
# A fixed test generator revision, independent of an uncommitted checkout.
GENERATOR_SHA = "0123456789abcdef0123456789abcdef01234567"


def render_samples(destination):
    import report_pdf as p
    import report_network_pdf as network_pdf
    import report_shell_network_thermal as thermal_pdf
    import publish_network as networks
    import publish_shell_network_thermal as thermals
    from source_provenance import source_url

    inputs = destination / "inputs"
    outputs = destination / "pdf"
    outputs.mkdir(parents=True)
    samples = {}

    def copied(relative):
        source = ROOT / relative
        target = inputs / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if source.is_dir():
            shutil.copytree(source, target)
        else:
            shutil.copyfile(source, target)
        return target

    def record(name, source, **metadata):
        samples[name] = dict(source_sha256=p.digest(source), **metadata)

    femm_entries = p.read(ROOT / "results/index.json")["runs"]
    for name, run in (("legacy-femm", 45601266752), ("attempt-femm", 48226157436)):
        entry = next(e for e in femm_entries if e["run_id"] == run)
        source = copied(entry["path"])
        data = p.prepare_femm(p.read(source), entry)
        p.render_report(data, source, entry["path"], outputs / (name + ".pdf"),
                        run, None, GENERATOR_SHA)
        record(name, source, run_id=run, provenance=data["provenance"])

    relative = "studies/distributed-thermal"
    entry = next(e for e in p.read(ROOT / relative / "index.json")["entries"]
                 if e["id"] == "run-48095778289/circular-custom")
    folder = copied(str(Path(relative) / entry["id"]))
    source = folder / "result.json"
    data = p.prepare_distributed(p.read(source), entry)
    p.render_report(data, source, str(Path(relative) / entry["path"]),
                    outputs / "distributed.pdf", entry["run_id"], entry["case"], GENERATOR_SHA)
    record("distributed", source, run_id=entry["run_id"], provenance=data["provenance"])

    relative = "studies/networks"
    entry = next(e for e in p.read(ROOT / relative / "index.json")["entries"]
                 if e["id"] == "run-48225410715/attempt-1/circular-open-middle")
    folder = copied(str(Path(relative) / entry["id"]))
    result, raws = networks.read_publication(inputs / relative, entry)
    source = folder / "result.json"
    network_pdf.render(entry, result, raws, source, str(Path(relative) / entry["path"]),
                       outputs / "network.pdf", GENERATOR_SHA)
    record("network", source, run_id=entry["run_id"], provenance=entry)

    relative = "studies/shell-network-thermal"
    entry = next(e for e in p.read(ROOT / relative / "index.json")["entries"]
                 if e["id"] == "run-48217775495/user")
    folder = copied(str(Path(relative) / entry["id"]))
    result = thermals.read_publication(inputs / relative, entry)
    source = folder / "result.json"
    payload = destination / "thermal-payload"
    history = result["history"][-1]
    # The compact publication retains precisely the raw direct sections and
    # final NPZ meshes needed by the renderer.  Restore their original layout.
    for k, section in enumerate(history["sections"], 1):
        direct = payload / "iterations" / f"{history['iteration']:03d}" / section["direct"]["source"]
        direct.parent.mkdir(parents=True)
        shutil.copyfile(folder / f"{k:03d}/section.json", direct)
        final = payload / "final" / f"{k:03d}"
        for part, name in (("abc", "thermal-field.npz"), ("return", "return-field.npz")):
            target = final / part / "thermal-field.npz"
            target.parent.mkdir(parents=True)
            shutil.copyfile(folder / f"{k:03d}" / name, target)
    hashes = dict(request_sha256=p.digest(folder / "request.json"),
                  result_sha256=p.digest(source), source_commit_sha=entry["source_commit_sha"])
    public = dict(local=False, run_id=entry["run_id"], run_attempt=entry["run_attempt"],
                  source_run_url=source_url(entry,repo="trashchenkov/ipb-studio"),
                  source_provenance_version=2,created_at=entry["created_at"],**hashes)
    local = dict(local=True, local_id="local-" + hashes["request_sha256"][:16], **hashes)
    for name, meta in (("thermal-public", public), ("thermal-local", local)):
        images = destination / (name + "-images")
        images.mkdir()
        thermal_pdf.render(meta, result, source, "payload/final/result.json",
                           outputs / (name + ".pdf"), GENERATOR_SHA, payload, images)
        record(name, source, kind=entry["kind"], provenance=meta)
    (destination / "samples.json").write_text(json.dumps(samples, ensure_ascii=False), encoding="utf-8")


def render_at_clock(destination, iso_clock):
    epoch = datetime.datetime.fromisoformat(iso_clock).timestamp()
    real_datetime, real_date = datetime.datetime, datetime.date

    class FixedDateTime(real_datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(epoch, tz)

        @classmethod
        def utcnow(cls):
            return cls.fromtimestamp(epoch, datetime.timezone.utc).replace(tzinfo=None)

    class FixedDate(real_date):
        @classmethod
        def today(cls):
            return FixedDateTime.now().date()

    if hasattr(time, "tzset"):
        time.tzset()
    with patch("datetime.datetime", FixedDateTime), patch("datetime.date", FixedDate), \
            patch("time.time", return_value=epoch):
        render_samples(destination)


@unittest.skipUnless(PDF_AVAILABLE, "PDF report runtime")
class PDFDeterminismTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.roots = [Path(cls.temp.name) / "first", Path(cls.temp.name) / "different-path/second"]
        settings = (("2037-02-03T04:05:06+00:00", "UTC", "0", "17"),
                    ("2042-11-12T13:14:15+00:00", "Europe/Moscow", "1893456000", "83"))
        for root, (clock, zone, epoch, seed) in zip(cls.roots, settings):
            env = dict(os.environ, TZ=zone, SOURCE_DATE_EPOCH=epoch, PYTHONHASHSEED=seed,
                       MPLCONFIGDIR=str(root / "matplotlib"), OPENBLAS_NUM_THREADS="1")
            run = subprocess.run([sys.executable, str(Path(__file__).resolve()),
                                  "--render-fixtures", str(root), clock],
                                 cwd=ROOT, env=env, capture_output=True, text=True, timeout=180)
            if run.returncode:
                raise AssertionError("PDF fixture rendering failed:\n" + run.stdout + run.stderr)
        cls.samples = json.loads((cls.roots[0] / "samples.json").read_text(encoding="utf-8"))

    def document(self, name):
        import fitz
        return fitz.open(self.roots[0] / "pdf" / (name + ".pdf"))

    def test_identical_bytes_across_processes_clocks_and_paths(self):
        self.assertEqual(set(self.samples), {"legacy-femm", "attempt-femm", "distributed", "network",
                                             "thermal-public", "thermal-local"})
        for name in self.samples:
            with self.subTest(report=name):
                a, b = [(root / "pdf" / (name + ".pdf")).read_bytes() for root in self.roots]
                self.assertEqual(a, b, f"{name}: {hashlib.sha256(a).hexdigest()} != {hashlib.sha256(b).hexdigest()}")
                with self.document(name) as document:
                    self.assertFalse(document.metadata["creationDate"])
                    self.assertFalse(document.metadata["modDate"])
                    text = "\n".join(page.get_text() for page in document)
                    self.assertNotIn("Дата формирования отчёта", text)
                    self.assertNotIn("2037-02-03", text)
                    self.assertNotIn("2042-11-12", text)
                    self.assertNotIn(str(self.roots[0]), text)

    def test_saved_source_dates_hashes_and_attempts_are_preserved(self):
        for name, sample in self.samples.items():
            with self.subTest(report=name), self.document(name) as document:
                text = "\n".join(page.get_text() for page in document)
                compact = re.sub(r"\s+", "", text)
                provenance = sample["provenance"]
                self.assertIn(sample["source_sha256"], compact)
                self.assertIn(GENERATOR_SHA, compact)
                if provenance.get("created_at"):
                    self.assertIn("Время исходного запуска:", text)
                    self.assertIn(provenance["created_at"], compact)
                else:
                    self.assertNotIn("Время исходного запуска:", text)
                if provenance.get("source_commit_sha"):
                    self.assertIn(provenance["source_commit_sha"], compact)
                if "run_id" in sample:
                    self.assertIn(str(sample["run_id"]), compact)
                if name in ("attempt-femm", "network"):
                    attempt = provenance.get("workflow_run_attempt", provenance.get("run_attempt"))
                    self.assertIn("Попыткаисходногозапуска" + str(attempt), compact)
                    links = [link.get("uri") for page in document for link in page.get_links()]
                    cloud_links=[url for url in links if url and "/actions/runs/" in url]
                    self.assertTrue(cloud_links)
                    self.assertEqual(set(cloud_links),{f"https://github.com/trashchenkov/ipb-studio/actions/runs/{sample['run_id']}/attempts/{attempt}"})
                if name == "legacy-femm":
                    self.assertNotIn("Попытка исходного запуска", text)
                    self.assertIn("не записан в архиве", text)

    def test_local_and_published_thermal_reports_keep_exact_origins(self):
        import report_local
        import report_shell_network_thermal
        for name in ("thermal-public", "thermal-local"):
            sample = self.samples[name]
            meta = sample["provenance"]
            ident, _ = report_shell_network_thermal.report_identity(meta)
            with self.subTest(report=name):
                pages = report_local.check_pdf(self.roots[0] / "pdf" / (name + ".pdf"),
                         meta["request_sha256"], meta["result_sha256"], ident, sample["kind"],
                         publication=None if meta["local"] else meta)
                self.assertGreaterEqual(pages, 6)
        self.assertNotEqual((self.roots[0] / "pdf/thermal-public.pdf").read_bytes(),
                            (self.roots[0] / "pdf/thermal-local.pdf").read_bytes())


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "--render-fixtures":
        render_at_clock(Path(sys.argv[2]), sys.argv[3])
    else:
        unittest.main()
