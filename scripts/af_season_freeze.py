"""SC-R1: immutable forecast gate and independent factual season reconciliation.

No network, model fitting, probability calculation or paid service.
The committed freeze marker is deliberately not overridable by CLI/env flags.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MARKER = "dados-br/af-season-freeze-2026.json"

def read(root, path):
    return json.loads((root / path).read_bytes())

def frozen(root=ROOT):
    return (root / MARKER).is_file()

def require(condition, message):
    if not condition:
        raise ValueError("SC-R1: " + message)

def verify(root=ROOT):
    f = read(root, MARKER)
    require(f["schema"] == 1 and f["season"] == 2026 and f["competition"] == "BRA-A" and f["state"] == "FROZEN", "invalid freeze marker")
    require(f["forecast_concluded"] == 370 and f["forecast_remaining"] == 10 and f["simulations"] == 2000000, "invalid frozen partition")
    expected = {
        "dados-br/probabilidades-brasileirao.json", "dados-br/probabilidades-jogos.json",
        "dados-br/probabilidades-por-pontuacao.json", "dados-br/probabilidades-bolao.json",
        "dados-br/auditoria-probabilidades.json", "dados-br/auditoria-probabilidades-jogos.json",
        "dados-br/historico-probabilidades.json", "dados-br/marcos-af-previsao.json",
    }
    require(set(f["protected"]) == expected, "incomplete pin set")
    hashes = {}
    for path, pin in f["protected"].items():
        raw = (root / path).read_bytes()
        blob = hashlib.sha1(b"blob " + str(len(raw)).encode("ascii") + b"\0" + raw).hexdigest()
        require(len(raw) == pin["bytes"] and blob == pin["git_blob"], "frozen bytes changed: " + path)
        hashes[path] = hashlib.sha256(raw).hexdigest()
    p = read(root, "dados-br/probabilidades-brasileirao.json")
    g = read(root, "dados-br/probabilidades-jogos.json")
    require(p["hash_entrada"] == f["input_hash"] and p["simulacao"]["quantidade"] == 2000000, "forecast metadata mismatch")
    require(p["base_corrente"]["partidas_concluidas"] == 370 and p["base_corrente"]["partidas_restantes"] == 10, "forecast partition mismatch")
    require(g["versao_modelo"] == f["model"] and g["total_jogos"] == 10, "pregame metadata mismatch")
    ids = [str(x["event_id"]) for x in g["jogos"]]
    require(len(ids) == len(set(ids)) == 10 and set(ids) == set(f["fixtures"]), "R38 fixture mismatch")
    require(all(x["rodada"] == 38 for x in g["jogos"]), "unexpected round")
    return {"state": "FROZEN", "revision": f["forecast_revision"], "sha256": hashes}

def prohibit_generation(root=ROOT):
    if frozen(root):
        # A malformed/missing protected artifact also fails closed.
        verify(root)
        raise RuntimeError("SC-R1: 2026 forecast frozen; generation prohibited")

def name(value):
    return value.get("nome") if isinstance(value, dict) else value

def key(row):
    return (int(row["rodada"]), name(row["mandante"]), name(row["visitante"]))

def factual_state(results, pending, table, calendar):
    """Independent factual integrity; does not certify CBF administrative decisions."""
    finals = results["resultados"]
    next_games = pending["jogos"]
    standings = table["tabela"]
    schedule = calendar["jogos"]
    require(len(standings) == 20 and len({x["time"] for x in standings}) == 20, "20 unique clubs required")
    clubs = {x["time"] for x in standings}
    require(len(schedule) == 380 and len({key(x) for x in schedule}) == 380, "calendar not unique")
    require(all(a in clubs and b in clubs and a != b and 1 <= r <= 38 for r,a,b in map(key,schedule)), "calendar identities invalid")
    require(set(Counter((a,b) for _,a,b in map(key,schedule)).values()) == {1}, "home/away pair repeated")
    require(Counter(r for r,_,_ in map(key,schedule)) == Counter({r:10 for r in range(1,39)}), "round partition invalid")
    rows = finals + next_games
    ids = [str(x.get("event_id") or "") for x in rows]
    require(len(rows) == 380 and "" not in ids and len(set(ids)) == 380, "result/pending identity partition invalid")
    require(len({key(x) for x in rows}) == 380 and {key(x) for x in rows} == {key(x) for x in schedule}, "fixture partition mismatch")
    scheduled = {key(x):x for x in schedule}
    require(all(x.get("estado") != "post" and not x.get("concluido") for x in next_games), "FINAL in pending")
    aggregates = {c:Counter() for c in clubs}
    for x in finals:
        r,a,b = key(x)
        ga,gb = x.get("placar_mandante"),x.get("placar_visitante")
        require(x.get("estado") == "post" and not x.get("adiado") and type(ga) is int and type(gb) is int and min(ga,gb)>=0, "invalid FINAL")
        require(scheduled[(r,a,b)].get("estado") == "post" and scheduled[(r,a,b)].get("concluido") is True, "calendar FINAL not confirmed")
        for c,gp,gc in ((a,ga,gb),(b,gb,ga)):
            z=aggregates[c]; z["jogos"]+=1; z["gp"]+=gp; z["gc"]+=gc; z["sg"]+=gp-gc
            z["vitorias"]+=int(gp>gc); z["empates"]+=int(gp==gc); z["derrotas"]+=int(gp<gc)
            z["pontos"]+=3*int(gp>gc)+int(gp==gc)
    for x in standings:
        c=x["time"]
        for field in ("jogos","gp","gc","sg","vitorias","empates","derrotas","pontos"):
            require(type(x[field]) is int and x[field]==aggregates[c][field], "table mismatch: "+c+"/"+field)
    require({x["pos"] for x in standings} == set(range(1,21)), "positions invalid")
    ordered=sorted(standings,key=lambda x:x["pos"])
    order_keys=[(x["pontos"],x["vitorias"],x["sg"],x["gp"]) for x in ordered]
    require(order_keys==sorted(order_keys,reverse=True), "table primary tiebreak mismatch")
    done=len(finals)==380
    require(not done or all(x["jogos"]==38 for x in standings), "final table requires 38 matches per club")
    return {
        "schema":1,"season":2026,"forecast_state":"FROZEN",
        "state":"FACTS_RECONCILED_PENDING_CBF" if done else "WAITING_FINAL",
        "concluded":len(finals),"remaining":len(next_games),
        "official_closure_certified":False,
        "reason":"Independent CBF confirmation and administrative/tiebreak reconciliation required" if done else "Await all 380 FINAL",
    }

def inspect(root=ROOT):
    f=verify(root)
    state=factual_state(read(root,"resultados.json"),read(root,"jogos.json"),read(root,"tabela.json"),read(root,"dados-br/calendario-completo.json"))
    return {**state,"forecast_revision":f["revision"],"sha256":f["sha256"]}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--verify-only",action="store_true")
    args=parser.parse_args()
    print(json.dumps(verify() if args.verify_only else inspect(),ensure_ascii=False,sort_keys=True))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
