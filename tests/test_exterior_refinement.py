import copy
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
import exterior_refinement as er


class RefinementTests(unittest.TestCase):
    def test_workflow_solver_timeout_is_within_entrypoint_limit(self):
        import re
        root=Path(__file__).resolve().parents[1]
        workflow=(root/".github/workflows/exterior-refinement.yml").read_text(encoding="utf-8")
        runner=(root/"femm/run.js").read_text(encoding="utf-8")
        configured,=re.findall(r"--solver-timeout-minutes (\d+)",workflow)
        maximum,=re.findall(r"solverTimeout>(\d+)\*60000",runner)
        self.assertGreaterEqual(int(configured),1)
        self.assertLessEqual(int(configured),int(maximum))

    def test_controlled_changes(self):
        base=er.gs.make_job("four_angles","row","bonded",2)
        base["solver"]["force_density_export"]=True
        air=copy.deepcopy(base)
        air["solver"]["external_air_mesh_mm"]=62.5
        self.assertEqual(er.job_for("air62"),air)
        radius=copy.deepcopy(air)
        radius["solver"]["outer_radius_mm"]=24000
        self.assertEqual(er.job_for("radius24"),radius)
        metal=copy.deepcopy(base)
        metal["solver"]["mesh_mm"]=1
        self.assertEqual(er.job_for("metal1"),metal)

    def test_complex_current_difference_not_magnitude_difference(self):
        rows=[dict(region=k,phase=p,I_rms_re_A=1,I_rms_im_A=0,loss_W_per_m=2)
              for k in ("main","shell") for p in "ABC"]
        changed=copy.deepcopy(rows)
        changed[0]["I_rms_re_A"]=-1
        changed[0]["loss_W_per_m"]=3
        result=er.compare_sources(rows,changed)
        self.assertEqual(result[0]["current_delta_A_rms"],2)
        self.assertEqual(result[0]["loss_delta_W_per_m"],-1)


if __name__=="__main__":
    unittest.main()
