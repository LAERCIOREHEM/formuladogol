#!/usr/bin/env python3
"""SC-R1 offline end-to-end factual/prediction split, no external calls."""
import copy
import json
import sys
import tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import af_season_freeze as sc
from scripts.publicar_af_core_r36 import manifest
from scripts.sc_r1_confirm_closure import parse_standings
from scripts.gerar_probabilidades_brasileirao import current_publication_freshness
from scripts.validar_snapshot_esportivo import validate_snapshot
sys.path.insert(0,str(ROOT/"scripts"))
from gerar_acuracia_af_previsao import capture_pregame,empty_game_history,refresh_results,selected_pregame_records

def write(root, path, doc):
    p=root/path
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(doc,ensure_ascii=False),encoding="utf-8")

assert current_publication_freshness()["congelado"] is True
assert validate_snapshot(profile="fastlane")["metrics"]["forecast_concluded"]==370
before=sc.verify()["sha256"]
prob=sc.read(ROOT,"dados-br/probabilidades-brasileirao.json")
pre=sc.read(ROOT,"dados-br/probabilidades-jogos.json")
history=empty_game_history()
assert capture_pregame(history,pre)["adicionadas"]==10
assert capture_pregame(history,pre)["adicionadas"]==0
results=sc.read(ROOT,"resultados.json")
games=sc.read(ROOT,"jogos.json")
table=sc.read(ROOT,"tabela.json")
calendar=sc.read(ROOT,"dados-br/calendario-completo.json")
events=sc.read(ROOT,"espn_eventos.json")
original={p:(ROOT/p).read_bytes() for p in ("resultados.json","jogos.json","tabela.json","dados-br/calendario-completo.json","espn_eventos.json")}
def synthetic_cbf(table):
    fields=("pontos","jogos","vitorias","empates","derrotas","gp","gc","sg")
    header="<tr>"+ "".join("<th>"+x+"</th>" for x in ("Classificação","PTS Pontos","J Jogos","V Vitórias","E Empates","D Derrotas","GP Gols Prós","GC Gols Contras","SG Saldos de Gols","CA"))+"</tr>"
    rows="".join("<tr><td>"+str(x["pos"])+" | 0 | "+x["time"]+" | "+x["time"]+"</td>"+"".join("<td>"+str(x[k])+"</td>" for k in fields)+"<td>0</td></tr>" for x in sc.standings_projection(table))
    return "<table>"+header+rows+"</table>"
assert parse_standings(synthetic_cbf(table))==sc.standings_projection(table)
initial=manifest(prob)
revisions={initial["revision"]}
try:
    for count in (1,9,10):
        r,p,t,c,e=map(copy.deepcopy,(results,games,table,calendar,events))
        rows={x["time"]:x for x in t["tabela"]}
        new_finals=[]
        for i,g in enumerate(p["jogos"][:count]):
            g=copy.deepcopy(g)
            g.update(event_id=str(990000000+i),estado="post",concluido=True,adiado=False,placar_mandante=0,placar_visitante=0,finalizado_em="2026-12-02T23:25:00-03:00")
            r["resultados"].append(g);new_finals.append(g)
            match=next(x for x in c["jogos"] if sc.key(x)==sc.key(g))
            match.update(event_id=g["event_id"],estado="post",concluido=True)
            e["eventos"]=[x for x in e["eventos"] if str(x["event_id"])!=str(games["jogos"][i]["event_id"])]
            e["eventos"].append({"event_id":g["event_id"],"rodada":38,"data_iso":g["data_iso"],"mandante":sc.name(g["mandante"]),"visitante":sc.name(g["visitante"]),"concluido":True,"estado":"post","placar_mandante":0,"placar_visitante":0})
            for club in sc.key(g)[1:]:
                rows[club]["jogos"]+=1;rows[club]["empates"]+=1;rows[club]["pontos"]+=1
        p["jogos"]=p["jogos"][count:]
        p["total_jogos"]=10-count;r["total_resultados"]=370+count
        t["tabela"]=sorted(rows.values(),key=lambda x:(x["pontos"],x["vitorias"],x["sg"],x["gp"]),reverse=True)
        for i,row in enumerate(t["tabela"],1):row["pos"]=i
        for path,doc in zip(original,(r,p,t,c,e)):write(ROOT,path,doc)
        facts=sc.inspect()
        assert facts["concluded"]==370+count and facts["remaining"]==10-count
        assert validate_snapshot(profile="fastlane")["metrics"]["concluded"]==370+count
        freshness=current_publication_freshness()
        assert freshness["estado_pronto"] is True and freshness["congelado"] is True and freshness["atualizado"] is False
        m=manifest(prob)
        assert m["forecast_revision"]==initial["forecast_revision"] and m["forecast_concluded"]==370
        assert m["concluidos"]==370+count and m["restantes"]==10-count
        assert m["revision"] not in revisions;revisions.add(m["revision"])
        refresh_results(history,r)
        assert len(selected_pregame_records(history))==count
        assert facts["state"]==("FACTS_RECONCILED_PENDING_CBF" if count==10 else "WAITING_FINAL")
        assert facts["official_closure_certified"] is False
        if count==10:
            official=parse_standings(synthetic_cbf(t))
            assert official==sc.standings_projection(t)
            assert all(x["jogos"]==38 for x in official)
            proof={"schema":1,"season":2026,"source":sc.CBF_URL,"verified_at":"2026-12-03T03:00:00+00:00","factual_revision":sc.factual_revision(r,t),"standings":official,"discipline_schema":1,"discipline":[{"time":x["time"],"jogos":38,"ca":0,"cv":0} for x in official]}
            with tempfile.TemporaryDirectory() as directory:
                proof_root=Path(directory)
                write(proof_root,sc.OFFICIAL_PROOF,proof)
                assert sc.closure_state(ROOT,proof_root)["official_closure_certified"] is True
                proof["factual_revision"]="tampered"
                write(proof_root,sc.OFFICIAL_PROOF,proof)
                assert sc.closure_state(ROOT,proof_root)["official_closure_certified"] is False
            print("SC-R1 official proof synthetic gate PASS, changed digest rejected")
        print("SC-R1 synthetic lifecycle PASS",370+count,"FINAL, frozen 370/10, accuracy",count)
finally:
    for path,raw in original.items():(ROOT/path).write_bytes(raw)
assert sc.verify()["sha256"]==before
print("SC-R1 integrated gate PASS: no change in forecast bytes")
