import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))

@unittest.skipUnless(importlib.util.find_spec("numpy") and importlib.util.find_spec("scipy"),"Dedicated CFD workflow")
class TimeControlTests(unittest.TestCase):
    def test_read_actual_steps_and_order(self):
        import openfoam_kg_time_check as t
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)
            for end,dt in ((120,.02),(240,.01)):
                (p/f"solve-{end}.log").write_text("Time = 0\n"+"".join(f"deltaT = {dt}\nTime = {end-1+i*.01}\nExecutionTime = 1 s\n" for i in range(101)))
            r=t.read_steps(p)
            self.assertEqual(r["median_dt"],.01)
            self.assertEqual(r["end_time"],240.)
            self.assertEqual(r["samples"],101)
