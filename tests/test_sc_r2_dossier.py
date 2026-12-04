import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from sc_r2_dossier import ranks, page, render
class Dossier(unittest.TestCase):
    def test_ties_and_unknown(self):
        r=ranks([{"rating":10},{"rating":10},{"rating":None},{"rating":5}],"rating","rank")
        self.assertEqual([x["rank"] for x in r],[1,1,3,None])
    def test_gate(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(ValueError):render({"official_closure":False},Path(d),False)
            self.assertEqual(list(Path(d).iterdir()),[])
    def test_escape_preview(self):
        x=page("<script>", "test",True,"x")
        self.assertIn("noindex,nofollow",x)
        self.assertIn("&lt;script&gt;",x)
        self.assertNotIn('rel="canonical"',x)
if __name__=="__main__":unittest.main()
