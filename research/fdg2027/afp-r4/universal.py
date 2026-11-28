"""Universal private player census and experimental role-conditioned index.
No minimum minutes or confidence exclusions; no raw data publication.
"""
import collections as C, datetime as dt, json, math, os, statistics as S, sys, urllib.request, urllib.parse, urllib.error, time
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE.parent/"afp-r3-study"))
import study as study
a=study.a
b=a.b
ROLE={"G":"G","D":"D","M":"M","F":"F","Goalkeeper":"G","Defender":"D","Midfielder":"M","Attacker":"F","Forward":"F","GK":"G","DF":"D","MF":"M","FW":"F"}
# Initial experimental coefficients, not a certified rating model. Counts are per 90;
# no implicit zero from a null, no inferred xG, no opposition/causal quality claim.
FEATURES={
"G":{"save_eff":30,"saves":25,"conceded":-20,"passes":10,"pass_eff":10,"red":-5},
"D":{"tackles":22,"interceptions":18,"blocks":12,"duel_eff":20,"passes":10,"key_passes":8,"assists":5,"red":-5},
"M":{"key_passes":22,"assists":15,"goals":10,"passes":15,"pass_eff":8,"duel_eff":12,"tackles":10,"interceptions":8},
"F":{"goals":30,"shots_on_target":18,"shot_eff":12,"assists":15,"key_passes":10,"dribble_eff":8,"duel_eff":7}}
PATHS={**a.METRICS,"conceded":("goals","conceded"),"dribbles":("dribbles","attempts"),"dribbles_success":("dribbles","success"),"red":("cards","red"),"yellow":("cards","yellow")}
def num(v):
    if isinstance(v,bool) or v is None:return None
    try:n=float(v)
    except (ValueError,TypeError,OverflowError):return None
    return n if math.isfinite(n) and n>=0 else None
def count(v):
    n=num(v)
    return int(n) if n is not None and n.is_integer() else None
def ratio(n,d):
    return n/d if n is not None and d is not None and d>0 and n<=d else None
def sumknown(xs):
    xs=list(xs)
    return sum(xs) if xs and all(x is not None for x in xs) else None
def role(s):return ROLE.get(str(s or ""))
def add(p,club,name):
    v=p.setdefault(club,{"name":name,"matches":{},"season":None,"roles":C.Counter(),"source_conflicts":[]})
    if not v["name"]:v["name"]=name
    return v
def stats(s):
    return {k:count(b.get(s,*path)) for k,path in PATHS.items() if k!="pass_accuracy"}
def participation(s):
    return (num(b.get(s,"games","minutes")) or 0)>0 or (num(b.get(s,"games","appearences")) or 0)>0
def season_map(season,cmap):
    out={}
    for r in season:
        pid=str(b.get(r,"player","id") or "");name=b.get(r,"player","name")
        if not pid or not name:continue
        for s in b.arr(r.get("statistics")):
            if b.get(s,"league","id")!=71 or b.get(s,"league","season")!=2026 or not participation(s):continue
            club=cmap.get(b.club(b.get(s,"team","name")))
            if not club:continue
            v=add(out.setdefault(pid,{}),club,name)
            if v["season"] is not None and v["season"]!=s:
                v["source_conflicts"].append("duplicate_season_stint");continue
            v["season"]=s
            rr=role(b.get(s,"games","position"))
            if rr:v["roles"][rr]+=max(1,num(b.get(s,"games","minutes")) or 0)
    return out
def event_goals(f,expected):
    # A score-reconciled complete goal event ledger establishes actual zeros for
    # participating players, not an indiscriminate null-to-zero rule.
    events=f.get("events")
    if not isinstance(events,list):return None
    ids=[str(b.get(expected,"teams",k,"id")) for k in ("home","away")]
    goals=C.Counter();assists=C.Counter();team_goals=C.Counter();seen=set()
    for x in events:
        if str(x.get("type","")).lower()!="goal":continue
        detail=str(x.get("detail","")).lower()
        if detail in ("missed penalty","penalty missed","goal cancelled","cancelled goal"):continue
        if detail not in ("normal goal","penalty","own goal"):return None
        tid=str(b.get(x,"team","id") or "");pid=str(b.get(x,"player","id") or "")
        if tid not in ids or not pid:return None
        key=(tid,pid,detail,b.get(x,"time","elapsed"),b.get(x,"time","extra"))
        if key in seen:return None
        seen.add(key);team_goals[tid]+=1
        if detail!="own goal":
            goals[tid,pid]+=1
            aid=b.get(x,"assist","id")
            if aid:assists[tid,str(aid)]+=1
    if [team_goals[i] for i in ids]!=[b.get(expected,"goals","home"),b.get(expected,"goals","away")]:return None
    return goals,assists
def collect(state,season,roster):
    cmap=a.canonical_clubs(roster);players=season_map(season,cmap)
    fixtures=state["catalog"]["2026"];audit=C.Counter();gaps=[];club_games=C.Counter()
    for fid,expected in fixtures.items():
        for side in ("home","away"):
            club=cmap.get(b.club(b.get(expected,"teams",side,"name")))
            if club:club_games[club]+=1
        f=state["historical"].get(fid,{})
        valid,detail=a.r3.assess(f,expected);audit["valid_player_fixtures"]+=valid;audit["detailed_fixtures"]+=detail
        if not detail:gaps.append(fid)
        if not valid:continue
        ledger=event_goals(f,expected);audit["goal_ledger_reconciled"]+=ledger is not None
        # Reconcile all score-bearing events first; unmatched scorer ids flag the fixture.
        active=set()
        for group in b.arr(f.get("players")):
            tid=str(b.get(group,"team","id"))
            for r in b.arr(group.get("players")):
                if any((num(b.get(s,"games","minutes")) or 0)>0 for s in b.arr(r.get("statistics"))):
                    active.add((tid,str(b.get(r,"player","id") or "")))
        if ledger is not None and any(k not in active for k in ledger[0]):
            audit["goal_scorer_without_minutes"]+=1;ledger=None
        for group in b.arr(f.get("players")):
            tid=str(b.get(group,"team","id"));club=cmap.get(b.club(b.get(group,"team","name")))
            if not club:continue
            for r in b.arr(group.get("players")):
                pid=str(b.get(r,"player","id") or "");ss=b.arr(r.get("statistics"))
                if not pid or not ss:continue
                s=ss[0];m=count(b.get(s,"games","minutes"))
                # Keep documented positive minutes, including stoppage-time convention.
                if m is None or m<=0:continue
                name=b.get(r,"player","name");v=add(players.setdefault(pid,{}),club,name)
                st=stats(s);rr=role(b.get(s,"games","position"))
                if rr:v["roles"][rr]+=m
                audit["minute_convention_over_90"]+=m>90
                st["minutes"]=m
                if ledger is not None:
                    actual=ledger[0][tid,pid]
                    if st["goals"] is None:st["goals"]=actual;audit["goal_null_recovered"]+=1
                    elif st["goals"]!=actual:
                        audit["goal_conflicts"]+=1
                        st["goals"]=None
                    # An explicit named assister is positive evidence; absence is not zero.
                    assisted=ledger[1][tid,pid]
                    if assisted>0 and st["assists"] is None:st["assists"]=assisted;audit["assist_null_recovered"]+=1
                    elif assisted>0 and st["assists"]!=assisted:st["assists"]=None;audit["assist_conflicts"]+=1
                if fid in v["matches"]:raise ValueError("duplicate player-club-fixture")
                v["matches"][fid]={"stats":st,"role":rr,"date":b.get(expected,"fixture","date"),"starter":b.get(s,"games","substitute") is False}
    return players,club_games,audit,gaps
def feature_totals(st,m):
    if not m or m<=0:return {}
    out={}
    for k,v in st.items():
        if k!="minutes" and v is not None:out[k]=90*v/m
    out["duel_eff"]=ratio(st.get("duels_won"),st.get("duels"))
    out["shot_eff"]=ratio(st.get("shots_on_target"),st.get("shots"))
    out["dribble_eff"]=ratio(st.get("dribbles_success"),st.get("dribbles"))
    sv,co=st.get("saves"),st.get("conceded")
    out["save_eff"]=ratio(sv,sv+co if sv is not None and co is not None else None)
    return {k:v for k,v in out.items() if v is not None}
def stint(pid,club,v):
    s=v["season"] or {};ms=list(v["matches"].values());sm=count(b.get(s,"games","minutes"));games=count(b.get(s,"games","appearences"))
    observed=sum(x["stats"]["minutes"] for x in ms);m=sm if sm is not None and sm>0 else observed
    if not m and games: m=None
    totals=stats(s);provenance={}
    # Reuse the complete season endpoint first. Only substitute match totals
    # if appearances and minutes agree exactly; never scale partial totals up.
    complete=bool(games is not None and games==len(ms) and sm is not None and sm==observed)
    for k in totals:
        if totals[k] is not None:provenance[k]="season_endpoint"
        elif complete or not s:
            v2=sumknown(x["stats"].get(k) for x in ms)
            if v2 is not None:totals[k]=v2;provenance[k]="match_ledger" if complete else "observed_matches_only"
    rr=v["roles"].most_common(1)[0][0] if v["roles"] else None
    f=feature_totals(totals,m)
    # season pass accuracy has ambiguous unit; don't silently treat as percentage.
    f.pop("pass_eff",None)
    # Match-ledger fallback rates on their own exposure, not all-season minutes.
    if not s and observed: f=feature_totals(totals,observed)
    return {"id":pid,"club":club,"name":v["name"],"role":rr,"minutes":m,"appearances":games if games is not None else len(ms),"observed_minutes":observed,"observed_games":len(ms),"season_minutes":sm,"match_minute_agreement":complete,"metrics":totals,"features":f,"provenance":provenance,"conflicts":v["source_conflicts"],"last_match":max((x["date"] for x in ms if x["date"]),default=None),"role_minutes_evidence":dict(v["roles"])}
def combine(pid,stints):
    ms=[r["minutes"] for r in stints]
    mins=sumknown(ms);rr=C.Counter()
    for r in stints:
        if r["role"]:rr[r["role"]]+=r["minutes"] or 1
    pos=rr.most_common(1)[0][0] if rr else None
    totals={k:sumknown(r["metrics"].get(k) for r in stints) for k in PATHS if k!="pass_accuracy"}
    fs=feature_totals(totals,mins)
    # When the player changes tactical role, per-role evidence is retained
    # but the general ranking uses the dominant observed role.
    last=max(stints,key=lambda x:x["last_match"] or "")
    return {"id":pid,"name":last["name"],"role":pos,"minutes":mins,"appearances":sum(r["appearances"] for r in stints),"features":fs,"metrics":totals,"stints":stints,"last_observed_club":last["club"] if last["last_match"] else None}
def percentile(v,reference):
    if not reference:return None
    return 100*(sum(x<v for x in reference)+.5*sum(x==v for x in reference))/len(reference)
def references(rows):
    refs=C.defaultdict(list)
    for r in rows:
        if r["role"] not in FEATURES or (r["minutes"] or 0)<450:continue
        for k,v in r["features"].items():
            if k in FEATURES[r["role"]]:refs[r["role"],k].append(v)
    return refs
def rate(r,refs,k=180):
    weights=FEATURES.get(r["role"],{});parts={};available=0;weighted=0
    for key,w in weights.items():
        v=r["features"].get(key);ref=refs.get((r["role"],key),[])
        if v is None or len(ref)<10:continue
        score=percentile(v,ref)
        if w<0:score=100-score
        parts[key]=round(score,4);available+=abs(w);weighted+=abs(w)*score
    evidence=available/sum(map(abs,weights.values())) if weights else 0
    m=r["minutes"]
    perf=None
    if available and m is not None and m>0:
        raw=weighted/available
        # Both exposure and field availability shrink toward role midpoint.
        strength=m/(m+k)*evidence
        perf=50+strength*(raw-50)
    r.update(performance=round(perf,6) if perf is not None else None,impact_raw=perf*m if perf is not None else None,coverage=round(100*evidence,3),confidence=round(100*m/(m+k)*evidence,3) if m is not None and m>0 else 0,feature_percentiles=parts)
def rank_all(rows):
    refs=references(rows)
    for r in rows:rate(r,refs)
    for pos in FEATURES:
        group=[r for r in rows if r["role"]==pos and r["performance"] is not None]
        imp=[r["impact_raw"] for r in group]
        for r in group:
            r["impact"]=round(percentile(r["impact_raw"],imp),6)
            r["composite"]=round(.7*r["performance"]+.3*r["impact"],6)
        dist=[r["composite"] for r in group]
        for r in group:
            r["index"]=round(percentile(r["composite"],dist),3)
            r["position_rank"]=1+sum(x>r["composite"] for x in dist)
    for r in rows:
        r.setdefault("impact",None);r.setdefault("index",None);r.setdefault("position_rank",None)
        r["status"]="rated_provisional" if r["index"] is not None else "evidence_pending"
    assert len(rows)==len({r["id"] for r in rows})
    return refs
def compare(stints):
    rank=a.load(ROOT/"dados-br/ranking-desempenho.json");groups=C.defaultdict(list)
    for r in stints:groups[r["club"]].append(r)
    rows=[]
    for c in rank["ranking"]:
        q=groups[c["time"]];z=[r for r in q if r["performance"] is not None];den=sum(r["minutes"] for r in z)
        rows.append({"club":c["time"],"participants":len(q),"rated":len(z),"af_score":c["indice_final"],"mean_performance":round(S.mean(r["performance"] for r in z),5) if z else None,"minute_weighted":round(sum(r["performance"]*r["minutes"] for r in z)/den,5) if den else None})
    valid=[r for r in rows if r["mean_performance"] is not None]
    return {"clubs":rows,"pearson_mean":study.corr([r["mean_performance"] for r in valid],[r["af_score"] for r in valid]),"pearson_minutes":study.corr([r["minute_weighted"] for r in valid],[r["af_score"] for r in valid]),"n_clubs":len(valid),"as_of":rank["atualizado_em"]}
def hunter(state,gaps,roster):
    # Read-only bounded discovery from the established ESPN summary source.
    # Explicit starter or positive minutes only; roster membership alone is not participation.
    cmap=a.canonical_clubs(roster);pub=a.load(ROOT/"resultados.json")["resultados"]
    bypair={a.key_public(r):r for r in pub};out=[];audit=C.Counter()
    for fid in gaps[:20]:
        f=state["catalog"]["2026"][fid];g=bypair.get(a.key_provider(f))
        if not g:continue
        eid=str(g["event_id"])
        if not eid.isdecimal():continue
        url="https://site.api.espn.com/apis/site/v2/sports/soccer/bra.1/summary?"+urllib.parse.urlencode({"event":eid})
        audit["requests"]+=1
        try:
            req=urllib.request.Request(url,headers={"User-Agent":"FDG-Research/AFP-R4"})
            with urllib.request.build_opener(b.NoRedirect()).open(req,timeout=12) as res:
                raw=res.read(8_000_001)
                if len(raw)>8_000_000:raise ValueError("response size")
                d=json.loads(raw)
            h=d.get("header",{});comp=b.arr(h.get("competitions"))
            if str(h.get("id") or (comp[0].get("id") if comp else ""))!=eid:raise ValueError("event identity")
            sides={x.get("homeAway"):x for x in b.arr(comp[0].get("competitors"))}
            if len(sides)!=2 or not b.get(comp[0],"status","type","completed"):raise ValueError("not final")
            for side,k in (("home","mandante"),("away","visitante")):
                x=sides[side]
                if b.club(b.get(x,"team","displayName"))!=b.club(g[k]["nome"]) or count(x.get("score"))!=g["placar_"+k]:raise ValueError("fixture mismatch")
            rr=b.normalize_espn(d)
            seen=set();rows=[]
            for r in rr:
                if not (r["starter"] is True or (num(r["minutes"]) or 0)>0):continue
                club=cmap.get(r["team"]);pid=str(r["id"] or "")
                if not club or not pid or not r["name"] or (club,pid) in seen:continue
                seen.add((club,pid));rows.append({**r,"club":club})
            starters=C.Counter(r["club"] for r in rows if r["starter"] is True)
            if len(starters)!=2 or set(starters.values())!={11}:raise ValueError("incomplete starters")
            audit["validated_lineups"]+=1
            audit["positive_minutes"]+=sum((num(r["minutes"]) or 0)>0 for r in rows)
            out.append({"provider_fixture":fid,"event_id":eid,"source":url,"players":rows})
        except (ValueError,KeyError,TypeError,IndexError,OSError,urllib.error.URLError):audit["unresolved"]+=1
        time.sleep(.5)
    return out,dict(audit)
def hunter_compare(evidence,players):
    idx=C.defaultdict(set)
    for pid,clubs in players.items():
        for club,v in clubs.items():idx[club,b.norm(v["name"])].add(pid)
    unmatched=[];matched=0;ambiguous=0
    for g in evidence:
        for r in g["players"]:
            ids=idx[r["club"],b.norm(r["name"])]
            if len(ids)==1:matched+=1
            else:
                ambiguous+=len(ids)>1
                unmatched.append({"event_id":g["event_id"],**r,"candidate_count":len(ids)})
    return {"matched_name_club_candidates":matched,"unresolved_participation_rows":len(unmatched),"ambiguous_rows":ambiguous,"unique_unresolved_espn_ids":len({str(r["id"]) for r in unmatched})},unmatched
def selftest():
    assert num(None) is None and num(True) is None and count(1)==1 and count(1.5) is None
    assert percentile(5,[1,5,9])==50 and ratio(0,2)==0 and ratio(3,2) is None
    test=[{"id":str(i),"role":"F","minutes":900,"features":{"goals":i/10}} for i in range(12)]
    test+=[{"id":"one","role":"F","minutes":1,"features":{"goals":0}},{"id":"null","role":"F","minutes":1,"features":{}}]
    rank_all(test)
    assert len(test)==14 and test[-2]["index"] is not None and test[-1]["index"] is None
    assert abs(test[-2]["performance"]-50)<1 and sum(r["status"]=="evidence_pending" for r in test)==1
    assert sumknown([0,None]) is None
    print("R4 no-cut, missing-value, low-minutes, percentile and role tests PASS")
def run(w,mode):
    state,season,recovery=study.recovered(w)
    roster=a.load(ROOT/"dados-br/elencos.json")["elencos"]
    players,club_games,au,gaps=collect(state,season,roster)
    assert len(players)>=740 and len(club_games)==20
    stints=[stint(pid,c,v) for pid,clubs in players.items() for c,v in clubs.items()]
    grouped=C.defaultdict(list)
    for r in stints:grouped[r["id"]].append(r)
    rows=[combine(pid,v) for pid,v in grouped.items()]
    rank_all(rows)
    # Separate club-stint rating uses same model logic without double-counting people.
    refs=references(rows)
    for r in stints:rate(r,refs)
    evidence,ha=(hunter(state,gaps,roster) if mode=="hunter" else ([],{}))
    hc,unmatched=hunter_compare(evidence,players)
    bands=C.defaultdict(C.Counter)
    for r in rows:
        m=r["minutes"];band="unknown" if m is None else "1-179" if m<180 else "180-449" if m<450 else "450-899" if m<900 else "900-1799" if m<1800 else "1800+"
        bands[band]["all"]+=1;bands[band]["rated"]+=r["index"] is not None
    byclub=compare(stints)
    report={"version":"AFP-R4.0-shadow","mode":mode,"source_run":study.UPSTREAM,"as_of":recovery["snapshot"],"players":len(rows),"club_stints":len(stints),"clubs":len(club_games),"rated":sum(r["index"] is not None for r in rows),"pending":sum(r["index"] is None for r in rows),"below_450":sum(r["minutes"] is not None and r["minutes"]<450 for r in rows),"multi_club":sum(len(r["stints"])>1 for r in rows),"bands":dict(bands),"match_audit":dict(au),"finals":len(state["catalog"]["2026"]),"gaps":len(gaps),"role_counts":dict(C.Counter(r["role"] or "unknown" for r in rows)),"metric_availability":{k:sum(r["metrics"].get(k) is not None for r in rows) for k in PATHS},"median_confidence":round(S.median(r["confidence"] for r in rows),3),"comparison":byclub,"hunter":{**ha,**hc},"api_football_requests":0,"publication":"BLOCKED","semantic_certified":False,"identity_certified":False,"rights_certified":False,"notes":["Provisional same-season role percentiles, 70/30 composite, not temporal backtest","Season totals preferred; no cross-provider auto-merge; unmatched ESPN candidates remain private","Participation census includes all observed provider ids; not proof of exhaustive independent census","Missing metrics do not become zero; only complete score-reconciled event evidence recovers goal zeros","AF Forma, full historical backtest, CBF document recovery, advanced tactical roles and production publication remain gated"]}
    a.save(w/"report-r4.json",report);a.save(w/"ranking-r4-private.json",{"rows":rows,"hunter_evidence":evidence,"hunter_unresolved":unmatched,"gaps":gaps})
    print("AFP-R4 AGGREGATE "+json.dumps(report,ensure_ascii=False,sort_keys=True))
if __name__=="__main__":
    os.umask(0o077)
    if sys.argv[1]=="test":selftest()
    else:
        w=Path(sys.argv[2]).resolve();assert ROOT not in w.parents and w!=ROOT
        if sys.argv[1]=="download":study.download(w,"recovered")
        else:run(w,sys.argv[3])
