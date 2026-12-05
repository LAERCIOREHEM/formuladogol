"""HF2 canonical research projection. Never modifies or certifies raw provider rows."""
import collections as C,copy,hashlib,json,datetime as dt
from decimal import Decimal,InvalidOperation
from rejection_diagnostics import diagnose,r2
b=r2.base
META={"position","number","captain","substitute"}
def zero(v):
    if v is None or v is False:return True
    if v is True:return False
    try:return Decimal(str(v)).is_finite() and Decimal(str(v))==0
    except (InvalidOperation,ValueError):return False
def inactive(row):
    ss=b.arr(row.get("statistics"))
    if not ss:return False
    for s in ss:
        if not isinstance(s,dict) or not isinstance(s.get("games"),dict):return False
        # A starter flag is metadata, not positive minutes or a scoring metric.
        # Preserve any contradiction in the private quarantine register.
        for key,block in s.items():
            if isinstance(block,dict):
                if any(not zero(v) for k,v in block.items() if not (key=="games" and k in META)):return False
            elif not zero(block):return False
    return True
def positive(row):
    ss=b.arr(row.get("statistics"))
    if not ss:return False
    v=b.get(ss[0],"games","minutes")
    return type(v) in (int,float) and v>0
def fingerprint(raw):
    return hashlib.sha256(json.dumps(raw,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def canonicalize(state,progress,season,public,roster,cmap,hunter=()):
    """Return separate derived fixtures and private evidence, fail closed on collision."""
    raw_cache=progress["hf1_private_evidence"];catalogue=progress["catalogue"]
    assert len(raw_cache)==12 and set(raw_cache)==set(progress["hf1_scope"])
    historical=dict(state["historical"]);historical.update(progress["fixtures"]);historical.update(raw_cache)
    aliases=C.defaultdict(lambda:C.defaultdict(set))
    byclub=C.defaultdict(lambda:C.defaultdict(set))
    global_ids=set();births=C.defaultdict(set);provider_ages=C.defaultdict(set);appearances=C.defaultdict(list)
    def add(tid,pid,name,source):
        n=b.norm(name)
        if not tid or not pid or not n:return
        pid=str(pid);tid=str(tid)
        assert pid.isdigit(),"unexpected raw provider namespace"
        global_ids.add(pid);aliases[n][pid].add(source);byclub[(tid,n)][pid].add(source)
    def index_season(rows,source):
        for row in rows:
            pid=b.get(row,"player","id")
            if pid:
                dob=b.get(row,"player","birth","date");age=b.get(row,"player","age")
                if isinstance(dob,str):
                    try:births[str(pid)].add(dt.date.fromisoformat(dob))
                    except ValueError:pass
                if type(age) is int:provider_ages[str(pid)].add(age)
            full=" ".join(str(b.get(row,"player",k) or "") for k in ("firstname","lastname")).strip()
            for s in b.arr(row.get("statistics")):
                if b.get(s,"league","id")!=71 or b.get(s,"league","season")!=2026:continue
                for name in (b.get(row,"player","name"),full):
                    add(b.get(s,"team","id"),pid,name,source)
    index_season(season,"prior_season")
    for rows in progress["teams"].values():index_season(rows,"fresh_complete")
    for pages in progress.get("hf1_aggregate_pages",{}).values():
        for p in pages.values():index_season(b.arr(p.get("response")),"fresh_page")
    for f in historical.values():
        for group in b.arr(f.get("players")):
            for row in b.arr(group.get("players")):
                add(b.get(group,"team","id"),b.get(row,"player","id"),b.get(row,"player","name"),"fixture")
                if b.get(row,"player","id") and positive(row):
                    appearances[str(b.get(row,"player","id"))].append((str(b.get(group,"team","id")),b.get(f,"fixture","date"),b.get(f,"fixture","venue","city")))
    # Public archive and roster must agree on a real ESPN athlete identifier.
    roster_by_club=C.defaultdict(list);espn_aliases=C.defaultdict(set);espn_ages=C.defaultdict(set)
    for club_name,rows in roster.items():
        club=cmap.get(b.club(club_name))
        for row in rows:
            sid=str(row.get("id") or "");name=b.norm(row.get("nome"))
            if club and sid.isdigit() and name:
                roster_by_club[club].append((sid,name,row.get("numero")));espn_aliases[sid].add(name)
                try:age=int(row.get("idade"))
                except (TypeError,ValueError):age=None
                if age is not None and 14<=age<=70:espn_ages[sid].add(age)
    observations=C.defaultdict(dict);public_by_fixture={}
    for source in list(public)+list(hunter):
        fid=str(source["provider_fixture"])
        if source in public:public_by_fixture[fid]=source
        for row in source["players"]:
            sid=str(row["id"]);name=b.norm(row["name"])
            if sid.isdigit() and name:
                espn_aliases[sid].add(name)
                observations[sid][(fid,row["club"])]=row
    # Any same-fixture independent identity link to an existing API player is
    # a collision candidate, even if not sufficiently repeated for a merge.
    linked=C.defaultdict(set);link_support=C.defaultdict(set);provider_clubs=C.defaultdict(set)
    for (tid,n),ids in byclub.items():
        for pid in ids:provider_clubs[pid].add(tid)
    for sid,obs in observations.items():
        for (fid,club),row in obs.items():
            for group in b.arr(historical.get(fid,{}).get("players")):
                if cmap.get(b.club(b.get(group,"team","name")))!=club:continue
                for p in b.arr(group.get("players")):
                    pid=b.get(p,"player","id")
                    if pid and b.norm(b.get(p,"player","name"))==b.norm(row["name"]):
                        linked[sid].add(str(pid));link_support[(sid,str(pid))].add(fid)
    report=C.Counter();views={};evidence={};seen_espn={};seen_appearances=set()
    for fid,raw in sorted(raw_cache.items()):
        assert fid in catalogue
        expected=catalogue[fid]
        initial=diagnose(raw,expected)
        assert not initial["valid"] and set(initial["reason_codes"])<={"missing_player_id","duplicate_player_id"}
        before=fingerprint(raw);view=copy.deepcopy(raw);register=[]
        for group,derived in zip(raw["players"],view["players"]):
            tid=str(b.get(group,"team","id"));club=cmap.get(b.club(b.get(group,"team","name")))
            assert club
            rows=group["players"];existing={str(b.get(r,"player","id")) for r in rows if b.get(r,"player","id")}
            assert len(existing)==sum(bool(b.get(r,"player","id")) for r in rows),"nonempty duplicate provider ID"
            kept=[]
            for row in rows:
                pid=b.get(row,"player","id")
                if pid:kept.append(copy.deepcopy(row));continue
                name=b.norm(b.get(row,"player","name"));assert name
                candidates=byclub.get((tid,name),{})
                if inactive(row):
                    # Inactive rows have no scoring exposure or nonzero metrics.
                    # Unique name matches are recorded as candidates, not certified IDs.
                    candidate=next(iter(candidates)) if len(candidates)==1 and not (set(candidates)&existing) else None
                    starter_conflict=any(b.get(s,"games","substitute") is False for s in b.arr(row.get("statistics")))
                    entry={"kind":"inactive_quarantine","source_row":copy.deepcopy(row),"club":club,"team_id":tid,"candidate_provider_id":candidate,"candidate_sources":sorted(candidates.get(candidate,set())) if candidate else [],"starter_flag_conflict":starter_conflict,"participation":"unverified_no_positive_scoring_evidence"}
                    if starter_conflict:report["inactive_starter_flag_conflicts"]+=1
                    register.append(entry);report["inactive_quarantined"]+=1
                    if candidate:report["inactive_unique_candidates"]+=1
                    continue
                if not positive(row):
                    fields=[]
                    for ss in b.arr(row.get("statistics")):
                        for k,block in ss.items():
                            if isinstance(block,dict):
                                fields.extend(k+"."+kk for kk,v in block.items() if not (k=="games" and kk in META) and not zero(v))
                            elif not zero(block):fields.append(k)
                    raise AssertionError("unidentified nonzero scoring evidence fields: "+str(sorted(set(fields))))
                assert tid in progress["teams"],"active club aggregate incomplete"
                match=public_by_fixture.get(fid)
                assert match,"missing independent same-fixture evidence"
                sidset={str(q["id"]) for q in match["players"] if q["club"]==club and b.norm(q["name"])==name}
                roster_matches={(sid,n,num) for sid,n,num in roster_by_club[club] if n==name}
                assert len(sidset)==1 and {sid for sid,_,_ in roster_matches}==sidset,"ESPN same match/roster mismatch"
                sid=next(iter(sidset));assert sid.isdigit()
                # A player may have positive minutes in several fixtures. Only
                # duplicate athlete-fixture observations are invalid.
                assert (fid,sid) not in seen_appearances,"duplicate canonical athlete-fixture"
                assert sid not in seen_espn or seen_espn[sid]==(club,name),"canonical identity changed across exceptional appearances"
                assert not linked[sid],"existing cross-provider identity candidate"
                # A global short-name homonym is not proof of identity. Resolve
                # every competing provider candidate with independently corroborated
                # different ESPN athlete IDs, never merely by different club.
                competing=set().union(*(set(aliases[n]) for n in espn_aliases[sid]))
                distinct={}
                for other in sorted(competing):
                    corroborated={other_sid for other_sid,pid in link_support if pid==other and other_sid!=sid and len(link_support[(other_sid,pid)])>=2 and linked[other_sid]=={other}}
                    if len(corroborated)==1:
                        other_sid=next(iter(corroborated))
                        reverse={pid for (s,pid),fs in link_support.items() if s==other_sid and len(fs)>=2}
                        if reverse=={other}:distinct[other]={"kind":"independent_same_fixture_crosswalk","espn_id":other_sid}
                    # Distinct age with consistent DOB/age is strong independent
                    # identity evidence. Require a >=3-year gap to tolerate dates.
                    dobset=births[other];ages=espn_ages[sid];pa=provider_ages[other]
                    if other not in distinct and len(dobset)==1 and len(ages)==1 and len(pa)==1:
                        dob=next(iter(dobset));target_age=next(iter(ages));p_age=next(iter(pa))
                        date=dt.date(2026,12,5)
                        age=date.year-dob.year-((date.month,date.day)<(dob.month,dob.day))
                        if abs(age-p_age)<=1 and abs(age-target_age)>=3:
                            distinct[other]={"kind":"independent_age_and_consistent_birth_date","age_difference":abs(age-target_age)}
                    # Simultaneous documented positive minutes for distinct
                    # clubs in distinct cities rule out a single athlete.
                    target_date=b.get(raw,"fixture","date");target_city=b.norm(b.get(raw,"fixture","venue","city"))
                    if other not in distinct and target_date and target_city:
                        start=dt.datetime.fromisoformat(target_date.replace("Z","+00:00"))
                        for other_tid,other_date,other_city in appearances[other]:
                            if other_tid==tid or not other_date or not b.norm(other_city) or b.norm(other_city)==target_city:continue
                            ost=dt.datetime.fromisoformat(other_date.replace("Z","+00:00"))
                            if start==ost:
                                distinct[other]={"kind":"simultaneous_positive_participation_distinct_clubs_and_cities"};break
                if competing:
                    print("AFP-R6 HF2 ALIAS AUDIT "+json.dumps({"candidate_count":len(competing),"same_club_candidates":sum(tid in provider_clubs[x] for x in competing),"independently_distinct":len(distinct),"same_fixture_collision":len(competing&existing),"espn_alias_count":len(espn_aliases[sid]),"espn_age_available":bool(espn_ages[sid]),"provider_dob_available":sum(bool(births[x]) for x in competing),"provider_age_available":sum(bool(provider_ages[x]) for x in competing),"provider_appearance_records":sum(len(appearances[x]) for x in competing),"distinct_evidence_types":dict(C.Counter(x["kind"] for x in distinct.values()))},sort_keys=True))
                assert competing==set(distinct),"existing provider alias candidate unresolved"
                report["distinct_homonyms_excluded"]+=len(distinct)
                # Shirt number is corroborating metadata, never an ID by itself.
                number=str(b.get(row,"statistics")[0].get("games",{}).get("number") or "")
                if number:
                    assert not any(str(b.get(p,"statistics")[0].get("games",{}).get("number") or "")==number for p in rows if b.get(p,"player","id") and b.arr(p.get("statistics"))),"same-fixture shirt collision"
                    known={str(num) for _,_,num in roster_matches if num not in (None,"",0)}
                    assert not known or number in known,"independent roster shirt mismatch"
                canonical="espn:"+sid
                assert canonical not in global_ids and canonical not in existing
                item=copy.deepcopy(row);item["player"]["id"]=canonical
                kept.append(item);seen_espn[sid]=(club,name);seen_appearances.add((fid,sid))
                register.append({"kind":"espn_observed_identity","canonical_id":canonical,"source_row":copy.deepcopy(row),"club":club,"team_id":tid,"espn_event_id":str(match["event_id"]),"espn_athlete_id":sid,"identity_sources":["ESPN same fixture with score reconciliation","ESPN same club roster"],"aggregate_scope":"observed_match_only","provider_id":None,"independently_distinct_homonyms":distinct})
                report["espn_active_reconciled"]+=1
            derived["players"]=kept
        assert fingerprint(raw)==before and not r2.validate_football(raw,expected)
        assert r2.validate_football(view,expected),"canonical view failed original shape/integrity validator"
        # Source metrics and positive minutes must remain exactly conserved.
        raw_active=[fingerprint(r.get("statistics")) for g in raw["players"] for r in g["players"] if positive(r)]
        new_active=[fingerprint(r.get("statistics")) for g in view["players"] for r in g["players"] if positive(r)]
        assert C.Counter(raw_active)==C.Counter(new_active),"active statistical evidence changed"
        views[fid]=view;evidence[fid]={"source_sha256":before,"raw":copy.deepcopy(raw),"records":register}
    assert report["inactive_quarantined"]==19 and 0<=report["inactive_unique_candidates"]<=19 and report["espn_active_reconciled"]==2
    report["canonical_fixtures"]=len(views);report["raw_provider_rejections"]=len(views)
    report["espn_unique_active_athletes"]=len(seen_espn)
    return views,evidence,dict(report)
