"""Check all real-regression job inputs and generator contracts without FEMM."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
CASES=ROOT/"femm"/"parameter_cases"

class ParameterCases(unittest.TestCase):
    def test_generate_each_case(self):
        paths=sorted(CASES.glob("*.json"))
        self.assertEqual(len(paths),12)
        for path in paths:
            with self.subTest(case=path.stem), tempfile.TemporaryDirectory() as d:
                run=subprocess.run([sys.executable,str(ROOT/"femm"/"generate.py"),
                    "--job",str(path),"--outdir",d],capture_output=True,text=True)
                self.assertEqual(run.returncode,0,run.stderr)
                job=json.loads(path.read_text(encoding="utf-8"))
                self.assertTrue((Path(d)/("case_"+job["electrical"]["mode"]+".lua")).is_file())
