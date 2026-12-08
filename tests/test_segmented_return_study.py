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


class SectionSpecificReturnTests(unittest.TestCase):
    @staticmethod
    def model(z,d):
        return {"source_loop_voltage_V_per_m":sc.cv(d),
                "loop_impedance_ohm_per_m":[sc.cv(row) for row in z]}

    def setUp(self):
        self.a=self.model([[.002,0,0],[0,.004,0],[0,0,.005]],[1,-2,.5])
        self.b=self.model([[.004,0,0],[0,.008,0],[0,0,.01]],[1,-2,.5])

    def test_equal_response_legacy(self):
        L=[20,80];R=[[10,20,30],[100,200,300],[50,60,70]]
        for G in ([0,0,0],[10,None,50],[None,None,None],[None,10,None]):
            self.assertEqual(m.solve(self.a,L,R,G),m.solve_sections([self.a,self.a],L,R,G))
            self.assertEqual(m.matrix(self.a,L,R,G),m.matrix_sections([self.a,self.a],L,R,G))

    def test_independent_ideal_stations_analytic(self):
        L=[20,80];R=[[0]*3 for _ in range(3)];G=[0]*3
        I=m.solve_sections([self.a,self.b],L,R,G)
        expected=[[-500,500,-100,100],[-250,250,-50,50]]
        for a,b in zip(I,expected):
            self.assertLess(sc.vnorm(sc.subtract(a,b)),1e-10)
        check=m.closure_sections([self.a,self.b],L,R,G,I,[[0j]*4 for _ in L],100)
        self.assertEqual(check["link_losses_W"],0)
        self.assertEqual(check["projected_kvl_relative"],0)

    def test_open_middle_return_continuity_analytic(self):
        # Ideal ABC stations and only the end G attachments closed.
        # Constant return current g = -sum(q) across the open midpoint.
        # In each section V_A = V_B = V_C = lambda_s relative to G;
        # sum(L*lambda_s)=0. Here d and Z differ between sections.
        a=self.model([[.002,0,0],[0,.002,0],[0,0,.002]],[1,1,1])
        b=self.model([[.004,0,0],[0,.004,0],[0,0,.004]],[2,2,2])
        L=[20,80];R=[[0]*3 for _ in range(3)];G=[0,None,0]
        I=m.solve_sections([a,b],L,R,G)
        for cur in I:self.assertLess(sc.vnorm(sc.subtract(cur,[-500,-500,-500,1500])),1e-9)
        J,_,P=m.stations(I,R,G)
        self.assertLess(abs(J[1][3]),1e-10)
        self.assertEqual(P[1][3],0)

    def test_heterogeneous_finite_contacts_conservation(self):
        L=[20,80];R=[[1000,2000,3000],[5000,3000,4000],[2000,1000,5000]]
        models=[self.a,self.b]
        for G in ([10,None,50],[None,100,None],[0,10,20],[None,None,None]):
            I=m.solve_sections(models,L,R,G);V=[]
            for model,cur in zip(models,I):
                Z=[sc.uv(row) for row in model["loop_impedance_ohm_per_m"]]
                d=sc.uv(model["source_loop_voltage_V_per_m"])
                V.append([x+y for x,y in zip(d,sc.mm(Z,cur[:3]))]+[0j])
            c=m.closure_sections(models,L,R,G,I,V,10000)
            self.assertLess(c["projected_kvl_relative"],1e-10)
            self.assertLess(abs(c["power_balance_residual_W"]),1e-8)
            self.assertLess(c["max_open_return_link_current_A"],1e-10)
            self.assertGreater(c["link_losses_W"],0)
        with self.assertRaises(ValueError):m.solve_sections(models[:1],L,R,G)
        with self.assertRaises(ValueError):m.closure_sections(models[:1],L,R,G,I,V,10000)
