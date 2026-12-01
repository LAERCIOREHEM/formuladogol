import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from scripts import af_season_freeze as sc

class SeasonFreezeTests(unittest.TestCase):
    def test_real_pin_and_partition(self):
        result=sc.inspect()
        self.assertEqual((result["concluded"],result["remaining"]),(370,10))
        self.assertEqual(result["state"],"WAITING_FINAL")
        self.assertFalse(result["official_closure_certified"])
        self.assertEqual(len(result["sha256"]),8)
        with self.assertRaisesRegex(RuntimeError,"generation prohibited"):
            sc.prohibit_generation()

    def test_tamper_fails_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            f=sc.read(sc.ROOT,sc.MARKER)
            (root/sc.MARKER).parent.mkdir(parents=True)
            (root/sc.MARKER).write_text(json.dumps(f))
            first=next(iter(f["protected"]))
            (root/first).write_bytes(b"tampered")
            with self.assertRaises(ValueError):
                sc.prohibit_generation(root)

    def test_factual_final_transition_and_duplicate(self):
        r=sc.read(sc.ROOT,"resultados.json")
        p=sc.read(sc.ROOT,"jogos.json")
        t=sc.read(sc.ROOT,"tabela.json")
        c=sc.read(sc.ROOT,"dados-br/calendario-completo.json")
        rows={x["time"]:x for x in t["tabela"]}
        for game in p["jogos"]:
            g=copy.deepcopy(game)
            g.update(estado="post",concluido=True,adiado=False,placar_mandante=0,placar_visitante=0)
            r["resultados"].append(g)
            match=next(x for x in c["jogos"] if sc.key(x)==sc.key(g))
            match.update(estado="post",concluido=True)
            for team in sc.key(g)[1:]:
                rows[team]["jogos"]+=1; rows[team]["empates"]+=1; rows[team]["pontos"]+=1
        p["jogos"]=[]
        t["tabela"]=sorted(rows.values(),key=lambda x:(x["pontos"],x["vitorias"],x["sg"],x["gp"]),reverse=True)
        for i,x in enumerate(t["tabela"],1): x["pos"]=i
        result=sc.factual_state(r,p,t,c)
        self.assertEqual(result["state"],"FACTS_RECONCILED_PENDING_CBF")
        self.assertFalse(result["official_closure_certified"])
        r["resultados"][-1]=r["resultados"][-2]
        with self.assertRaises(ValueError):
            sc.factual_state(r,p,t,c)

    def test_missing_or_inconsistent_final(self):
        r=sc.read(sc.ROOT,"resultados.json")
        p=sc.read(sc.ROOT,"jogos.json")
        t=sc.read(sc.ROOT,"tabela.json")
        c=sc.read(sc.ROOT,"dados-br/calendario-completo.json")
        t["tabela"][0]["pontos"]+=1
        with self.assertRaisesRegex(ValueError,"table mismatch"):
            sc.factual_state(r,p,t,c)

if __name__=="__main__":
    unittest.main()
