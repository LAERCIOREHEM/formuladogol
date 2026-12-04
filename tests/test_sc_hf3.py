"""Offline regression from the actual frozen forecast and provider calendar."""
import json,sys,unittest,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.sc_hf3_fixture_identity import resolve_forecast,reconcile_flags,fixture_key
class FixtureIdentity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.doc=json.loads((ROOT/"dados-br/probabilidades-jogos.json").read_text())
        cls.games=json.loads(subprocess.check_output(["git","show","61fbce41c91652e3e0d5dde4c4709fe551d8542c:jogos.json"],cwd=ROOT))["jogos"]
        cls.calendar=json.loads(subprocess.check_output(["git","show","61fbce41c91652e3e0d5dde4c4709fe551d8542c:dados-br/calendario-completo.json"],cwd=ROOT))["jogos"]
        cls.agenda=json.loads(subprocess.check_output(["git","show","61fbce41c91652e3e0d5dde4c4709fe551d8542c:dados-br/agenda-clubes-br.json"],cwd=ROOT))["jogos"]
    def test_frozen_partition(self):
        self.assertEqual(len(self.doc["jogos"]),10)
        self.assertEqual(len({fixture_key(x) for x in self.doc["jogos"]}),10)
        for g in self.games:
            self.assertEqual(resolve_forecast(self.doc,g),next(x for x in self.doc["jogos"] if fixture_key(x)==fixture_key(g)))
        for g in self.calendar:
            if g.get("estado")=="pre" and not g.get("concluido") and g.get("rodada")==38:
                self.assertTrue(resolve_forecast(self.doc,g))
        flags=reconcile_flags(self.agenda,self.doc)
        for g in flags:
            if g.get("competicao_chave")=="brasileirao" and g.get("estado")=="pre" and g.get("rodada")==38:
                self.assertTrue(g["probabilidades_disponiveis"])
        self.assertEqual([{k:v for k,v in g.items() if k!="probabilidades_disponiveis"} for g in flags],[{k:v for k,v in g.items() if k!="probabilidades_disponiveis"} for g in self.agenda])
    def test_reconciliation_scope(self):
        g=next(x for x in self.agenda if x.get("competicao_chave")=="brasileirao" and x.get("rodada")==38)
        outside=[dict(g,rodada=35),dict(g,estado="in"),dict(g,estado="post",concluido=True),dict(g,competicao_chave="copa-do-brasil"),{k:v for k,v in g.items() if k!="probabilidades_disponiveis"}]
        self.assertEqual(reconcile_flags(outside,self.doc),outside)
        self.assertTrue(reconcile_flags([dict(g,probabilidades_disponiveis=False)],self.doc)[0]["probabilidades_disponiveis"])
    def test_fail_closed(self):
        g=next(x for x in self.calendar if x.get("rodada")==38)
        g={**g,"estado":"pre","concluido":False}
        p=next(x for x in self.doc["jogos"] if fixture_key(x)==fixture_key(g))
        self.assertTrue(resolve_forecast(self.doc,g))
        for bad in (dict(g,rodada=37),dict(g,estado="post"),dict(g,concluido=True),dict(g,adiado=True),dict(g,data_definir=True),dict(g,competicao_chave="copa-do-brasil"),dict(g,data_iso="2027-01-01T21:30"),dict(g,mandante=g["visitante"],visitante=g["mandante"])):
            self.assertFalse(resolve_forecast(self.doc,bad))
        for bad in (dict(self.doc,temporada=2027),dict(self.doc,jogos=self.doc["jogos"]+[p]),dict(self.doc,jogos=self.doc["jogos"]+[{**p,"event_id":g["event_id"],"mandante":"Incorreto"}]),dict(self.doc,jogos=[x for x in self.doc["jogos"] if x is not p])):
            self.assertFalse(resolve_forecast(bad,g))
        same=dict(self.doc,jogos=[dict(p,event_id=g["event_id"]) if x is p else x for x in self.doc["jogos"]])
        self.assertEqual(resolve_forecast(same,g)["event_id"],g["event_id"])
if __name__=="__main__":unittest.main()
