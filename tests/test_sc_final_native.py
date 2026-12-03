import hashlib,json,tempfile,unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from sc_final_native import integrate, PREFIX, MANIFEST, META

class Native(unittest.TestCase):
    def test_native_idempotent_and_reject_tamper(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);folder=root/"analises";folder.mkdir();(root/"dados-br").mkdir()
            index=root/"dados-br/analises.json"
            index.write_text(json.dumps({"schema_version":2,"temporada":2026,"atualizado_em":"2026-11-30","artigos":[{"slug":"old.html","id_editorial":"old"}],"total_artigos":1}))
            self.assertEqual(integrate(root),0)
            articles=[];files={}
            for slug in META:
                raw=slug.encode();(folder/slug).write_bytes(raw);h=hashlib.sha256(raw).hexdigest();files[slug]=h
                articles.append({"slug":slug,"id_editorial":slug[:-5],"url":"https://formuladogol.com.br/analises/"+slug,"sha256":h,"titulo":slug})
            (folder/MANIFEST).write_text(json.dumps({"schema":1,"season":2026,"state":"SPORTING_RELEASE","verified_at":"2026-12-03T02:55:31+00:00","factual_revision":"test","status":{"scientific":"CERTIFIED_COHORT"},"artigos":articles,"files":files}))
            self.assertEqual(integrate(root),3);first=index.read_bytes()
            self.assertEqual(json.loads(first)["total_artigos"],4)
            self.assertEqual(integrate(root),3);self.assertEqual(first,index.read_bytes())
            (folder/next(iter(META))).write_text("tampered")
            with self.assertRaises(ValueError):integrate(root)
            self.assertEqual(first,index.read_bytes())

if __name__=="__main__":unittest.main()
