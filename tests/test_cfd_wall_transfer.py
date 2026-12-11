import importlib.util
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))


@unittest.skipUnless(all(importlib.util.find_spec(x) for x in ("numpy","scipy","triangle")),
                     "Dedicated CFD transfer workflow")
class WallTransferTests(unittest.TestCase):
    def test_nonmatching_line_exact_and_adjoint(self):
        import numpy as np
        import cfd_wall_transfer as w
        specs={"L":dict(kind="line",extent=1.,start=np.array([0.,0.]),end=np.array([1.,0.]),patch="hot")}
        source=[dict(patch="hot",a=[0.,0.],b=[.25,0.],power=2.),
                dict(patch="hot",a=[.25,0.],b=[1.,0.],power=6.)]
        target=[dict(patch="hot",a=[0.,0.],b=[.5,0.],nodes=(0,1)),
                dict(patch="hot",a=[1.,0.],b=[.5,0.],nodes=(2,1))]
        loads,means,coverage,_,_,work=w.transfer(specs,source,target,np.array([300.,310.,320.]),3)
        np.testing.assert_allclose(loads,[-2.,-4.,-2.],rtol=0,atol=1e-12)
        np.testing.assert_allclose(means,[302.5,312.5],rtol=0,atol=1e-12)
        np.testing.assert_allclose(coverage,1.)
        self.assertAlmostEqual(work["residual_W_K_per_m"],0.)

    def test_periodic_circular_chords_and_sign(self):
        import numpy as np
        import cfd_wall_transfer as w
        specs={"C":dict(kind="circle",extent=w.TAU,radius=1.,patch="cold")}
        def points(n,offset):
            theta=np.arange(n)*w.TAU/n+offset
            return np.column_stack([np.cos(theta),np.sin(theta)])
        a,b=points(80,.03),points(100,.013)
        source=[dict(patch="cold",a=x,b=y,power=-2.) for x,y in zip(a,np.roll(a,-1,axis=0))]
        target=[dict(patch="cold",a=x,b=y,nodes=(i,(i+1)%len(b)))
                for i,(x,y) in enumerate(zip(b,np.roll(b,-1,axis=0)))]
        loads,means,cov,_,_,_=w.transfer(specs,source,target,np.full(len(b),320.),len(b))
        self.assertAlmostEqual(float(loads.sum()),160.,places=9)
        self.assertTrue(np.all(loads>0))
        np.testing.assert_allclose(means,320.,rtol=0,atol=1e-8)
        np.testing.assert_allclose(cov,1.,rtol=0,atol=1e-10)

    def test_reject_gaps_and_wrong_wall(self):
        import numpy as np
        import cfd_wall_transfer as w
        specs={"L":dict(kind="line",extent=1.,start=np.array([0.,0.]),end=np.array([1.,0.]),patch="hot")}
        for a,b,patch in (([0.,0.],[.9,0.],"hot"),([0.,0.],[1.,0.],"cold"),
                          ([0.,.01],[1.,.01],"hot")):
            with self.assertRaises(ValueError):
                w.partition(specs,[dict(patch=patch,a=a,b=b)])

    def test_distinct_profile_sides(self):
        import numpy as np
        import cfd_wall_transfer as w
        g=w.gs.read(w.gs.HERE/"four_angles_job.json")["geometry"]
        specs=w.contour_specs(g)
        self.assertEqual(len(specs),25)
        for name,s in specs.items():
            if s["kind"]=="line":
                a,b=s["start"],s["end"]
                k,x,y=w.locate(specs,"hot",a,b)
                self.assertEqual(k,name)
                self.assertAlmostEqual(x,0.)
                self.assertAlmostEqual(y,s["extent"])
