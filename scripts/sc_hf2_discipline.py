"""Official discipline and REC Art. 15; factual only, no provider or forecast writes."""
from __future__ import annotations
import json
from datetime import datetime, timezone
from pathlib import Path
from itertools import groupby

ROOT=Path(__file__).resolve().parents[1]
PATH="dados-br/disciplina-cbf-2026.json"
SOURCE="https://www.cbf.com.br/futebol-brasileiro/tabelas/campeonato-brasileiro/serie-a/2026"
FIELDS=("pontos","jogos","vitorias","empates","derrotas","gp","gc","sg")
PRIMARY=("pontos","vitorias","sg","gp")
def name(v):return v.get("nome") if isinstance(v,dict) else v
def integer(v):return type(v) is int and v>=0
def assert_rows(rows):
    if (not isinstance(rows,list) or len(rows)!=20 or len({x["time"] for x in rows})!=20
        or [x["pos"] for x in rows]!=list(range(1,21))
        or any(not all(integer(x.get(k)) for k in (*FIELDS[:-1],"ca","cv")) or type(x.get("sg")) is not int
               or x["jogos"]>38 or x["vitorias"]+x["empates"]+x["derrotas"]!=x["jogos"]
               or x["pontos"]!=3*x["vitorias"]+x["empates"] or x["sg"]!=x["gp"]-x["gc"] for x in rows)):
        raise ValueError("SC-HF2 invalid official discipline table")
    if [tuple(x[k] for k in PRIMARY) for x in rows]!=sorted((tuple(x[k] for k in PRIMARY) for x in rows),reverse=True):
        raise ValueError("SC-HF2 official primary order invalid")
    return rows
def snapshot(rows,observed_at=None):
    return {"schema":1,"season":2026,"competition":"BRA-A","source":SOURCE,
            "observed_at":observed_at or datetime.now(timezone.utc).isoformat(),"standings":assert_rows(rows)}
def validate(doc):
    if (doc.get("schema"),doc.get("season"),doc.get("competition"),doc.get("source"))!=(1,2026,"BRA-A",SOURCE):
        raise ValueError("SC-HF2 source identity")
    at=datetime.fromisoformat(doc["observed_at"].replace("Z","+00:00"))
    if at.tzinfo is None:raise ValueError("SC-HF2 missing observation timezone")
    assert_rows(doc["standings"])
    return doc
def read_snapshot(root=ROOT):
    try:return validate(json.loads((root/PATH).read_bytes()))
    except (OSError,ValueError,KeyError,TypeError,AttributeError):return None
def write_json(path,data):
    tmp=path.with_suffix(".hf2.tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    tmp.replace(path)
def same_facts(rows,official):
    return len(rows)==len(official)==20 and {x["time"]:tuple(x[k] for k in FIELDS) for x in rows}=={x["time"]:tuple(x[k] for k in FIELDS) for x in official}
def h2h(matches,a,b):
    pair=[m for m in matches if {name(m.get("mandante")),name(m.get("visitante"))}=={a,b}
          and integer(m.get("placar_mandante")) and integer(m.get("placar_visitante"))]
    if len(pair)!=2 or {name(m["mandante"]) for m in pair}!={a,b}:return None
    p=sg=0
    for m in pair:
        ga,gb=m["placar_mandante"],m["placar_visitante"]
        if name(m["mandante"])!=a:ga,gb=gb,ga
        p+=3 if ga>gb else -3 if ga<gb else 0
        sg+=ga-gb
    return p or sg
# R1: explicit provider boxscore counts; missing, duplicate or non-integer is unknown.
def card_pair(competitor):
    if not isinstance(competitor,dict):return None
    stats=competitor.get("statistics")
    if not isinstance(stats,list):return None
    def get(key):
        found=[x for x in stats if isinstance(x,dict) and "".join(c for c in str(x.get("name") or x.get("abbreviation") or "").lower() if c.isascii() and c.isalpha())==key]
        if len(found)!=1:return None
        v=found[0].get("value")
        if v is None:v=found[0].get("displayValue")
        return int(v) if (type(v) is int and v>=0) or (isinstance(v,str) and v.isascii() and v.isdigit()) else None
    ca,cv=get("yellowcards"),get("redcards")
    return {"ca":ca,"cv":cv} if integer(ca) and integer(cv) else None

def provider_cards(home,away,boxscore=None):
    a,b=card_pair(home),card_pair(away)
    if a is None or b is None:
        teams=(boxscore or {}).get("teams",[]) if isinstance(boxscore,dict) else []
        if not isinstance(teams,list):return None
        def lookup(competitor):
            if not isinstance(competitor,dict):return None
            ident=str((competitor.get("team") or {}).get("id") or "")
            found=[t for t in teams if isinstance(t,dict) and ident and str((t.get("team") or {}).get("id") or "")==ident]
            return card_pair(found[0]) if len(found)==1 else None
        a,b=a or lookup(home),b or lookup(away)
    return {"source":"ESPN","home":a,"away":b} if a is not None and b is not None else None

def valid_provider(v):
    return isinstance(v,dict) and v.get("source")=="ESPN" and all(isinstance(v.get(k),dict) and all(integer(v[k].get(c)) for c in ("ca","cv")) for k in ("home","away"))

def match_identity(m):
    return (str(m.get("event_id") or ""),name(m.get("mandante")),name(m.get("visitante")),m.get("placar_mandante"),m.get("placar_visitante"))

def retain_provider(current,prior):
    # First complete explicit FINAL observation wins over a missing/stale/conflicting
    # retry. CBF can correct it later without modifying the ESPN evidence.
    old=prior.get("disciplina_espn") if isinstance(prior,dict) else None
    if (current.get("estado")=="post" and prior and prior.get("estado")=="post"
        and match_identity(current)==match_identity(prior) and valid_provider(old)):
        current["disciplina_espn"]=old
    if current.get("estado")!="post" or not valid_provider(current.get("disciplina_espn")):
        current.pop("disciplina_espn",None)

def provisional_totals(rows,matches,doc):
    # R38: exactly one missing match per club, anchored in the 37-game CBF
    # snapshot. Never infer coverage from date, assume zero, or sum a duplicate.
    if not doc:return {}
    official={x["time"]:x for x in doc["standings"]}
    out={}
    for row in rows:
        o=official.get(row["time"])
        if not o or o["jogos"]!=37 or row["jogos"]!=38:continue
        candidates=[m for m in matches if m.get("rodada")==38 and row["time"] in (name(m.get("mandante")),name(m.get("visitante")))]
        if len(candidates)!=1:continue
        m=candidates[0];h,a=m.get("placar_mandante"),m.get("placar_visitante")
        v=m.get("disciplina_espn")
        if not integer(h) or not integer(a) or not valid_provider(v):continue
        home=name(m["mandante"])==row["time"]
        gf,ga=(h,a) if home else (a,h)
        delta={"jogos":1,"pontos":3 if gf>ga else 1 if gf==ga else 0,"vitorias":int(gf>ga),"empates":int(gf==ga),"derrotas":int(gf<ga),"gp":gf,"gc":ga,"sg":gf-ga}
        if not all(row[k]==o[k]+delta[k] for k in FIELDS):continue
        c=v["home" if home else "away"]
        out[row["time"]]={"ca":o["ca"]+c["ca"],"cv":o["cv"]+c["cv"]}
    return out

def rank(rows,matches,doc=None,uncertain=()):
    """Return rows, explicit uncertainty ranges; no alphabetical sporting claim."""
    base=[dict(x) for x in rows]
    cards={x["time"]:x for x in doc["standings"]} if doc else {}
    uncertain=set(uncertain)
    provisional=provisional_totals(base,matches,doc)
    for x in base:x.pop("desempate_provisorio",None)
    out=[]
    for _,group in groupby(sorted(base,key=lambda x:tuple(-x[k] for k in PRIMARY)),key=lambda x:tuple(x[k] for k in PRIMARY)):
        g=list(group)
        def add(items,reason=None):
            lo=len(out)+1;hi=lo+len(items)-1
            for x in items:
                x["pos"]=len(out)+1
                if reason:x["desempate_pendente"]={"criterio":reason,"inicio":lo,"fim":hi}
                else:x.pop("desempate_pendente",None)
                out.append(x)
        if len(g)==1:add(g);continue
        if len(g)==2:
            h=h2h(matches,g[0]["time"],g[1]["time"])
            if h is None:add(g,"confronto_direto");continue
            if h!=0:add(g if h>0 else g[::-1]);continue
        def counts(x):
            o=cards.get(x["time"])
            if x["time"] in uncertain:return None
            return o if o and all(x[k]==o[k] for k in FIELDS) else provisional.get(x["time"])
        if not all(counts(x) is not None for x in g):
            add(g,"disciplina");continue
        temporary=any(x["time"] in provisional for x in g)
        if temporary:
            for x in g:x["desempate_provisorio"]="ESPN"
        def key(x):return counts(x)["cv"],counts(x)["ca"]
        for _,sub in groupby(sorted(g,key=key),key=key):
            items=list(sub);add(items,("disciplina" if temporary else "sorteio") if len(items)>1 else None)
    return out
def apply_official(table,results,doc):
    """Reconcile only exact per-club facts. A real lottery needs separate official evidence."""
    rows=table["tabela"];official=doc["standings"]
    if not same_facts(rows,official):return False
    calc=rank(rows,results["resultados"],doc)
    pending=[x for x in calc if x.get("desempate_pendente")]
    # Before the end, CBF positions are documentary facts, not a forecast.
    if all(x["jogos"]==38 for x in official):
        if pending:raise ValueError("SC-HF2 final tie requires official lottery/direct confrontation evidence")
        if [x["time"] for x in calc]!=[x["time"] for x in official]:
            raise ValueError("SC-HF2 REC order diverges from CBF; administrative reconciliation required")
    by={x["time"]:x for x in rows}
    new=[]
    for o in official:
        x=dict(by[o["time"]]);x["pos"]=o["pos"];x.pop("desempate_pendente",None);x.pop("desempate_provisorio",None);new.append(x)
    changed=new!=rows
    if changed:table["tabela"]=new
    return changed
def reconcile_factual(table,results,root=ROOT):
    """No external request; preserve valid facts even while CBF confirmation is pending."""
    doc=read_snapshot(root)
    if doc and same_facts(table["tabela"],doc["standings"]):
        try:
            apply_official(table,results,doc)
            return table
        except ValueError as e:
            print("::warning::"+str(e))
    table["tabela"]=rank(sorted(table["tabela"],key=lambda x:x.get("pos",999)),results["resultados"],doc)
    return table

def discipline_rows(rows):
    return [{"time":x["time"],"jogos":x["jogos"],"ca":x["ca"],"cv":x["cv"]} for x in rows]
def proof_valid(proof):
    try:
        d=proof["discipline"];s=proof["standings"]
        return (proof.get("discipline_schema")==1 and len(d)==len(s)==20 and
                [(x["time"],x["jogos"]) for x in d]==[(x["time"],x["jogos"]) for x in s]
                and all(x["jogos"]==38 and integer(x.get("ca")) and integer(x.get("cv")) for x in d))
    except (TypeError,KeyError,AttributeError):return False
def save_if_current(root,table,results,doc):
    if not same_facts(table["tabela"],doc["standings"]):
        raise ValueError("SC-HF2 CBF sporting facts differ; retain previous snapshot")
    old=read_snapshot(root)
    if old and any(x["jogos"]<next(o["jogos"] for o in old["standings"] if o["time"]==x["time"]) for x in doc["standings"]):
        raise ValueError("SC-HF2 regressive CBF snapshot")
    if old and old["standings"]==doc["standings"]:doc=old
    if not old or old["standings"]!=doc["standings"]:write_json(root/PATH,doc)
    changed=apply_official(table,results,doc)
    if changed:write_json(root/"tabela.json",table)
    return doc
def guard_candidate(root,baseline):
    """Do not overwrite a newer committed official observation on full-updater CAS."""
    current=read_snapshot(root)
    old=validate(json.loads(baseline.read_bytes())) if baseline.is_file() else None
    if old and (not current or any(x["jogos"] < {o["time"]:o["jogos"] for o in old["standings"]}.get(x["time"],39) for x in current["standings"]) or datetime.fromisoformat(old["observed_at"].replace("Z","+00:00"))>datetime.fromisoformat(current["observed_at"].replace("Z","+00:00"))):
        write_json(root/PATH,old);current=old
    if current:
        table=json.loads((root/"tabela.json").read_bytes());results=json.loads((root/"resultados.json").read_bytes())
        try:
            if apply_official(table,results,current):write_json(root/"tabela.json",table)
        except ValueError as e:
            print("::warning::"+str(e)+"; factual update remains independent of official tie adjudication")
def guard_provider(root,baseline):
    # CAS: retain only identity/score-matched evidence from the current main.
    # Recompute positions using the official snapshot present after reset.
    if not baseline.is_file():return
    prior=json.loads(baseline.read_bytes())
    by={str(m.get("event_id")):m for m in prior["resultados"]}
    results=json.loads((root/"resultados.json").read_bytes())
    events=json.loads((root/"espn_eventos.json").read_bytes())
    for m in results["resultados"]:retain_provider(m,by.get(str(m.get("event_id"))))
    by={str(m.get("event_id")):m for m in results["resultados"]}
    for e in events["eventos"]:retain_provider(e,by.get(str(e.get("event_id"))))
    table=json.loads((root/"tabela.json").read_bytes())
    for rel,data in (("resultados.json",results),("espn_eventos.json",events),("tabela.json",reconcile_factual(table,results,root))):
        path=root/rel
        if json.loads(path.read_bytes())!=data:write_json(path,data)

def certify_public(site):
    from urllib.request import Request,urlopen
    import hashlib,time
    files=(PATH,"js/br-classificacao-live.js","sl02/app.js","sl02/design.css","js/br-data-manifest.js")
    validate(json.loads((site/PATH).read_bytes()))
    for rel in files:
        expected=(site/rel).read_bytes();digest=hashlib.sha256(expected).hexdigest()
        for attempt in range(4):
            try:
                req=Request("https://formuladogol.com.br/"+rel+"?hf2="+digest[:16],
                            headers={"Cache-Control":"no-cache","Accept-Encoding":"identity","User-Agent":"FDG-SC-HF2/1"})
                with urlopen(req,timeout=20) as response:
                    actual=response.read(len(expected)+1)
                if actual==expected:break
            except OSError:pass
            if attempt==3:raise ValueError("SC-HF2 public bytes mismatch "+rel)
            time.sleep(3)
        print("SC-HF2 LIVE SHA-256",rel,digest)
    print("SC-HF2 public discipline and frontend PASS")

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();g=p.add_mutually_exclusive_group(required=True)
    g.add_argument("--guard-baseline",type=Path);g.add_argument("--guard-provider",type=Path);g.add_argument("--public-site",type=Path);a=p.parse_args()
    if a.guard_baseline:guard_candidate(ROOT,a.guard_baseline)
    elif a.guard_provider:guard_provider(ROOT,a.guard_provider)
    else:certify_public(a.public_site)
