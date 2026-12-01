import math
import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from sc_r2_analytics import losses, prior_reference, cuts, audit, summarize, probability_vector

def fixture(h=2,a=1,r=1):
    return {"event_id":"1","rodada":r,"mandante":{"nome":"A"},"visitante":{"nome":"B"},
            "placar_mandante":h,"placar_visitante":a,"finalizado_em":"2026-01-02T20:00:00+00:00"}

class ScientificAudit(unittest.TestCase):
    def test_losses_and_uniform(self):
        self.assertEqual(losses({"mandante":1,"empate":0,"visitante":0},"mandante"), (0, -0.0))
        b,l=losses(dict.fromkeys(("mandante","empate","visitante"),1/3),"empate")
        self.assertAlmostEqual(b,2/9)
        self.assertAlmostEqual(l,math.log(3))
        self.assertRaises(ValueError, losses, {"mandante":1,"empate":1,"visitante":0},"mandante")
        self.assertAlmostEqual(losses({"mandante":1,"empate":0,"visitante":0},"empate")[1],-math.log(1e-15))

    def test_reference_strict_time(self):
        prior=[fixture() for _ in range(20)]
        future=fixture(0,1)
        future["finalizado_em"]="2026-01-03T00:00:00+00:00"
        cutoff=datetime(2026,1,3,tzinfo=timezone.utc)
        p,n=prior_reference(prior+[future,{"finalizado_em":"2026-01-01"}], cutoff)
        self.assertEqual(n,20)
        self.assertAlmostEqual(p["mandante"],21/23)
        self.assertEqual(prior_reference(prior[:19],cutoff),(None,19))

    def test_cuts(self):
        data=cuts([fixture(),fixture(0,0,20)],["A","B"])
        self.assertEqual(data["geral"][0]["pontos"],4)
        self.assertEqual(data["turno"][0]["gp"],2)
        self.assertEqual(data["returno"][0]["pontos"],1)
        self.assertEqual(data["mandante"][0]["jogos"],2)
        self.assertEqual(data["visitante"][0]["jogos"],1+1)

    def test_no_retrofill_and_conflict(self):
        rows,exclusions=audit({"jogos":[]},[fixture()])
        self.assertEqual(rows,[])
        self.assertEqual(exclusions["sem_auditoria_e3_atualizada"],1)
        g={"rodada_auditada":1,"mandante":"A","visitante":"B","event_ids":["1"],
           "placar_final_auditado":{"mandante":3,"visitante":1},"situacao":"comprovado"}
        self.assertEqual(audit({"jogos":[g]},[fixture()])[1]["divergencia_placar_factual"],1)
        self.assertRaises(ValueError,audit,{"jogos":[g,g]},[fixture()])

    def test_evaluation(self):
        g={"rodada_auditada":1,"mandante":"A","visitante":"B","event_ids":["1"],
           "placar_final_auditado":{"mandante":2,"visitante":1},"situacao":"comprovado",
           "inicio_factual":"2026-01-02T18:00:00+00:00",
           "placar_previsto":{"mandante":1,"visitante":1},"gols_projetados":{"mandante":1.5,"visitante":1.0},
           "probabilidades_ved_pct":{"mandante":50,"empate":30,"visitante":20},
           "palpite_resultado_top1":"mandante",
           "top3_placares":[{"mandante":1,"visitante":1,"probabilidade_pct":15},
                            {"mandante":2,"visitante":1,"probabilidade_pct":13},
                            {"mandante":1,"visitante":0,"probabilidade_pct":10}],
           "prova":{"commit":"a"*40,"gerado_em":"2026-01-02T17:00:00+00:00","versao_modelo":"1.3"}}
        rows,ex=audit({"jogos":[g]},[fixture()])
        s=summarize(rows)
        self.assertEqual(s["acertos_ved_top1"],1)
        self.assertEqual(s["ved_modal"]["acertos"],0)
        self.assertEqual(s["top3_confirmados"],1)
        self.assertEqual(s["placares_exatos"],0)
        self.assertEqual(s["benchmark_empirico_coorte_comum"]["amostra"],0)
        self.assertEqual(sum(b["amostra"] for b in s["calibracao_ved"]["mandante"]),1)
        self.assertEqual(sum(ex.values()),0)
        self.assertEqual(summarize([])["log_loss"],None)
        self.assertRaises(ValueError,probability_vector,{"probabilidades_ved_pct":{"mandante":90,"empate":30,"visitante":0}})

if __name__=="__main__":
    unittest.main()
