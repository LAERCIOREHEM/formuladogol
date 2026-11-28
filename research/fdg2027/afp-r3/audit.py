"""R3 private coverage audit and bounded provider recovery. No production writes."""
import collections as C, datetime as dt, hashlib, json, os, sys, tarfile, zipfile, subprocess, io
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE.parent/"e02"))
import player_data_discovery as b
import historical_r2 as r2
import historical_r3 as r3

LOCK=json.loads((HERE/"source-lock.json").read_text())
ROLES={"goleiro":"G","defensor":"D","meio campista":"M","meia":"M","atacante":"F"}
METRICS={"minutes":("games","minutes"),"goals":("goals","total"),"assists":("goals","assists"),"shots":("shots","total"),"shots_on_target":("shots","on"),"passes":("passes","total"),"key_passes":("passes","key"),"pass_accuracy":("passes","accuracy"),"tackles":("tackles","total"),"interceptions":("tackles","interceptions"),"blocks":("tackles","blocks"),"duels":("duels","total"),"duels_won":("duels","won"),"saves":("goals","saves")}
def load(p):return json.loads(p.read_text(encoding="utf-8"))
def save(p,v):p.write_text(json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n",encoding="utf-8")
def gh(s):return subprocess.check_output(["gh","api",s])
def download(w):
    for x in LOCK["sources"]:
        m=json.loads(gh("repos/"+LOCK["repo"]+"/actions/artifacts/"+str(x["id"])))
        assert m["name"]==x["name"] and not m["expired"] and m["digest"]=="sha256:"+x["sha256"] and m["workflow_run"]["id"]==x["run"] and m["workflow_run"]["head_sha"]==x["commit"]
        r=json.loads(gh("repos/"+LOCK["repo"]+"/actions/runs/"+str(x["run"])))
        assert r["head_branch"]=="main" and r["status"]=="completed" and r["conclusion"]=="success" and r["head_sha"]==x["commit"]
        raw=gh("repos/"+LOCK["repo"]+"/actions/artifacts/"+str(x["id"])+"/zip")
        assert hashlib.sha256(raw).hexdigest()==x["sha256"]
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            assert z.namelist()==[x["member"]] and 0<z.getinfo(x["member"]).file_size<100_000_000
            (w/x["out"]).write_bytes(z.read(x["member"]))
    print("AFP-R3 pinned encrypted inputs verified")
def read_rank(w):
    with tarfile.open(w/"preview.tar","r:") as t:
        members=[m for m in t.getmembers() if m.name.removeprefix("./")=="ranking.json"]
        assert len(members)==1 and members[0].isfile() and members[0].size<20_000_000
        v=json.load(t.extractfile(members[0]))
    assert v["publication"]=="PRIVATE_RESEARCH" and v["version"]=="AFP-R1.1"
    return v["seasons"]["2026"]["rows"]
def canonical_clubs(roster):
    m={b.club(k):k for k in roster}
    assert len(m)==20
    return m
def identity_candidates(rank,roster):
    idx=C.defaultdict(set); names={}
    for c,rr in roster.items():
        for p in rr:
            role=ROLES.get(b.norm(p.get("posicao")))
            if role and p.get("id"):
                pid=str(p["id"]);idx[b.club(c),b.norm(p["nome"]),role].add(pid);names[pid]=p["nome"]
    hit=[]
    for r in rank:
        ids=idx[b.club(r["club"]),b.norm(r["name"]),r["position"]]
        if len(ids)==1:hit.append((r,next(iter(ids))))
    inv=C.Counter(pid for r,pid in hit)
    return [(r,pid) for r,pid in hit if inv[pid]==1]
def key_provider(f):return (b.club(b.get(f,"teams","home","name")),b.club(b.get(f,"teams","away","name")))
def key_public(f):return (b.club(f["mandante"]["nome"]),b.club(f["visitante"]["nome"]))
def number(v):return type(v) in (int,float) and v>=0
def scan(state,roster,rank,season=None):
    cmap=canonical_clubs(roster);cat=state["catalog"]["2026"]; finals=load(ROOT/"resultados.json")["resultados"]
    published=load(ROOT/"research/fdg2027/afp-r1/approved-ranking.json")["seasons"]["2026"]["rows"]
    assert len({key_public(g) for g in finals})==len(finals)
    pc={key_public(g):g for g in finals}
    bypair=C.defaultdict(list)
    for fid,g in cat.items():bypair[key_provider(g)].append((fid,g))
    matched={};mismatches=[];missing=[]
    for k,g in pc.items():
        hs=bypair.get(k,[])
        if len(hs)!=1:missing.append(g["event_id"]);continue
        fid,f=hs[0]
        if (b.get(f,"goals","home"),b.get(f,"goals","away"))!=(g["placar_mandante"],g["placar_visitante"]):
            mismatches.append(g["event_id"]);continue
        matched[fid]=g["event_id"]
    info={c:{"fixtures":0,"valid_players":0,"detailed":0,"participant_ids":set(),"eligible_private":0,"published":0,"normalized_unique_eligible":0,"player_season_positive":set()} for c in roster}
    players={};counts=C.Counter();field=C.Counter();nulls=C.Counter();denom=0;gaps=[];unknown=set();invalid_minutes=0;active_rows=0
    for fid,f in cat.items():
        clubs=[cmap.get(k,k) for k in key_provider(f)]
        if any(c not in info for c in clubs):unknown.update(c for c in clubs if c not in info)
        old=state["historical"].get(fid,{})
        valid,detail=r3.assess(old,f)
        counts["valid_players"]+=valid;counts["detailed"]+=detail
        for c in clubs:
            if c in info:
                info[c]["fixtures"]+=1;info[c]["valid_players"]+=valid;info[c]["detailed"]+=detail
        if not detail:gaps.append({"fixture":fid,"clubs":clubs,"player_groups_valid":valid})
        if not valid:continue
        for group in b.arr(old.get("players")):
            c=cmap.get(b.club(b.get(group,"team","name")))
            if c not in info:continue
            for p in b.arr(group.get("players")):
                pid=str(b.get(p,"player","id") or "");s=b.arr(p.get("statistics"))
                if not pid or not s:continue
                s=s[0];m=b.get(s,"games","minutes")
                if not number(m) or m<=0:continue
                if m>90 or int(m)!=m:invalid_minutes+=1
                active_rows+=1;denom+=1;info[c]["participant_ids"].add(pid)
                v=players.setdefault(pid,{"names":set(),"clubs":{},"matches":set(),"roles":set()})
                v["names"].add(b.get(p,"player","name") or "")
                v["matches"].add(fid)
                role=b.get(s,"games","position")
                if role:v["roles"].add(role)
                st=v["clubs"].setdefault(c,{"minutes":0,"matches":set()});st["minutes"]+=m;st["matches"].add(fid)
                for metric,path in METRICS.items():
                    x=b.get(s,*path)
                    if number(x) or (metric=="pass_accuracy" and isinstance(x,str) and x.strip()):field[metric]+=1
                    elif x is None:nulls[metric]+=1
    for r in rank:
        c=cmap.get(b.club(r["club"]))
        if c in info:info[c]["eligible_private"]+=bool(r["eligible"])
    normalized=identity_candidates(rank,roster)
    for r,pid in normalized:
        c=cmap.get(b.club(r["club"]))
        if c in info and r["eligible"]:info[c]["normalized_unique_eligible"]+=1
    for r in published:info[r["club"]]["published"]+=1
    season_ids=set();season_only=set();season_minutes={}
    if season is not None:
        for row in season:
            pid=str(b.get(row,"player","id") or "")
            if not pid:continue
            for s in b.arr(row.get("statistics")):
                if b.get(s,"league","id")!=71 or b.get(s,"league","season")!=2026:continue
                c=cmap.get(b.club(b.get(s,"team","name")))
                m=b.get(s,"games","minutes");apps=b.get(s,"games","appearences")
                if c not in info or not ((number(m) and m>0) or (number(apps) and apps>0)):continue
                info[c]["player_season_positive"].add(pid);season_ids.add(pid)
                if number(m):season_minutes[pid,c]=m
        season_only=season_ids-set(players)
    minute_pairs=[]
    for (pid,c),m in season_minutes.items():
        if pid in players and c in players[pid]["clubs"]:minute_pairs.append((m,players[pid]["clubs"][c]["minutes"]))
    report={"version":"AFP-R3","snapshot":dt.datetime.now(dt.timezone.utc).isoformat(),"public_finals":len(finals),"provider_catalogued":len(cat),"public_finals_matched_by_clubs_score":len(matched),"unmatched_public":len(missing),"score_conflicts":len(mismatches),"provider_only":len(cat)-len(matched),"valid_player_fixtures":counts["valid_players"],"detailed_fixtures":counts["detailed"],"participant_ids":len(players),"multi_club_ids":sum(len(v["clubs"])>1 for v in players.values()),"active_rows":active_rows,"minutes_convention_review_rows":invalid_minutes,"private_observed":len(rank),"private_eligible":sum(bool(r["eligible"]) for r in rank),"published":len(published),"normalized_unique_eligible":sum(bool(r["eligible"]) for r,pid in normalized),"unknown_club_labels":len(unknown),"clubs":{},"field_availability_pct":{k:round(100*field[k]/denom,2) if denom else None for k in METRICS},"season_endpoint_positive_ids":len(season_ids) if season is not None else None,"season_endpoint_only_ids":len(season_only) if season is not None else None,"season_vs_fixture_minutes":{"pairs":len(minute_pairs),"exact":sum(a==b for a,b in minute_pairs)} if season is not None else None,"rights_certified":False,"semantic_certified":False,"identity_certified":False,"publication":"BLOCKED","limitations":["Normalized name+club+role is candidate evidence, not verified identity","Census requires independent full fixture and participation reconciliation","Provider nulls preserved; field availability is not semantic certification","Season endpoint and fixture minutes may differ; no silent imputation"]}
    for c,v in info.items():report["clubs"][c]={k:len(x) if isinstance(x,set) else x for k,x in v.items()}
    private={"gaps":gaps,"public_missing_ids":missing,"public_score_conflicts":mismatches,"fixture_bridge":matched,"participants":{pid:{"names":sorted(v["names"]),"roles":sorted(v["roles"]),"matches":sorted(v["matches"]),"clubs":{c:{"minutes":x["minutes"],"matches":sorted(x["matches"])} for c,x in v["clubs"].items()}} for pid,v in players.items()},"season_only_ids":sorted(season_only),"identity_candidates":[{"player":r["name"],"club":r["club"],"position":r["position"],"espn_candidate_id":pid,"eligible":r["eligible"]} for r,pid in normalized]}
    return report,private
def recover(probe,state):
    if not probe.verify_football():return [],False,False
    if probe.plan!="pro":probe.halted="expected_existing_pro";return [],False,False
    if not r3.catalogue(probe,state,2026):return [],False,False
    cat=state["catalog"]["2026"];page=1;total=None;season=[];page_ok=False;seen=set()
    while page<=60:
        q=probe.call("football","players",{"league":71,"season":2026,"page":page})
        if q is None:break
        rows=b.arr(q.get("response"));paging=q.get("paging",{})
        if paging.get("current")!=page or type(paging.get("total")) is not int or not 1<=paging["total"]<=60 or (total is not None and total!=paging["total"]) or not rows:break
        total=paging["total"]
        ids=[str(b.get(x,"player","id") or "") for x in rows]
        if "" in ids or len(set(ids))!=len(ids) or seen.intersection(ids):break
        seen.update(ids);season.extend(rows)
        if page==total:page_ok=True;break
        page+=1
    # Endpoint-specific repair; never overwrite a valid player payload with a weaker one.
    gaps=[fid for fid,f in cat.items() if not r3.assess(state["historical"].get(fid,{}),f)[1]]
    for fid in gaps:
        if probe.halted:break
        f=cat[fid];old=state["historical"].get(fid,{})
        valid,detail=r3.assess(old,f)
        if not valid:
            q=probe.call("football","fixtures/players",{"fixture":fid})
            if q is not None:
                candidate={**f,**old,"players":b.arr(q.get("response"))}
                if r2.validate_football(candidate,f):old=candidate;valid=True
        if not valid:continue
        if not detail:
            groups=b.arr(old.get("lineups"))
            if len(groups)!=2 or not all(len(b.arr(g.get("startXI")))==11 for g in groups):
                q=probe.call("football","fixtures/lineups",{"fixture":fid})
                if q is not None:
                    rows=b.arr(q.get("response"));ids={str(b.get(f,"teams",s,"id")) for s in ("home","away")}
                    if len(rows)==2 and {str(b.get(g,"team","id")) for g in rows}==ids and all(len(b.arr(g.get("startXI")))==11 and len({str(b.get(x,"player","id") or "") for x in g["startXI"]})==11 and all(b.get(x,"player","id") for x in g["startXI"]) for g in rows):old={**old,"lineups":rows}
            if not isinstance(old.get("events"),list):
                q=probe.call("football","fixtures/events",{"fixture":fid})
                if q is not None and isinstance(q.get("response"),list):old={**old,"events":q["response"]}
        if r2.validate_football(old,f):state["historical"][fid]=old;r2.save(probe.path,state)
    return season,page_ok,True
def selftest():
    assert b.club("Athletico Paranaense")==b.club("Athletico-PR")
    assert b.club("RB Bragantino")==b.club("Bragantino")
    assert b.club("Chapecoense-SC")==b.club("Chapecoense")
    roster={"Athletico-PR":[{"id":"1","nome":"João","posicao":"Meia"}],"Bragantino":[{"id":"2","nome":"João","posicao":"Meia"}]}
    rows=[{"name":"João","club":"Athletico Paranaense","position":"M","eligible":True},{"name":"João","club":"RB Bragantino","position":"M","eligible":True}]
    assert len(identity_candidates(rows,roster))==2
    assert len(identity_candidates(rows+[dict(rows[0])],roster))==1
    assert not number(None) and number(0) and not number(True)
    print("AFP-R3 identity aliases, ambiguity and explicit zero tests PASS")
def main():
    if sys.argv[1]=="test":selftest();return
    w=Path(sys.argv[2]).resolve()
    assert ROOT not in w.parents and w!=ROOT
    if sys.argv[1]=="download":download(w);return
    roster=load(ROOT/"dados-br/elencos.json")["elencos"];rank=read_rank(w);state=r2.load(w/"state.json")
    if sys.argv[1]=="baseline":
        report,private=scan(state,roster,rank)
    elif sys.argv[1]=="recover":
        probe=r3.Probe({"football":os.environ.get("API_FOOTBALL_KEY","")},state,w/"state.json",120)
        season,complete,catalog_ok=recover(probe,state)
        report,private=scan(state,roster,rank,season)
        report.update(api_requests=probe.used["football"],plan=state["provider_checks"].get("r3_status"),stop_reason=probe.halted,season_pagination_complete=complete,catalogue_refreshed=catalog_ok,endpoint_attempts=dict(C.Counter(x["endpoint"] for x in probe.calls)),endpoint_statuses=dict(C.Counter(x["status"] for x in probe.calls)))
        save(w/"season-private.json",season)
    else:raise ValueError("mode")
    save(w/"report.json",report);save(w/"audit-private.json",private)
    print("AFP-R3 AGGREGATE "+json.dumps(report,ensure_ascii=False,sort_keys=True))
if __name__=="__main__":
    os.umask(0o077);main()
