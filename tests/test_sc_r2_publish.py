import sys,tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import sc_r2_publish as p
class Publication(unittest.TestCase):
    def site(self,d):
        root=Path(d);(root/"analises").mkdir()
        for n in ("acuracia.html","analises/index.html"):(root/n).write_text("<html><body><main>Original</main></body></html>")
        (root/"sitemap.xml").write_text('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://formuladogol.com.br/</loc></url></urlset>')
        return root
    def test_waiting_no_write(self):
        with tempfile.TemporaryDirectory() as d:
            site=self.site(d)
            with patch.object(p,"factual",return_value=None):
                self.assertIsNone(p.stage(site));self.assertFalse((site/"analises"/p.MANIFEST).exists())
                (site/"analises"/p.R38).touch()
                with self.assertRaises(ValueError):p.stage(site)
    def test_fact_independent_idempotency(self):
        state={"factual_revision":"a"*64,"forecast_revision":"b"*64,"verified_at":"2026-12-03T00:00:00-03:00"}
        files={n:p.page(p.NAMES[n],"body",False,"analises/"+n).encode() for n in (p.R38,p.RETRO)}
        status={"scientific":"PENDING","supplements":"PENDING","rankings":"PENDING"}
        with tempfile.TemporaryDirectory() as d:
            site=self.site(d)
            with patch.object(p,"factual",return_value=state),patch.object(p,"final_pages",return_value=(files,status)):
                first=p.stage(site);second=p.stage(site);self.assertEqual(first,second)
                self.assertEqual((site/"acuracia.html").read_text().count(p.LINK_ID),1)
                self.assertEqual(len(first["artigos"]),2)
                self.assertNotIn(p.AUDIT,first["files"])
                self.assertEqual(p.certify_public(site,lambda n:(site/"analises"/n).read_bytes()),first)
                with self.assertRaises(ValueError):p.certify_public(site,lambda n:b"stale")
                (site/"analises"/p.RETRO).write_text("tampered")
                with self.assertRaises(ValueError):p.verify_local(site)
    def test_final_gate(self):
        with patch.object(p,"inspect",return_value={"official_closure_certified":False,"concluded":380,"state":"FACTS_RECONCILED_PENDING_CBF"}):
            self.assertIsNone(p.factual(p.ROOT))
if __name__=="__main__":unittest.main()
