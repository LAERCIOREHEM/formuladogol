"""Private R6 bootstrap and incremental candidate. Nothing in this module publishes."""
import collections as C, datetime as dt, hashlib, json, os, sys, copy
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE.parent/"sl02-release"))
import afp_r5_export as r5
sys.path.insert(0,str(HERE.parent/"afp-r4-audit"))
import reconcile as recon
from quota import Budget,eligible,Deferred
from rejection_diagnostics import diagnose,selective_plan,exceptional_scope
from ledger import HF1_POINTER
from canonical_identity import canonicalize,fingerprint
u=r5.u;a=u.a;study=u.study;r3=a.r3;r2=a.r2
def encode(x):return (json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n").encode()
def save(p,x):p.write_bytes(encode(x))
def sha(x):return hashlib.sha256(encode(x)).hexdigest()
def setup(w):
    assert ROOT not in w.parents and ROOT!=w
    assert r5.derive(w)==r5.FILE.read_bytes(),"R5 exact squad reproduction failed"
    private=a.load(w/"private.json")
    prior=json.loads(r5.r4_payload())["seasons"]["2026"]["rows"]
    order=sorted(private["rows"],key=lambda r:(r["name"].casefold(),r["id"]))
    keys={str(r["id"]):p["key"] for r,p in zip(order,prior)}
    assert len(keys)==740 and len(set(keys.values()))==740
    state,season,rec=study.recovered(w)
    cat=state["catalog"]["2026"]
    finals=a.load(ROOT/"resultados.json")["resultados"]
    # Compare independently by club pair and score; never accept date-only matching.
    public={a.key_public(g):g for g in finals}
    assert len(public)==len(finals)
    mapped={}
    for fid,f in cat.items():
        pair=a.key_provider(f);g=public.get(pair)
        if g is None:continue
        if (a.b.get(f,"goals","home"),a.b.get(f,"goals","away"))!=(g["placar_mandante"],g["placar_visitante"]):continue
        mapped[fid]=str(g["event_id"])
    detail=sum(r3.assess(state["historical"].get(fid,{}),f)[1] for fid,f in cat.items())
    report={"r5_exact_reproduction":True,"baseline_players":len(keys),"catalogued":len(cat),"detailed":detail,"historical_gaps":len(cat)-detail,"current_official_finals":len(finals),"matched_official_finals":len(mapped),"official_unmatched":len(finals)-len(set(mapped.values())),"paid_calls":0,"publication":"BLOCKED","stage":"BASELINE_VERIFIED"}
    save(w/"baseline-report.json",report);save(w/"private-keys.json",keys)
    print("AFP-R6 BASELINE "+json.dumps(report,sort_keys=True))
    return state,season,private,keys
def stable_keys(rows,keys):
    out=dict(keys);n=max((int(k[1:]) for k in out.values()),default=0)
    for pid in sorted(str(r["id"]) for r in rows):
        if pid not in out:n+=1;out[pid]="p"+str(n)
    if len(set(out.values()))!=len(out):raise ValueError("key collision")
    return out
def project(rows,keys,asof,catalogued,detailed,identity):
    keys=stable_keys(rows,keys);strong=set(identity["crosswalk_corroborated"].values());weak=set(identity["crosswalk_candidates"].values())
    refs=u.references(rows);groups=C.defaultdict(list);out=[]
    for r in rows:
        clubs=sorted({s["club"] for s in r["stints"]});assert clubs
        for st in r["stints"]:
            u.rate(st,refs);groups[st["club"]].append(st)
        m=r["minutes"];band=max([v for v in (1,180,450,900,1350,1800) if m is not None and m>=v],default=None)
        out.append({"key":keys[str(r["id"])],"name":r["name"],"club":r["last_observed_club"] or clubs[0],"clubs":clubs,"position":r["role"] or "U","rating":r["performance"],"confidence":r["confidence"],"coverage":r["coverage"],"minute_band":band,"identity":"corroborated" if r["id"] in strong else "candidate" if r["id"] in weak else "provider_only"})
    for row in out:
        row["position_rank"]=None if row["rating"] is None else 1+sum(x["position"]==row["position"] and x["rating"] is not None and x["rating"]>row["rating"] for x in out)
    squad=[]
    for club,ss in sorted(groups.items()):
        known=[x for x in ss if type(x["minutes"]) in (float,int) and x["minutes"]>0]
        rated=[x for x in known if x["performance"] is not None]
        den=sum(x["minutes"] for x in rated);total=sum(x["minutes"] for x in known)
        assert den>0 and total>=den
        squad.append({"club":club,"rating":round(sum(x["performance"]*x["minutes"] for x in rated)/den,5),"participants":len(ss),"rated":len(rated),"known_minutes_coverage":round(100*den/total,4),"unknown_minutes_stints":len(ss)-len(known)})
    out.sort(key=lambda x:(x["name"].casefold(),x["key"]))
    assert len(out)==len({x["key"] for x in out}) and len(squad)==20 and 0<detailed<=catalogued<=380
    assert sum(x["participants"] for x in squad)==sum(len(x["clubs"]) for x in out)
    return {"schema":1,"version":"AFP-R6","publication":"EXPERIMENTAL_DERIVED","as_of":asof,"seasons":{"2026":{"as_of":asof,"coverage":{"catalogued":catalogued,"detailed":detailed},"rows":out}},"squad":{"schema":1,"as_of":asof,"rows":squad}},keys
def changes(old,new):
    def index(d):return {x["key"]:x for x in d["seasons"]["2026"]["rows"]}
    before=index(old);after=index(new);out=[]
    for k,r in after.items():
        p=before.get(k)
        # No fabricated delta for new/unrated identities or changed roles.
        d=None if not p or p["rating"] is None or r["rating"] is None else round(r["rating"]-p["rating"],6)
        rank=None if not p or p["position"]!=r["position"] or p["position_rank"] is None or r["position_rank"] is None else p["position_rank"]-r["position_rank"]
        out.append({"key":k,"delta":d,"position_delta":rank,"new":p is None})
    return sorted(out,key=lambda x:x["key"])
def fetch_pages(budget,params,max_pages,cached=None,on_page=None):
    season=[];seen=set();total=None
    if cached is None:cached={}
    for page in range(1,max_pages+1):
        key=str(page)
        if key not in cached:
            cached[key]=budget.call("players",{**params,"page":page})
            if on_page:on_page()
        d=cached[key]
        paging=d.get("paging",{});rows=a.b.arr(d.get("response"));n=paging.get("total")
        assert paging.get("current")==page and type(n) is int and 1<=n<=max_pages and (total is None or total==n) and rows
        total=n;pid=[str(a.b.get(x,"player","id") or "") for x in rows]
        assert "" not in pid and len(set(pid))==len(pid) and not seen.intersection(pid)
        seen.update(pid);season.extend(rows)
        if page==total:break
    assert page==total,"incomplete season aggregate"
    return season
def merge_team(old,fresh,tid):
    def belongs(s):return str(a.b.get(s,"team","id"))==tid and a.b.get(s,"league","id")==71 and a.b.get(s,"league","season")==2026
    index={str(a.b.get(x,"player","id")):copy.deepcopy(x) for x in old}
    old_ids={pid for pid,x in index.items() if any(belongs(s) and u.participation(s) for s in x["statistics"])}
    new_ids={str(a.b.get(x,"player","id")) for x in fresh if any(belongs(s) and u.participation(s) for s in x["statistics"])}
    assert old_ids<=new_ids,"team aggregate dropped previously observed player"
    for x in index.values():x["statistics"]=[s for s in x["statistics"] if not belongs(s)]
    for x in fresh:
        pid=str(a.b.get(x,"player","id"));matched=[s for s in x["statistics"] if belongs(s)]
        assert len(matched)<=1,"duplicate team season stint"
        if matched:
            y=index.setdefault(pid,{"player":x["player"],"statistics":[]});y["statistics"]+=matched
    return list(index.values())
def restore_complete_aggregate_cache(progress,baseline):
    """Recover full page sets without touching the provider or changing raw rows."""
    restored=0
    for tid,pages in sorted(progress.get("hf1_aggregate_pages",{}).items()):
        if not pages:continue
        total=pages.get("1",{}).get("paging",{}).get("total")
        if type(total) is not int or not 1<=total<=10:continue
        if set(pages)!={str(i) for i in range(1,total+1)}:continue
        # All keys are present: fetch_pages cannot use its network fallback.
        rows=fetch_pages(None,{},10,pages)
        merge_team(baseline,rows,tid)
        if tid in progress["teams"]:
            assert progress["teams"][tid]==rows,"complete aggregate cache conflict"
        else:
            progress["teams"][tid]=rows;restored+=1
    return restored
def reconcile_appearance_counts(state,season):
    """Derived-only reconciliation of a proven count-field inconsistency.

    Positive participation is deduplicated by real player, team and FINAL.
    An aggregate count below that ledger may be reconciled ONLY when its
    complete minute total exactly equals the sum of the validated observations.
    Preserve source count and full raw stint, and never add or scale metrics.
    Other contradictions remain fail-closed under the original validators.
    """
    observed=C.defaultdict(dict)
    for fid,expected in state["catalog"]["2026"].items():
        raw=state["historical"].get(fid,{})
        if not r3.assess(raw,expected)[0]:continue
        for g in a.b.arr(raw.get("players")):
            tid=str(a.b.get(g,"team","id"))
            for row in a.b.arr(g.get("players")):
                pid=str(a.b.get(row,"player","id") or "")
                ss=a.b.arr(row.get("statistics"))
                mins=u.count(a.b.get(ss[0],"games","minutes")) if ss else None
                if pid and mins and mins>0:
                    key=(pid,tid)
                    assert fid not in observed[key],"duplicate observed player-club-fixture"
                    observed[key][fid]=mins
    derived=copy.deepcopy(season);evidence=[]
    seen=set()
    for x in derived:
        pid=str(a.b.get(x,"player","id") or "")
        for s in a.b.arr(x.get("statistics")):
            if a.b.get(s,"league","id")!=71 or a.b.get(s,"league","season")!=2026:continue
            tid=str(a.b.get(s,"team","id"));key=(pid,tid)
            assert key not in seen,"duplicate aggregate player-club-season";seen.add(key)
            obs=observed.get(key,{})
            g=u.count(a.b.get(s,"games","appearences"));m=u.count(a.b.get(s,"games","minutes"))
            if g is None or g>=len(obs):continue
            if m is None or m<=0 or m!=sum(obs.values()):continue
            original=copy.deepcopy(s)
            s["games"]["appearences"]=len(obs)
            check=copy.deepcopy(s);check["games"]["appearences"]=original["games"]["appearences"]
            assert check==original
            evidence.append({"provider_player_id":pid,"provider_team_id":tid,"source_aggregate":original,"observed_positive_minutes_by_fixture":dict(sorted(obs.items())),"derived_appearances":len(obs),"reason":"exact_minutes_positive_match_ledger"})
    return derived,evidence
def ensure_current_aggregates(state,season):
    # Season totals must at least contain all observed detailed appearances and
    # minutes per player/team. Historical incomplete fixtures cannot be filled with zero.
    observed=C.defaultdict(lambda:[0,0]);aggregate={}
    for f in state["catalog"]["2026"].values():
        fid=r2.football_id(f);raw=state["historical"].get(fid,{})
        if not r3.assess(raw,f)[0]:continue
        for group in a.b.arr(raw.get("players")):
            tid=str(a.b.get(group,"team","id"))
            for x in a.b.arr(group.get("players")):
                pid=str(a.b.get(x,"player","id"));ss=a.b.arr(x.get("statistics"))
                mins=u.count(a.b.get(ss[0],"games","minutes")) if ss else None
                if mins and mins>0:
                    q=observed[pid,tid];q[0]+=1;q[1]+=mins
    for x in season:
        pid=str(a.b.get(x,"player","id"))
        for s in a.b.arr(x.get("statistics")):
            if a.b.get(s,"league","id")==71 and a.b.get(s,"league","season")==2026:
                aggregate[pid,str(a.b.get(s,"team","id"))]=(u.count(a.b.get(s,"games","appearences")),u.count(a.b.get(s,"games","minutes")))
    for k,(games,mins) in observed.items():
        if k not in aggregate:continue # retain observed-only identities per R5
        g,m=aggregate[k]
        assert g is None or g>=games,"season appearance aggregate pending"
        # Provider stoppage-time convention can differ; appearances remain authoritative.
        assert m is None or m>0,"season minutes not yet available"
def ensure_new_appearances(state,old,new,ids):
    def index(rows):
        out={}
        for x in rows:
            pid=str(a.b.get(x,"player","id"))
            for s in a.b.arr(x.get("statistics")):
                if a.b.get(s,"league","id")==71 and a.b.get(s,"league","season")==2026:
                    out[pid,str(a.b.get(s,"team","id"))]=u.count(a.b.get(s,"games","appearences"))
        return out
    before=index(old);after=index(new);inc=C.Counter()
    for fid in ids:
        raw=state["historical"][fid]
        for group in a.b.arr(raw.get("players")):
            tid=str(a.b.get(group,"team","id"))
            for x in a.b.arr(group.get("players")):
                pid=str(a.b.get(x,"player","id"));ss=a.b.arr(x.get("statistics"))
                if ss and (u.count(a.b.get(ss[0],"games","minutes")) or 0)>0:inc[pid,tid]+=1
    for key,n in inc.items():
        if before.get(key) is not None:
            assert after.get(key) is not None and after[key]>=before[key]+n,"new FINAL aggregate not yet updated"
        elif after.get(key) is not None:
            assert after[key]>=n,"new participant aggregate not yet updated"
def collect_candidate(w,state,private,keys,prior=None,baseline_season=None):
    budget=Budget(os.environ.get("API_FOOTBALL_KEY",""))
    initial=budget.status()
    if not eligible(initial):
        print("AFP-R6 COLLECTION DEFERRED: shared-account conservative gate; zero paid calls")
        return {"status":"DEFERRED","paid_calls":0}
    # Bind partial progress to the exact official result set AND the prior
    # certified revision. Never reuse team totals across a new FINAL.
    finals=a.load(ROOT/"resultados.json")["resultados"]
    target={str(g["event_id"]):[g["placar_mandante"],g["placar_visitante"]] for g in finals}
    base_digest=sha(prior["snapshot"]) if prior else "R5"
    progress_path=w/"progress.json"
    progress=a.load(progress_path) if progress_path.exists() else {}
    if progress.get("target")!=target or progress.get("base")!=base_digest:
        progress={"schema":1,"target":target,"base":base_digest,"fixtures":{},"teams":{}}
    assert progress["schema"]==1
    def persist():
        tmp=progress_path.with_suffix(".tmp");save(tmp,progress);os.replace(tmp,progress_path)
    def defer(reason):
        persist()
        return {"status":"DEFERRED","reason":reason,"paid_calls":budget.used,"publication":"BLOCKED"}
    bypair={a.key_public(g):g for g in finals}
    assert len(bypair)==len(finals)
    oldcat=state["catalog"]["2026"]
    canonical_views={};canonical_evidence={};canonical_report={}
    prior_canonical=state.get("canonical_identity")
    def apply_canonical():
        nonlocal canonical_views,canonical_evidence,canonical_report
        raw_state={**state,"historical":{fid:f for fid,f in state["historical"].items() if fid not in canonical_views}}
        if progress.get("hf1_private_evidence"):
            roster=a.load(ROOT/"dados-br/elencos.json")["elencos"]
            public,_=recon.public_details(raw_state)
            canonical_views,canonical_evidence,canonical_report=canonicalize(raw_state,progress,baseline_season if prior is None else prior["season"],public,roster,a.canonical_clubs(roster),private["hunter_evidence"])
        elif prior_canonical:
            # Reuse only the certified encrypted derived view for the same
            # official FINAL catalogue; never substitute a raw provider ID.
            assert target==prior["snapshot"]["official_finals"],"HF2 requires new reconciliation for a changed official target"
            canonical_views=prior_canonical["views"];canonical_evidence=prior_canonical["evidence"];canonical_report=prior_canonical["report"]
            assert len(canonical_views)==12 and set(canonical_views)==set(canonical_evidence)
            for fid,view in canonical_views.items():
                ev=canonical_evidence[fid];raw=ev["raw"]
                assert fingerprint(raw)==ev["source_sha256"] and not r2.validate_football(raw,cat[fid]) and r2.validate_football(view,cat[fid])
        if canonical_views:
            state["historical"]={**raw_state["historical"],**canonical_views}
            progress["hf2_report"]=canonical_report
            persist()
            print("AFP-R6 HF2 CANONICAL "+json.dumps(canonical_report,sort_keys=True))
    try:
        cat=progress.get("catalogue")
        # HF1 is bound to the exact audited progress. If unavailable, do not
        # bootstrap or make a replacement paid call while attempting HF1.
        hf1_pr=(os.environ.get("GITHUB_EVENT_NAME")=="pull_request" and os.environ.get("GITHUB_HEAD_REF")=="fdg2027/afp-r6-continuous")
        if hf1_pr and budget.ledger.progress()==HF1_POINTER and cat is None:
            return defer("HF1 pinned catalogue missing; no calls")
        if cat is None:
            raw=budget.call("fixtures",{"league":71,"season":2026})
            cat=r2.complete_catalog(raw,2026)
            ids={r2.football_id(f) for f in a.b.arr(raw.get("response")) if a.b.get(f,"league","id")==71 and a.b.get(f,"league","season")==2026}
            assert len(ids)==380 and "" not in ids
            if len(cat)!=len(finals) or not all(a.key_provider(f) in bypair for f in cat.values()):
                return defer("official and provider FINAL ledgers not aligned")
            if not all((a.b.get(f,"goals","home"),a.b.get(f,"goals","away"))==(bypair[a.key_provider(f)]["placar_mandante"],bypair[a.key_provider(f)]["placar_visitante"]) for f in cat.values()):
                return defer("FINAL score discrepancy")
            assert set(oldcat)<=set(cat),"provider catalogue regression"
            progress["catalogue"]=cat;persist()
        assert len(cat)==len(finals) and set(oldcat)<=set(cat)
        state["catalog"]["2026"]=cat
        same=lambda f:(a.key_provider(f),a.b.get(f,"goals","home"),a.b.get(f,"goals","away"))
        changed={fid for fid in cat if fid not in oldcat or same(cat[fid])!=same(oldcat[fid])}
        for fid,f in progress["fixtures"].items():
            if fid in cat:r3.store(state,f,cat[fid])
        restored=restore_complete_aggregate_cache(progress,prior["season"] if prior else baseline_season)
        if restored:
            persist()
            print("AFP-R6 HF3 CACHE "+json.dumps({"restored_complete_clubs":restored,"cached_clubs":len(progress["teams"]),"paid_calls":budget.used},sort_keys=True))
        # Canonical views are a separate, evidence-checked input; raw provider
        # rows remain rejected under R2 and are kept private and immutable.
        apply_canonical()
        # New FINALs first. Player-stat completeness is distinct from the
        # optional historical lineup/event coverage measured by R3.
        pending=sorted(fid for fid in changed if not r3.assess(state["historical"].get(fid,{}),cat[fid])[0])
        # Durable endpoint-specific cooldown: avoid replaying known incomplete
        # responses on every CI run. Never infer missing stats or publish a
        # new FINAL without the existing validated participant evidence.
        attempts=progress.setdefault("final_detail_attempts",{})
        diagnostics=progress.setdefault("final_detail_diagnostics",{})
        now=dt.datetime.now(dt.timezone.utc).timestamp()
        def due(fid,kind):
            return now-float(attempts.get(fid,{}).get(kind,0))>=86400
        def record(fid,kind,raw):
            attempts.setdefault(fid,{})[kind]=dt.datetime.now(dt.timezone.utc).timestamp()
            groups=a.b.arr(raw.get("players"))
            # The get helper's list indexing behavior is not assumed: compute
            # positive minutes explicitly using the same R2 predicate.
            counts=[sum(1 for x in a.b.arr(g.get("players")) if any((u.count(a.b.get(s,"games","minutes")) or 0)>0 for s in a.b.arr(x.get("statistics")))) for g in groups]
            evidence=diagnose(raw,cat[fid])
            assert evidence["valid"]==bool(r3.assess(raw,cat[fid])[0])
            diagnostics.setdefault(fid,{})[kind]={**evidence,"positive_minutes_counts":counts}
            if evidence["valid"]:
                r3.store(state,raw,cat[fid]);progress["fixtures"][fid]=state["historical"][fid]
            persist()
        normal,selective,blocked=selective_plan(pending,attempts,diagnostics,now)
        # Preserve the provider's necessary participant evidence in the existing
        # encrypted private progress only, never a public artifact or Git blob.
        # Reassess cached evidence on later code revisions before paying again.
        evidence_cache=progress.get("hf1_private_evidence",{})
        for fid,raw in evidence_cache.items():
            if fid in pending:
                evidence=diagnose(raw,cat[fid])
                diagnostics.setdefault(fid,{})["players"]={**evidence,"positive_minutes_counts":[g["strict_active"] for g in evidence["group_counts"]]}
                if evidence["valid"]:
                    r3.store(state,raw,cat[fid]);progress["fixtures"][fid]=state["historical"][fid]
        if evidence_cache:persist()
        pending=[fid for fid in pending if not r3.assess(state["historical"].get(fid,{}),cat[fid])[0]]
        normal,selective,blocked=selective_plan(pending,attempts,diagnostics,now)
        scope=exceptional_scope(pending,attempts,diagnostics)
        if hf1_pr and budget.ledger.progress()==HF1_POINTER:
            if not scope or not budget.ledger.claim_hf1():
                return defer("HF1 pinned scope or single-use claim unavailable; no diagnostic retry")
            progress["hf1_scope"]=scope;progress["hf1_private_evidence"]={};persist()
            print("AFP-R6 HF1 CLAIMED: exactly 12 dedicated calls maximum; no automatic retry")
            for fid in scope:
                d=budget.call("fixtures/players",{"fixture":fid})
                raw={**cat[fid],"players":a.b.arr(d.get("response"))}
                # Save before validation so a failed assertion does not lose the evidence.
                progress["hf1_private_evidence"][fid]=raw;persist()
                record(fid,"players",raw)
            normal=[];selective=[];blocked=[]
        elif progress.get("hf1_scope"):
            # The exceptional scope cannot be re-queried automatically.
            frozen=set(progress["hf1_scope"])
            normal=[fid for fid in normal if fid not in frozen]
            selective=[fid for fid in selective if fid not in frozen]
            blocked=sorted(set(blocked)| (set(pending)&frozen))
        print("AFP-R6 SELECTIVE PLAN "+json.dumps({"normal":len(normal),"dedicated_only":len(selective),"cooldown_blocked":len(blocked)},sort_keys=True))
        # Previous three-route rejections need only one dedicated refresh.
        # No provider IDs or raw player data in public logs.
        for fid in selective:
            d=budget.call("fixtures/players",{"fixture":fid})
            record(fid,"players",{**cat[fid],"players":a.b.arr(d.get("response"))})
        pending=normal
        # Existing new-fixture fallback remains intact for unattempted records.
        for fid in pending:
            if not due(fid,"single"):continue
            d=budget.call("fixtures",{"id":fid})
            rows=a.b.arr(d.get("response"))
            assert len(rows)<=1 and all(r2.football_id(f)==fid for f in rows)
            record(fid,"single",rows[0] if rows else {})
        pending=[fid for fid in pending if not r3.assess(state["historical"].get(fid,{}),cat[fid])[0]]
        wanted=[fid for fid in pending if due(fid,"grouped")]
        for i in range(0,len(wanted),20):
            batch=wanted[i:i+20]
            d=budget.call("fixtures",{"ids":"-".join(batch)})
            rows=a.b.arr(d.get("response"));returned=[r2.football_id(f) for f in rows]
            assert len(returned)==len(set(returned)) and set(returned)<=set(batch)
            found=dict(zip(returned,rows))
            for fid in batch:record(fid,"grouped",found.get(fid,{}))
        for fid in pending:
            if r3.assess(state["historical"].get(fid,{}),cat[fid])[0] or not due(fid,"players"):continue
            d=budget.call("fixtures/players",{"fixture":fid})
            f={**cat[fid],"players":a.b.arr(d.get("response"))}
            record(fid,"players",f)
        unresolved=[fid for fid in changed if not r3.assess(state["historical"].get(fid,{}),cat[fid])[0]]
        if unresolved:
            summary=C.Counter()
            for fid in unresolved:
                for kind,row in diagnostics.get(fid,{}).items():
                    for reason in row.get("reason_codes") or ["legacy_reason_not_retained"]:
                        summary[kind+":"+reason]+=1
            print("AFP-R6 FINAL DETAIL DIAGNOSTIC "+json.dumps({"new_finals":len(changed),"valid":len(changed)-len(unresolved),"unresolved":len(unresolved),"endpoint_failures":dict(summary),"paid_calls":budget.used},sort_keys=True))
            return defer("new FINAL player statistics pending; bounded endpoint diagnostics saved; no season pagination attempted")
        teams={str(a.b.get(cat[fid],"teams",side,"id")) for fid in changed for side in ("home","away")}
        # The exact R3 season source was already used by R4/R5. Reuse it
        # instead of spending ~45 calls on a full league bootstrap.
        season=copy.deepcopy(prior["season"] if prior else baseline_season)
        assert season,"missing exact R5 season aggregate baseline"
        # Cache each completed, validated team response for this FINAL set.
        for tid in sorted(teams):
            if tid not in progress["teams"]:
                pages=progress.setdefault("hf1_aggregate_pages",{}).setdefault(tid,{})
                fresh=fetch_pages(budget,{"league":71,"season":2026,"team":tid},10,pages,persist)
                merge_team(season,fresh,tid) # validate before saving
                progress["teams"][tid]=fresh;persist()
            season=merge_team(season,progress["teams"][tid],tid)
        # Recheck canonical aliases against all newly refreshed aggregates before
        # scoring. No earlier proof can authorize a conflicting new identity.
        if canonical_views and progress.get("hf1_private_evidence"):
            apply_canonical()
        # Final recovery: cover every unresolved detail in bounded groups, once
        # per target revision. Persist attempted IDs across deferred runs.
        # Never replace an already valid player record with a lesser response.
        attempted=set(progress.get("gap_batch_ids",[]))
        gaps=[fid for fid in sorted(cat) if fid not in attempted and fid not in (set(progress.get("hf1_scope",[]))|set(canonical_views)) and not r3.assess(state["historical"].get(fid,{}),cat[fid])[1]]
        for i in range(0,len(gaps),20):
            if budget.ledger.available()<=10:break
            wanted=gaps[i:i+20]
            d=budget.call("fixtures",{"ids":"-".join(wanted)})
            rows=a.b.arr(d.get("response"));returned=[r2.football_id(f) for f in rows]
            assert len(returned)==len(set(returned)) and set(returned)<=set(wanted)
            for f in rows:
                fid=r2.football_id(f)
                valid,detail=r3.assess(f,cat[fid])
                old_valid,_=r3.assess(state["historical"].get(fid,{}),cat[fid])
                if detail or (valid and not old_valid):
                    r3.store(state,f,cat[fid]);progress["fixtures"][fid]=state["historical"][fid]
            attempted.update(wanted)
            progress["gap_batch_ids"]=sorted(attempted);persist()
    except Deferred as exc:
        return defer(str(exc))
    # HF3: use a derived copy of count fields, backed by exact minute
    # conservation and unique positive appearances. Original R2 and both
    # aggregate validators remain unchanged.
    raw_season=season
    season,aggregate_evidence=reconcile_appearance_counts(state,raw_season)
    if aggregate_evidence:
        print("AFP-R6 HF3 AGGREGATE RECONCILIATION "+json.dumps({"reconciled_stints":len(aggregate_evidence),"affected_clubs":len({x["provider_team_id"] for x in aggregate_evidence}),"exact_minutes":True},sort_keys=True))
    try:
        ensure_new_appearances(state,prior["season"] if prior else baseline_season,season,set(cat)-set(oldcat))
        ensure_current_aggregates(state,season)
    except AssertionError as exc:
        # Keep validated pages and complete team cache. Unknown conflicts
        # require targeted diagnostics rather than a full-provider replay.
        return defer("unresolved season aggregate consistency: "+str(exc))
    if not aggregate_evidence and prior and prior["snapshot"].get("official_finals")==target:
        aggregate_evidence=prior.get("aggregate_reconciliation",[])
    
    roster=a.load(ROOT/"dados-br/elencos.json")["elencos"]
    players,clubs,audit,gaps=u.collect(state,season,roster)
    stints=[u.stint(pid,c,v) for pid,cs in players.items() for c,v in cs.items()]
    groups=C.defaultdict(list)
    for st in stints:groups[st["id"]].append(st)
    rows=[u.combine(pid,ss) for pid,ss in groups.items()];u.rank_all(rows)
    evidence,_=recon.public_details(state)
    rows,_,identity=recon.crosswalk(state,season,rows,evidence,private["hunter_evidence"])
    if canonical_views:
        ids={r["canonical_id"] for e in canonical_evidence.values() for r in e["records"] if r["kind"]=="espn_observed_identity"}
        assert len(ids)==canonical_report["espn_unique_active_athletes"]==1
        assert ids<={str(r["id"]) for r in rows}
        for cid in ids:
            sid=cid.removeprefix("espn:")
            assert identity["crosswalk_corroborated"].get(sid)==cid,"canonical identity lost independent two-fixture corroboration"
            assert not any(str(a.b.get(x,"player","id"))==cid for x in season),"ESPN identity in provider aggregates"
    assert set(keys)<=set(str(x["id"]) for x in rows),"participant regression"
    asof=dt.datetime.now(dt.timezone.utc).isoformat()
    candidate,keys=project(rows,keys,asof,len(cat),len(cat)-len(gaps),identity)
    old=prior["snapshot"] if prior else json.loads(r5.project(r5.r4_payload(),json.loads(r5.FILE.read_text())))
    delta=changes(old,candidate)
    candidate["official_finals"]={str(g["event_id"]):[g["placar_mandante"],g["placar_visitante"]] for g in finals}
    candidate["identity_unresolved"]=len(identity["crosswalk_unresolved"])
    candidate["changes"]=delta
    if aggregate_evidence:
        candidate["aggregate_reconciliation"]={"reconciled_stints":len(aggregate_evidence),"affected_clubs":len({x["provider_team_id"] for x in aggregate_evidence}),"method":"exact_minutes_positive_match_ledger"}
    checkpoint_state=state
    if canonical_views:
        candidate["identity_reconciliation"]={"canonical_fixtures":len(canonical_views),"quarantined_records":canonical_report["inactive_quarantined"],"unique_name_candidates":canonical_report["inactive_unique_candidates"],"espn_observed_athletes":canonical_report["espn_unique_active_athletes"],"espn_observed_appearances":canonical_report["espn_active_reconciled"]}
        # Preserve private IDs/observations in the checkpoint only. Public keys
        # remain opaque pN values, and the observed-only identity is disclosed.
        for row in candidate["seasons"]["2026"]["rows"]:
            if row["key"] in {keys[cid] for cid in ids}:row["identity"]="espn_observed"
        checkpoint_state={**state,"historical":{fid:f for fid,f in state["historical"].items() if fid not in canonical_views},"canonical_identity":{"views":canonical_views,"evidence":canonical_evidence,"report":canonical_report}}
    save(w/"candidate-private.json",{"snapshot":candidate,"keys":keys,"changes":delta,"state":checkpoint_state,"season":season,"aggregate_reconciliation":aggregate_evidence,"identity":identity,"history":(prior.get("history",[]) if prior else [])+[{"as_of":asof,"coverage":candidate["seasons"]["2026"]["coverage"],"changes":delta,"squad":candidate["squad"]["rows"]}]})
    return {"status":"CANDIDATE_PRIVATE","paid_calls":budget.used,"players":len(rows),"detailed":len(cat)-len(gaps),"catalogued":len(cat),"candidate_sha256":sha(candidate),"publication":"BLOCKED"}
def selftest():
    keys={"1":"p1","2":"p2"}
    assert stable_keys([{"id":"2"},{"id":"1"},{"id":"3"}],keys)=={"1":"p1","2":"p2","3":"p3"}
    def snap(r):return {"seasons":{"2026":{"rows":r}}}
    old=snap([{"key":"p1","rating":60,"position":"F","position_rank":3}])
    new=snap([{"key":"p1","rating":62,"position":"F","position_rank":1},{"key":"p2","rating":70,"position":"M","position_rank":2}])
    assert changes(old,new)==[{"key":"p1","delta":2,"position_delta":2,"new":False},{"key":"p2","delta":None,"position_delta":None,"new":True}]
    u.selftest();print("R6 stable identity and history delta tests PASS")
if __name__=="__main__":
    os.umask(0o077)
    mode=sys.argv[1]
    if mode=="test":selftest()
    else:
        w=Path(sys.argv[2]).resolve();assert ROOT not in w.parents and ROOT!=w
        if mode=="download":r5.prior.download(w);study.download(w,"recovered")
        elif mode=="baseline":setup(w)
        elif mode=="candidate":
            state,season,private,keys=setup(w)
            prior=a.load(w/"checkpoint.json") if (w/"checkpoint.json").exists() else None
            if prior:state,keys=prior["state"],prior["keys"]
            report=collect_candidate(w,state,private,keys,prior,season)
            save(w/"candidate-report.json",report);print("AFP-R6 CANDIDATE "+json.dumps(report,sort_keys=True))
        else:raise ValueError("mode")
