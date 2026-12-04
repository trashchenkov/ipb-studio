import math
from pathlib import Path
import sys
import unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"femm"))
from publish_metallic_return_study import same_numeric

class PublicationRoundingTests(unittest.TestCase):
    def test_rounding_only(self):
        v={"re":1.23e-5,"im":.0001456}
        self.assertTrue(same_numeric(v,{k:math.nextafter(x,math.inf) for k,x in v.items()}))
        self.assertFalse(same_numeric(v,{"re":v["re"]+1e-9,"im":v["im"]}))
        self.assertFalse(same_numeric(v,{"re":float("nan"),"im":v["im"]}))
        self.assertFalse(same_numeric([v],[v,v]))
