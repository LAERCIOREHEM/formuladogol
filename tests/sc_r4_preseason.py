#!/usr/bin/env python3
import sys
import tempfile
import unittest
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from sc_r4_preseason import *

class Preseason(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.identities=read(ROOT,IDENTITY)
        cls.a=[x["time"] for x in standings_projection(read(ROOT,"tabela.json"))]
    def compose(self,closed,a=None,identities=None,crest=lambda _:True):
        return composition(identities or self.identities,self.a if a is None else a,closed,crest_exists=crest)
    def test_before_final(self):
        d=self.compose(False)
        self.assertEqual([d[k]["confirmados_esportivamente"] for k in ("A","B")],[4,16])
        self.assertTrue(all(c["nome"] not in self.a for v in d.values() for c in v["clubes"]))
    def test_final_partition_synthetic(self):
        d=self.compose(True)
        self.assertEqual([d[k]["confirmados_esportivamente"] for k in ("A","B")],[20,20])
        self.assertEqual({c["nome"] for c in d["A"]["clubes"]},set(self.a[:16])|set(B_UP))
        self.assertEqual({c["nome"] for c in d["B"]["clubes"]},set(self.a[16:])|set(B_STAY)|set(C_UP))
        self.assertEqual(len({c["id"] for v in d.values() for c in v["clubes"]}),40)
        for v in d.values():
            self.assertEqual([c["nome"] for c in v["clubes"]],sorted([c["nome"] for c in v["clubes"]],key=sortkey))
            self.assertTrue(all(c["estatisticas"]==dict.fromkeys(ZERO,0) for c in v["clubes"]))
    def test_reject_duplicates(self):
        with self.assertRaises(ValueError): self.compose(True,a=self.a[:-1]+self.a[:1])
    def test_reject_overlapping_divisions(self):
        with self.assertRaises(ValueError): self.compose(True,a=self.a[:-1]+[B_UP[0]])
    def test_reject_missing_crest(self):
        with self.assertRaises(ValueError): self.compose(False,crest=lambda _:False)
    def test_documentary_link_footer_and_idempotency(self):
        with tempfile.TemporaryDirectory() as tmp:
            site=Path(tmp)
            stats=site/"estatisticas.html"
            main='<main id="fdg-main" class="wrap"><p>Data Pulse</p></main>'
            footer=FOOTER_MARKER+'<div class="footer">Sobre · Alertas</div></footer>'
            original='<header>Menu</header>'+main+footer
            for source in (original, original.replace(main,LEGACY_DOCUMENTARY_BLOCK+main)):
                stats.write_text(source,encoding="utf8")
                attach_existing(site,{"display_default":2026})
                rendered=stats.read_text(encoding="utf8")
                self.assertIn('<header>Menu</header>'+main,rendered)
                self.assertEqual(rendered,original.replace(footer,footer.replace('<div class="footer">','<div class="footer">'+DOCUMENTARY_LINK+' · ')))
                verify_documentary_link(rendered)
                attach_existing(site,{"display_default":2027})
                self.assertEqual(stats.read_text(encoding="utf8"),rendered)
            with self.assertRaises(ValueError):
                verify_documentary_link(original.replace(main,DOCUMENTARY_LINK+main))
    def test_actual_repository(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=stage(Path(tmp))
            self.assertFalse(d["forecast_activation"])
            self.assertFalse(d["sporting_activation"])
            ready=d["state"]=="PRESEASON_READY"
            self.assertEqual(d["display_default"],2027 if ready else 2026)
            if ready:
                self.assertEqual(d["factual_completed"],380)
                self.assertTrue(d["sporting_release"] or d["official_a"])
                self.assertEqual([d["divisions"][k]["confirmados_esportivamente"] for k in ("A","B")],[20,20])
            self.assertEqual(len(d["forecast_hashes"]),8)
            for k in ("A","B"):
                s=(Path(tmp)/ROUTE/("serie-"+k.lower())/"index.html").read_text()
                self.assertEqual(s.count("data-fdg-release-shell"),1)
                self.assertEqual(s.count("data-club-id="),d["divisions"][k]["confirmados_esportivamente"])
                self.assertIn("data-cut-caption",s)
                self.assertIn('content="noindex,follow"',s)
            self.assertEqual(verify(Path(tmp)),d)
            self.assertEqual(certify_public(Path(tmp),fetch=lambda rel:(Path(tmp)/rel).read_bytes()),d)
            (Path(tmp)/ROUTE/"navigation.js").write_text("tampered")
            with self.assertRaises(ValueError):verify(Path(tmp))
if __name__=="__main__":unittest.main()
