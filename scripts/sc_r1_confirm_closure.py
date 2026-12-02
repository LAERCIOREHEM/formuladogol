"""SC-R1 official CBF standings confirmation. No paid API and no forecast writes."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from atualizar_espn import para_canonico
from fontes_brasileirao import _TabelaHTMLParser, normalizar_texto
from scripts.af_season_freeze import read, verify, factual_state, standings_projection, factual_revision, OFFICIAL_PROOF, CBF_URL

from scripts import sc_hf2_discipline as discipline

def parse_standings(html, include_discipline=False):
    parser=_TabelaHTMLParser()
    parser.feed(html)
    parser.close()
    rows=[]
    active=False
    fields=("pontos","jogos","vitorias","empates","derrotas","gp","gc","sg")
    for row in parser.rows:
        headers=[normalizar_texto(cell) for cell in row]
        if any("classificacao" in h for h in headers) and all(any(h==k or h.startswith(k+" ") for h in headers) for k in ("pts","j","v","e","d","gp","gc","sg")):
            if include_discipline:
                cols={k:[i for i,h in enumerate(headers) if h==k or h.startswith(k+" ")] for k in ("sg","ca","cv")}
                if any(len(v)!=1 for v in cols.values()) or cols["ca"][0]!=cols["sg"][0]+1 or cols["cv"][0]!=cols["ca"][0]+1:
                    raise ValueError("CBF official CA/CV columns missing or reordered")
            active=True
            rows=[]
            continue
        if not active:
            continue
        for i,cell in enumerate(row):
            label=re.sub(r"^\s*\d{1,2}(?=\D|$)[ |.:º]*", "", cell)
            label=re.sub(r"^\s*(?:[+-]\s*\d+|0)[ |]*", "", label).strip(" |")
            # The crest alt and team anchor can repeat the club name.
            normalized=normalizar_texto(label)
            team=("São Paulo" if re.search(r"\bsao paulo\b",normalized) else
                  "Atlético-MG" if re.search(r"\batletico[- ]mg\b",normalized) else
                  para_canonico(label))
            if not team or len(row)<i+9:
                continue
            values=row[i+1:i+9]
            if not all(re.fullmatch(r"[+-]?\d+",v.strip()) for v in values):
                continue
            position=re.match(r"^\s*(\d{1,2})(?:\D|$)",row[0])
            if not position or int(position.group(1))!=len(rows)+1:
                raise ValueError(f"CBF position missing or inconsistent; expected {len(rows)+1}, row={row[:10]!r}")
            entry={"pos":int(position.group(1)),"time":team,**dict(zip(fields,map(int,values)))}
            if include_discipline:
                cards=row[i+9:i+11]
                if len(cards)!=2 or not all(re.fullmatch(r"\d+",v.strip()) for v in cards):
                    raise ValueError("CBF official CA/CV missing: "+team)
                entry.update(ca=int(cards[0]),cv=int(cards[1]))
            rows.append(entry)
            break
        if len(rows)==20:
            if len({x["time"] for x in rows})!=20:
                raise ValueError("CBF duplicate club")
            return discipline.assert_rows(rows) if include_discipline else rows
    raise ValueError("CBF standings incomplete or changed layout")

def get_html():
    # Do not certify an official result via the legacy insecure TLS fallback.
    try:
        from curl_cffi import requests
        response=requests.get(CBF_URL,impersonate="chrome",timeout=25,verify=True)
        response.raise_for_status()
        if not response.url.startswith("https://www.cbf.com.br/"):
            raise ValueError("CBF redirected outside verified host")
        return response.text
    except Exception:
        req=Request(CBF_URL,headers={"User-Agent":"Mozilla/5.0","Accept-Language":"pt-BR"})
        with urlopen(req,timeout=25) as response:
            if not response.geturl().startswith("https://www.cbf.com.br/"):
                raise ValueError("CBF redirected outside verified host")
            return response.read().decode(response.headers.get_content_charset() or "utf-8")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--probe",action="store_true",help="Read-only parser probe against current CBF table")
    parser.add_argument("--refresh-discipline",action="store_true",help="Refresh official discipline on matching factual table, no forecast writes")
    args=parser.parse_args()
    verify()
    results,pending,table,calendar=[read(ROOT,p) for p in ("resultados.json","jogos.json","tabela.json","dados-br/calendario-completo.json")]
    state=factual_state(results,pending,table,calendar)
    if not args.probe and not args.refresh_discipline and state["concluded"]!=380:
        print("SC-R1: awaiting all 380 FINAL; no CBF request")
        return 0
    official_with_cards=parse_standings(get_html(),include_discipline=True)
    doc=discipline.snapshot(official_with_cards)
    if not discipline.same_facts(table["tabela"],official_with_cards):
        raise ValueError("CBF per-club sporting facts do not exactly match factual standings")
    if args.probe:
        discipline.apply_official(table,results,doc)
        print("SC-HF2 CBF standings and CA/CV verified:",len(official_with_cards),"clubs;",official_with_cards[0]["jogos"],"matches for leader")
        return 0
    doc=discipline.save_if_current(ROOT,table,results,doc)
    official=standings_projection({"tabela":official_with_cards})
    if official!=standings_projection(table):
        raise ValueError("CBF standings do not exactly match factual standings")
    if args.refresh_discipline:
        print("SC-HF2 official discipline refreshed:",len(official),"clubs")
        return 0
    if any(x["jogos"]!=38 for x in official):
        raise ValueError("CBF standings not final")
    path=ROOT/OFFICIAL_PROOF
    revision=factual_revision(results,table)
    if path.exists():
        previous=read(ROOT,OFFICIAL_PROOF)
        if previous.get("factual_revision")==revision and previous.get("standings")==official and previous.get("source")==CBF_URL and discipline.proof_valid(previous) and previous["discipline"]==discipline.discipline_rows(official_with_cards):
            print("SC-R1: existing official proof is current")
            return 0
    payload={"schema":1,"season":2026,"source":CBF_URL,"verified_at":datetime.now(timezone.utc).isoformat(),"factual_revision":revision,"standings":official,"discipline_schema":1,"discipline":discipline.discipline_rows(official_with_cards)}
    tmp=path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload,ensure_ascii=False,separators=(",",":"))+"\n",encoding="utf-8")
    tmp.replace(path)
    print("SC-R1: CBF final standings reconciled, 20 clubs x 38 matches")
    return 0

if __name__=="__main__":
    raise SystemExit(main())
