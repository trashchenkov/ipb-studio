import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),
                     "Dedicated CFD feedback workflow")
class FeedbackTests(unittest.TestCase):
    def test_face_order_and_relaxation(self):
        import numpy as np
        import cfd_feedback_cycle as f
        j={"cells":2,"patches":{"hot":{"start":4,"count":2},"cold":{"start":6,"count":1}}}
        faces=[dict(face=4,patch="hot",wall_temperature_K=340.),
               dict(face=5,patch="hot",wall_temperature_K=340.),
               dict(face=6,patch="cold",wall_temperature_K=310.)]
        rows=[dict(face=r["face"],patch=r["patch"],old_imposed_temperature_K=r["wall_temperature_K"],
                   proposed_temperature_K=r["wall_temperature_K"]+d,change_K=d)
              for r,d in zip(faces,[12.,4.,-4.])]
        v=f.face_temperature_map(j,faces,rows,.25)
        np.testing.assert_array_equal(v["hot"],[343.,341.])
        np.testing.assert_array_equal(v["cold"],[309.])
        with self.assertRaises(ValueError):f.face_temperature_map(j,faces,list(reversed(rows)),.25)

    def test_nonuniform_temperature_only_changes_wall_values(self):
        import numpy as np
        import cfd_feedback_cycle as f
        j={"cells":2,"patches":{"hot":{"start":4,"count":2},"cold":{"start":6,"count":1}}}
        text="""internalField nonuniform List<scalar>
2
(
320
321
);
boundaryField
{
    hot
    {
        type fixedValue;
        value uniform 340;
    }
    cold
    {
        type fixedValue;
        value uniform 310;
    }
    frontAndBack
    {
        type empty;
    }
}
"""
        v={"hot":np.array([343.,341.]),"cold":np.array([309.])}
        actual=f.rewrite_temperature(text,j,v)
        np.testing.assert_array_equal(f.of.parse_value(actual,"internalField",2,1)[:,0],[320.,321.])
        np.testing.assert_array_equal(f.of.boundary_values(actual,"hot",2,1)[:,0],v["hot"])
        self.assertIn("frontAndBack\n    {\n        type empty;",actual)
        with self.assertRaises(ValueError):f.rewrite_temperature(text.replace("fixedValue","zeroGradient"),j,v)


    def test_canonical_checkpoint_name_preserves_bytes(self):
        import tempfile
        import cfd_feedback_cycle as f
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            (root/"system").mkdir()
            (root/"system/controlDict").write_text("timeFormat general;\ntimePrecision 12;\n")
            old=root/"1.627920399838085"
            old.mkdir();(old/"uniform").mkdir()
            fields={"p":b"p bytes","p_rgh":b"p_rgh bytes","U":b"U bytes",
                    "T":b"T bytes","uniform/time":b"time bytes","grad(T)":b"gradient"}
            for key,value in fields.items():(old/key).write_bytes(value)
            job={"conditions":{"freefall_time_s":1.627920399838085/3}}
            new,receipt=f.canonical_restart_folder(root,job)
            self.assertEqual(new.name,"1.62792039984")
            self.assertFalse(old.exists())
            self.assertTrue(receipt["checkpoint_files_preserved"])
            self.assertLess(receipt["time_shift_freefall"],1e-9)
            self.assertEqual({k:(new/k).read_bytes() for k in fields},fields)
            same,second=f.canonical_restart_folder(root,job)
            self.assertEqual(same,new)
            self.assertEqual(second["time_shift_s"],0)
            (new/"p").unlink()
            with self.assertRaisesRegex(ValueError,"Incomplete"):f.canonical_restart_folder(root,job)


    def test_load_replay_allows_roundoff_not_changed_load(self):
        import numpy as np
        import cfd_feedback_cycle as f
        saved=np.array([0.,.25,-.125,.2])
        recomputed=np.nextafter(saved,np.inf)
        receipt=f.compare_replayed_load(saved,recomputed)
        self.assertLess(receipt["max_absolute_W_per_m"],1e-15)
        recomputed[1]+=1e-8
        with self.assertRaises(AssertionError):f.compare_replayed_load(saved,recomputed)
        with self.assertRaises(ValueError):f.compare_replayed_load(saved,np.array([0.,np.nan,-.125,.2]))
