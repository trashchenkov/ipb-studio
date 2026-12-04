from pathlib import Path
import sys
import unittest
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"femm"))
import segmented_return_study as m
import metallic_return_study as mr
import shell_connection_study as sc

class SegmentedReturnTests(unittest.TestCase):
    def setUp(self):
        self.model={"source_loop_voltage_V_per_m":sc.cv([.3+.5j,.1-.3j,-.2+.1j]),
                    "loop_impedance_ohm_per_m":[sc.cv([complex((2 if i==j else .4)*1e-6,(5 if i==j else 1)*1e-5) for j in range(3)]) for i in range(3)]}
    def test_one_section(self):
        R=[[10,1000,10],[10,10,10]]
        for G in ([0,None],[None,None],[0,0],[10,1000]):
            I=m.solve(self.model,[100],R,G)[0]
            self.assertLess(sc.vnorm(sc.subtract(I,mr.solve(self.model,100,R,G))),1e-8)
    def test_open_attachments_and_continuity(self):
        L=[20,30,50];R=[[10,1000,10],[200,10,10],[10,10,10],[10,10,10]]
        for G in ([None,10,None,None],[None,None,None,None],[None,0,10,None],[10,None,None,10],[0,10,None,0]):
            I=m.solve(self.model,L,R,G);J,U,P=m.stations(I,R,G)
            self.assertTrue(all(abs(sum(i))<1e-8 for i in I+J))
            for k,g in enumerate(G):
                if g is None:self.assertLess(abs(J[k][3]),1e-8)
            if sum(g is not None for g in G)<2:self.assertTrue(all(abs(i[3])<1e-8 for i in I))
        with self.assertRaises(ValueError):m.solve(self.model,[100],[[10]*3,[10]*3],[0,-1])
    def test_loss_and_closed_middle(self):
        for c in m.CASES.values():
            L,R,G=c["lengths_m"],c["shell_links_microohm"],c["return_links_microohm"]
            I=m.solve(self.model,L,R,G);J,U,P=m.stations(I,R,G)
            self.assertTrue(all(p>=0 for row in P for p in row))
            for k,g in enumerate(G):
                if g is None:self.assertEqual(P[k][3],0)
            Z=[sc.uv(row) for row in self.model["loop_impedance_ohm_per_m"]];d=sc.uv(self.model["source_loop_voltage_V_per_m"])
            V=[[x+y for x,y in zip(d,sc.mm(Z,i[:3]))]+[0j] for i in I]
            q=m.closure(self.model,L,R,G,I,V,1e6)
            self.assertLess(q["projected_kvl_relative"],1e-9)
            self.assertLess(abs(q["power_balance_residual_W"]),1e-6)
