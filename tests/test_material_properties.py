"""Material-law tests use the same fixtures as real FEMM and the browser."""
import copy
import json
import math
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"femm"))
import material_properties as m
import distributed_thermal as dt

BASE=json.loads((ROOT/"femm/parameter_cases/small-bonded-5ka.json").read_text())
MIXED=json.loads((ROOT/"femm/parameter_cases/small-bonded-mixed-shell.json").read_text())

class MaterialContract(unittest.TestCase):
    def generate(self,j):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);job=root/"job.json";job.write_text(json.dumps(j),encoding="utf-8")
            subprocess.run([sys.executable,str(ROOT/"femm/generate.py"),"--job",str(job),"--outdir",str(root)],check=True,capture_output=True)
            return (root/("case_"+j["electrical"]["mode"]+".lua")).read_text()
    def test_equal_legacy_lua_and_distinct_conductivities(self):
        same=json.loads((ROOT/"femm/parameter_cases/small-bonded-explicit-same.json").read_text())
        self.assertEqual(self.generate(BASE),self.generate(same))
        j=copy.deepcopy(MIXED);mt=j["materials"]
        mt["phase_temperatures_C"]={p:dict(conductor_C=30+10*i,shell_C=45+15*i) for i,p in enumerate("ABC")}
        lua=self.generate(j)
        for i,p in enumerate("ABC"):
            for region,name,rho,alpha,T in (
                ("main","Conductor",2.826e-8,.00403,30+10*i),
                ("shell","Shell",1.724e-8,.00393,45+15*i)):
                expected=1e-6/(rho*(1+alpha*(T-20)))
                got=float(re.search(rf'mi_addmaterial\("{name}_{p}",1,1,0,0,([^)]+)\)',lua)[1])
                self.assertAlmostEqual(got/expected,1,places=10)
                self.assertAlmostEqual(m.conductivity_ms_m(mt,region,p)/expected,1,places=12)
    def test_half_pair_negative_and_nan_rejected(self):
        for bad in ({"shell_rho20_ohm_m":2e-8},{"shell_alpha_per_K":.004},
                    {"shell_rho20_ohm_m":-1e-8,"shell_alpha_per_K":.004},
                    {"shell_rho20_ohm_m":2e-8,"shell_alpha_per_K":True},
                    {"shell_rho20_ohm_m":2e-8,"shell_alpha_per_K":float("nan")},
                    {"shell_density_kg_m3":0},{"conductor_density_kg_m3":"2700"},
                    {"conductor_C":-300}):
            with self.subTest(bad=bad),self.assertRaises(ValueError):
                m.validate_materials({**BASE["materials"],**bad})
    def test_mass_unknown_density_stays_unknown(self):
        self.assertEqual(m.mass_per_m(BASE["materials"],10000,5000),dict(main=None,shell=None,total=None))
        only={**BASE["materials"],"conductor_density_kg_m3":2700}
        self.assertEqual(m.mass_per_m(only,10000,5000),dict(main=81.,shell=None,total=None))
        a=m.mass_per_m(MIXED["materials"],10000,5000)
        self.assertAlmostEqual(a["main"],81)
        self.assertAlmostEqual(a["shell"],134.4)
        self.assertAlmostEqual(a["total"],215.4)
    def test_distributed_temperature_feedback_keeps_materials(self):
        for name in ("four-angles-mixed","circular-mixed"):
            request=json.loads((ROOT/"femm/distributed_cases"/(name+".json")).read_text())
            base,t,used=dt.preflight(request)
            for p in "ABC":used[p]["shell_C"]+=5
            j=dt.magnetic_job(base,t,used)
            m.validate_materials(j["materials"])
            for key in m.OPTIONAL_KEYS:self.assertEqual(j["materials"][key],base["materials"][key])
            self.assertNotEqual(m.material_law(j["materials"],"main"),m.material_law(j["materials"],"shell"))
