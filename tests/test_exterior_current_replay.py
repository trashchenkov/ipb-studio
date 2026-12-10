import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
import exterior_current_replay as ex
try:
    import numpy as np
except ImportError:
    np=None


@unittest.skipIf(np is None,"NumPy required for field replay")
class ExteriorReplayTests(unittest.TestCase):
    def test_centered_complex_line(self):
        i=3+4j
        np.testing.assert_allclose(ex.field_from_currents([2,0],[[0,0]],[i]),[0,1e-7*i])
        np.testing.assert_allclose(ex.field_from_currents([2,0],[[0,0]],[i],3),[0,1e-7*i])

    def test_off_center_image_and_zero_radial_boundary_field(self):
        source=np.array([[.4,.2],[-.1,.5]])
        currents=np.array([2+1j,-3+4j])
        r=2.
        image=r*r*source/np.sum(source*source,axis=1)[:,None]
        point=np.array([.8,-.6])
        expect=ex.field_from_currents(point,source,currents)+ex.field_from_currents(point,image,-currents)
        np.testing.assert_allclose(ex.field_from_currents(point,source,currents,r),expect,rtol=1e-13,atol=1e-20)
        for angle in (0.,.4,1.2,2.3,3.8,5.1):
            p=r*np.array([math.cos(angle),math.sin(angle)])
            self.assertLess(abs(np.dot(ex.field_from_currents(p,source,currents,r),p/r)),1e-18)

    def test_reject_singular_or_outside(self):
        with self.assertRaises(ValueError):
            ex.field_from_currents([0,0],[[0,0]],[1])
        with self.assertRaises(ValueError):
            ex.field_from_currents([1,0],[[2,0]],[1],2)
        with self.assertRaises(ValueError):
            ex.field_from_currents([3,0],[[0,0]],[1],2)

    def test_vector_not_magnitude_only(self):
        b=np.array([[1+0j,0],[0,1j]])
        metrics=ex.compare(-b,b)
        self.assertAlmostEqual(metrics["vector_delta_percent"],200.)
        self.assertAlmostEqual(metrics["magnitude_delta_percent"],0.)


class PairedJobTests(unittest.TestCase):
    def test_export_only_differences(self):
        import copy
        j=ex.gs.make_job("four_angles","row","bonded",2)
        f=copy.deepcopy(j)
        del f["solver"]["external_probe_points_mm"]
        f["solver"]["force_density_export"]=True
        ex.paired_job(f,j)
        f["solver"]["outer_radius_mm"]*=2
        with self.assertRaises(ValueError):
            ex.paired_job(f,j)


if __name__=="__main__":
    unittest.main()
