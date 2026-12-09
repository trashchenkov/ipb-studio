"""Exercise provenance against a real Git worktree, including generated CI files."""
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "femm"))
import ipb_cli as cli


class SourceVersionTests(unittest.TestCase):
    def test_generated_ci_workspaces_do_not_hide_source_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            repo = Path(directory)
            shutil.copyfile(ROOT / ".gitignore", repo / ".gitignore")
            (repo / "femm").mkdir()
            source = repo / "femm/solver.py"
            source.write_text("version = 1\n", encoding="utf-8")
            subprocess.run(["git", "init", "--quiet", str(repo)], check=True)
            subprocess.run(["git", "add", "."], cwd=repo, check=True)
            subprocess.run(["git", "-c", "user.name=Provenance test", "-c",
                            "user.email=test@example.invalid", "commit", "--quiet", "-m", "baseline"],
                           cwd=repo, check=True)
            sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
            with patch.object(cli, "REPO", repo):
                directories = ("bundle", "input-bundle", "verified", "calculation", "cases",
                               "reports", "previews", "browser", "browser-archive",
                               "historical-replay", "report-previews")
                metadata = ("run-meta.json", "source-meta.json", "source-artifacts.json",
                            "artifact-selection.json")
                for name in directories:
                    folder = repo / name
                    folder.mkdir()
                    (folder / "manifest.json").write_text("{}\n", encoding="utf-8")
                for name in metadata:
                    (repo / name).write_text("{}\n", encoding="utf-8")
                self.assertEqual(cli.source_version(), {
                    "repository_commit_sha": sha, "working_tree_dirty": False})

                source.write_text("version = 2\n", encoding="utf-8")
                self.assertTrue(cli.source_version()["working_tree_dirty"])
                subprocess.run(["git", "checkout", "--", "femm/solver.py"], cwd=repo, check=True)
                self.assertFalse(cli.source_version()["working_tree_dirty"])

                # These names are only temporary at the repository root. Source
                # and fixture files with the same names must remain visible.
                for name in directories:
                    with self.subTest(source_directory=name):
                        folder = repo / "femm" / name
                        folder.mkdir()
                        nested = folder / "new_case.py"
                        nested.write_text("version = 1\n", encoding="utf-8")
                        self.assertTrue(cli.source_version()["working_tree_dirty"])
                        nested.unlink()
                        folder.rmdir()
                        self.assertFalse(cli.source_version()["working_tree_dirty"])
                for name in metadata:
                    with self.subTest(source_metadata=name):
                        nested = repo / "femm" / name
                        nested.write_text("{}\n", encoding="utf-8")
                        self.assertTrue(cli.source_version()["working_tree_dirty"])
                        nested.unlink()
                        self.assertFalse(cli.source_version()["working_tree_dirty"])
