"""R4 independent roster/fixture crosswalk, historical form and coverage audit."""
import collections as C, json, math, os, sys, statistics as S
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE.parent/"afp-r4"))
import universal as u
a=u.a;b=u.b;study=u.study;e=study.e
def download(w):
    study.download(w,"recovered")
    r=json.loads(a.gh("repos/"+a.LOCK["repo"]+"/actions/runs/46185075442"))
    assert r["head_branch"]=="main" and r["head_sha"]=="75e27cc1574222669af3fba969438105f9df99c7" and r["conclusion"]=="success"
    m=json.loads(a.gh("repos/"+a.LOCK["repo"]+"/actions/artifacts/15278738101"))
    assert m["workflow_run"]["id"]==46185075442 and m["name"]=="afp-r4-hunter-encrypted" and m["digest"]=="sha256:1a5b29a4f863494341ab596fd594da9633eb225ebebbaa0612583cd086921862"
    study.fetch_zip(m,"ranking-r4-private.json.gpg",w/"r4.json.gpg")
def public_details(state):
    cmap=a.canonical_clubs(a.load(ROOT/"dados-br/elencos.json")["elencos"])
    pub=a.load(ROOT/"resultados.json")["resultados"]
    details=a.load(ROOT/"dados-br/jogos-detalhes.json")["jogos"]
    provider={a.key_provider(g):(fid,g) for fid,g in state["catalog"]["2026"].items()}
    evidence=[];valid=0;withplayers=0
    for g in pub:
        eid=str(g["event_id"]);d=details.get(eid)
        x=provider.get(a.key_public(g))
        if not isinstance(d,dict) or x is None:continue
        fid,f=x
        if str(d.get("event_id"))!=eid or b.club(d.get("mandante"))!=b.club(g["mandante"]["nome"]) or b.club(d.get("visitante"))!=b.club(g["visitante"]["nome"]):continue
        if (d.get("placar_mandante"),d.get("placar_visitante"))!=(g["placar_mandante"],g["placar_visitante"]):continue
        if (b.get(f,"goals","home"),b.get(f,"goals","away"))!=(g["placar_mandante"],g["placar_visitante"]):continue
        valid+=1;seen=set();rows=[]
        for r in b.arr(d.get("jogadores")):
            pid=str(r.get("athlete_id") or "");club=cmap.get(b.club(r.get("time")));m=u.count(r.get("minutos"))
            if not pid or not club or not r.get("nome") or not (r.get("titular") is True or r.get("entrou") is True or (m or 0)>0):continue
            if (club,pid) in seen:continue
            seen.add((club,pid));rows.append({"id":pid,"club":club,"name":r["nome"],"minutes":m,"starter":r.get("titular") is True})
        if rows:
            withplayers+=1;evidence.append({"provider_fixture":fid,"event_id":eid,"players":rows,"source":"existing ESPN match archive"})
    return evidence,{"score_identity_valid":valid,"fixtures_with_players":withplayers}
def crosswalk(state,season,rows,evidence,hunter):
    roster=a.load(ROOT/"dados-br/elencos.json")["elencos"]
    cmap=a.canonical_clubs(roster)
    names=C.defaultdict(set);occ=C.defaultdict(set);clubids=C.defaultdict(set)
    for r in rows:
        pid=r["id"]
        for st in r["stints"]:
            club=st["club"];clubids[club].add(pid)
            for n in (r["name"],st["name"]):
                if b.norm(n):names[club,b.norm(n)].add(pid)
    for q in season:
        pid=str(b.get(q,"player","id") or "")
        full=" ".join(str(b.get(q,"player",k) or "") for k in ("firstname","lastname")).strip()
        for s in b.arr(q.get("statistics")):
            club=cmap.get(b.club(b.get(s,"team","name")))
            if club and pid in clubids[club]:
                for n in (full,b.get(q,"player","name")):
                    if b.norm(n):names[club,b.norm(n)].add(pid)
    for fid,f in state["catalog"]["2026"].items():
        raw=state["historical"].get(fid,{})
        if not a.r2.validate_football(raw,f):continue
        for g in b.arr(raw.get("players")):
            club=cmap.get(b.club(b.get(g,"team","name")))
            if not club:continue
            for r in b.arr(g.get("players")):
                pid=str(b.get(r,"player","id") or "")
                if any((u.num(b.get(s,"games","minutes")) or 0)>0 for s in b.arr(r.get("statistics"))):
                    occ[fid,club].add(pid)
                    if b.norm(b.get(r,"player","name")):names[club,b.norm(b.get(r,"player","name"))].add(pid)
    # Deduplicate repeated local and Hunter appearances without adding minutes twice.
    obs=C.defaultdict(dict)
    for g in evidence+hunter:
        fid=g["provider_fixture"]
        for r in g["players"]:
            sid=str(r["id"]);club=r["club"];key=(fid,club)
            old=obs[sid].get(key)
            if old is None or (u.num(old.get("minutes")) is None and u.num(r.get("minutes")) is not None):obs[sid][key]=r
    matches={};candidates={};unresolved={};support={}
    for sid,rr in obs.items():
        votes=C.Counter();shared=C.Counter();union=set()
        for (fid,club),r in rr.items():
            n=b.norm(r["name"]);ids=names[club,n];union.update(ids)
            common=ids & occ[fid,club]
            if len(common)==1:shared[next(iter(common))]+=1
            if len(ids)==1:votes[next(iter(ids))]+=1
        # No fuzzy name merge. Two exact same-fixture matches plus unique
        # one-to-one mapping constitute corroborated candidate, not identity certification.
        if len(shared)==1:
            pid,n=shared.most_common(1)[0]
            if n>=2 and set(votes).issubset({pid}):matches[sid]=pid;support[sid]=n;continue
        if len(union)==1:candidates[sid]=next(iter(union))
        else:unresolved[sid]=sorted(union)
    inv=C.Counter(matches.values())
    for sid,pid in list(matches.items()):
        if inv[pid]>1:candidates[sid]=pid;del matches[sid]
    rmap={str(r.get("id")):r for rs in roster.values() for r in rs if r.get("id")}
    bypid={r["id"]:r for r in rows};improved=0;pending_before=sum(r["index"] is None for r in rows)
    recovered_minutes=0;recovered_role=0
    # Only independent minute records for *all* documented appearances of a
    # missing-minute stint may fill its denominator. No invented minute value.
    for sid,pid in matches.items():
        r=bypid[pid];before=r["index"]
        for st in r["stints"]:
            q=[v for (fid,club),v in obs[sid].items() if club==st["club"]]
            if st["minutes"] is None and st["appearances"]>0 and len(q)==st["appearances"] and all((u.count(x.get("minutes")) or 0)>0 for x in q):
                st["minutes"]=sum(u.count(x["minutes"]) for x in q);st["features"]=u.feature_totals(st["metrics"],st["minutes"]);st["minutes_source"]="ESPN corroborated complete appearances";recovered_minutes+=1
            if st["role"] is None and sid in rmap:
                rr=a.ROLES.get(b.norm(rmap[sid].get("posicao")))
                if rr:st["role"]=rr;st["role_source"]="ESPN roster corroborated same fixtures";recovered_role+=1
    new=[u.combine(r["id"],r["stints"]) for r in rows];u.rank_all(new)
    # Keep unmatched participant records in a separate evidence register;
    # neither discard them nor count them as additional distinct players.
    private={"crosswalk_corroborated":matches,"crosswalk_candidates":candidates,"crosswalk_unresolved":unresolved,"support":support,"unresolved_participation_register":{sid:[{"fixture":fid,"club":club,**r} for (fid,club),r in obs[sid].items()] for sid in unresolved}}
    report={"espn_unique_participant_ids":len(obs),"corroborated_one_to_one":len(matches),"unique_name_only_candidates":len(candidates),"unresolved_or_ambiguous":len(unresolved),"unresolved_no_exact_alias":sum(not v for v in unresolved.values()),"recovered_minute_stints":recovered_minutes,"recovered_role_stints":recovered_role,"pending_before":pending_before,"pending_after":sum(r["index"] is None for r in new)}
    return new,report,private
def form(state,rows,model,observed):
    fixtures,raw,clubs,den,fields=study.raw_model_rows(state,observed)
    pre=e.prepare(fixtures,raw);by=C.defaultdict(list)
    for r in pre:
        # Descriptive form: actual known historical observations; do not call this a pregame prediction.
        by[r["player_id"]].append(dict(r,available=r["t"]))
    counts=C.Counter();models=model["folds"]["2026"]["models"]
    for r in rows:
        pid=study.c.f.identity("player",study.c.P,r["id"])
        if r["role"] in models:
            v=e.profile(by.get(pid,[]),r["role"],observed,models)
        else:v={"rating":None,"confidence":0}
        r["form"]={"rating":v["rating"],"confidence":v["confidence"],"method":"E04 frozen 2026 calibration, 180-day decay, descriptive only"}
        counts["rated"]+=v["rating"] is not None
    return {"rated":counts["rated"],"total":len(rows),"history_years":list(e.YEARS),"method":"E04 legacy limited feature form; not R4 feature backtest"}
def main(w):
    state,season,rec=study.recovered(w);d=a.load(w/"r4.json");model=a.load(w/"e04.json")
    evidence,local=public_details(state)
    rows,ids,private=crosswalk(state,season,d["rows"],evidence,d["hunter_evidence"])
    assert len(rows)==740 and len({r["id"] for r in rows})==740
    frm=form(state,rows,model,e.stamp(rec["snapshot"]))
    # Public match identifiers / scores are from already public repo, no raw data in logs.
    bypair={a.key_public(g):g for g in a.load(ROOT/"resultados.json")["resultados"]}
    gaps=[]
    for fid in d["gaps"]:
        f=state["catalog"]["2026"][fid];g=bypair.get(a.key_provider(f))
        if g:gaps.append({"event_id":str(g["event_id"]),"date":g["data_iso"][:10],"home":g["mandante"]["nome"],"away":g["visitante"]["nome"],"score":[g["placar_mandante"],g["placar_visitante"]]})
    report={"version":"AFP-R4.1-shadow","players":len(rows),"rated":sum(r["index"] is not None for r in rows),"identity_audit":ids,"local_archive":local,"af_form":frm,"public_fixture_document_queue":gaps,"publication":"BLOCKED","rights_certified":False,"identity_certified":False,"semantic_certified":False,"api_requests":0,"notes":["No new distinct identities claimed from unresolved ESPN records","No substitution/minute estimates without exact evidence","AF Forma is legacy frozen-model descriptive rating, not R4 out-of-sample certification"]}
    a.save(w/"report-r4.1.json",report);a.save(w/"private-r4.1.json",{"rows":rows,"identity_evidence":private,"hunter_evidence":d["hunter_evidence"]})
    print("AFP-R4.1 AGGREGATE "+json.dumps(report,ensure_ascii=False,sort_keys=True))
if __name__=="__main__":
    os.umask(0o077)
    if sys.argv[1]=="test":
        assert u.count(None) is None and u.count(90)==90
        assert b.club("RB Bragantino")==b.club("Bragantino")
        print("R4.1 source alias and missing minute checks PASS")
    else:
        w=Path(sys.argv[2]).resolve();assert ROOT not in w.parents and w!=ROOT
        (download if sys.argv[1]=="download" else main)(w)
