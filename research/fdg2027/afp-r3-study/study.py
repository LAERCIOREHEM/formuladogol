"""Private research: re-evaluate the 20-club cohort, frozen E04, temporal sensitivity and AF-Squad coverage."""
import collections as C, datetime as dt, hashlib, io, json, math, os, statistics as S, sys, tarfile, zipfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE.parent/"afp-r3"))
import audit as a
sys.path.insert(0,str(HERE.parent/"e04"))
sys.path.insert(0,str(HERE.parent/"e03"))
import engine as e
import canonical as c
UPSTREAM=46183302500
UPSTREAM_SHA="5b8537b1f0d0c808ce1777b7039790ef27022c98"
def fetch_zip(meta,member,dest):
    raw=a.gh("repos/"+a.LOCK["repo"]+"/actions/artifacts/"+str(meta["id"])+"/zip")
    assert meta["digest"]=="sha256:"+hashlib.sha256(raw).hexdigest() and not meta["expired"]
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.namelist()==[member] and 0<z.getinfo(member).file_size<150_000_000
        dest.write_bytes(z.read(member))
def download(w,mode):
    a.download(w)
    lock=a.load(HERE.parent/"afp-r1/source-lock.json")
    x=next(x for x in lock["artifacts"] if x["label"]=="e04")
    r=json.loads(a.gh("repos/"+a.LOCK["repo"]+"/actions/runs/"+str(x["run"])))
    assert r["head_branch"]=="main" and r["conclusion"]=="success" and r["head_sha"]==x["commit"] and r["path"]==x["path"]
    m=json.loads(a.gh("repos/"+a.LOCK["repo"]+"/actions/artifacts/"+str(x["id"])))
    assert m["name"]==x["name"] and m["digest"]=="sha256:"+x["sha256"] and m["workflow_run"]["id"]==x["run"]
    fetch_zip(m,x["member"],w/"e04.json.gpg")
    if mode=="recovered":
        r=json.loads(a.gh("repos/"+a.LOCK["repo"]+"/actions/runs/"+str(UPSTREAM)))
        assert r["head_branch"]=="main" and r["head_sha"]==UPSTREAM_SHA and r["conclusion"]=="success" and r["path"]==".github/workflows/fdg-afp-r3.yml"
        metas=json.loads(a.gh("repos/"+a.LOCK["repo"]+"/actions/runs/"+str(UPSTREAM)+"/artifacts?per_page=100"))["artifacts"]
        for name,member,out in (("afp-r3-recover-encrypted","private.tar.gpg","recovered.tar.gpg"),("afp-r3-recover-aggregate","report.json","recovered-report.json")):
            m=[x for x in metas if x["name"]==name]
            assert len(m)==1 and m[0]["workflow_run"]["id"]==UPSTREAM and m[0]["workflow_run"]["head_sha"]==UPSTREAM_SHA
            fetch_zip(m[0],member,w/out)
    print("AFP-R3 study: pinned source archives verified")
def recovered(w):
    with tarfile.open(w/"recovered.tar","r:") as t:
        names={m.name for m in t.getmembers()}
        assert names in ({"state.json","audit-private.json"},{"state.json","audit-private.json","season-private.json"})
        for m in t.getmembers():
            assert m.isfile() and 0<m.size<180_000_000
            (w/("recovered-"+m.name)).write_bytes(t.extractfile(m).read())
    return a.r2.load(w/"recovered-state.json"),a.load(w/"recovered-season-private.json") if (w/"recovered-season-private.json").exists() else [],a.load(w/"recovered-report.json")
def mean(v):return S.mean(v) if v else None
def ranks(values):
    return [1+sum(w>v for w in values)+(sum(w==v for w in values)-1)/2 for v in values]
def corr(x,y):
    if len(x)<3 or len(x)!=len(y):return None
    try:return round(S.correlation(x,y),6)
    except S.StatisticsError:return None
def comparison(rows,roster):
    clubs=a.canonical_clubs(roster)
    rank=a.load(ROOT/"dados-br/ranking-desempenho.json")
    groups=C.defaultdict(list)
    for r in rows:
        if r["rating"] is not None and r["eligible"]:
            c=clubs.get(a.b.club(r["club"]))
            if c:groups[c].append(r["rating"])
    values=[]
    for r in rank["ranking"]:
        q=groups[r["time"]];values.append({"club":r["time"],"n":len(q),"mean_technical":round(mean(q),6) if q else None,"af_score":r["indice_final"],"score_rank":r["pos"]})
    z=[x for x in values if x["n"]];x=[r["mean_technical"] for r in z];y=[r["af_score"] for r in z]
    rx,ry=ranks(x),ranks(y)
    for r,v in zip(z,rx):r["afp_rank"]=v
    return {"n_clubs":len(z),"n_players":sum(r["n"] for r in z),"pearson":corr(x,y),"spearman":corr(rx,ry),"af_score_as_of":rank["atualizado_em"],"clubs":values}
def raw_model_rows(state,observed):
    fixtures=[];raw=[];clubs={};minute_den=C.Counter();field_avail=C.defaultdict(C.Counter);positions=C.Counter()
    for y in e.YEARS:
        for fid,g in state["catalog"][str(y)].items():
            kick=c.timestamp(a.b.get(g,"fixture","date"));t=e.stamp(kick)
            if t>observed:continue
            home=str(a.b.get(g,"teams","home","id"));away=str(a.b.get(g,"teams","away","id"))
            key=c.f.identity("fixture",c.P,fid,str(y));h=c.f.identity("club",c.P,home);v=c.f.identity("club",c.P,away)
            clubs[h]=a.b.get(g,"teams","home","name");clubs[v]=a.b.get(g,"teams","away","name")
            fixtures.append({"fixture_id":key,"home_id":h,"away_id":v,"score":g["goals"],"year":y,"t":t,"kickoff_at":kick})
            game=state["historical"].get(fid,{})
            if not a.r2.validate_football(game,g):continue
            for group in a.b.arr(game.get("players")):
                tid=str(a.b.get(group,"team","id"))
                for p in a.b.arr(group.get("players")):
                    ss=a.b.arr(p.get("statistics"))
                    if not ss or not c.active(ss[0]):continue
                    s=ss[0];m=a.b.get(s,"games","minutes");pos=a.b.get(s,"games","position")
                    if y==2026 and a.number(m) and m>0:
                        minute_den[key,c.f.identity("club",c.P,tid)]+=m
                        positions[str(pos)]+=1
                        for k,path in a.METRICS.items():
                            val=a.b.get(s,*path)
                            if a.number(val):field_avail[str(pos)][k]+=1
                    r=c.row(str(y),fid,tid,p,s,kick,e.iso(observed),"R3_RESEARCH")
                    r.update(year=y,t=t);raw.append(r)
    return fixtures,raw,clubs,minute_den,{p:{k:round(100*v/positions[p],2) for k,v in vls.items()} for p,vls in field_avail.items()}
def profiles(state,models,observed,roster,season):
    fixtures,raw,clubs,den,fields=raw_model_rows(state,observed)
    prepared=e.prepare(fixtures,raw);by=C.defaultdict(list)
    for r in prepared:by[r["player_id"]].append(r)
    original=e.HALF
    # Descriptive ratings use the same frozen coefficients and 180-day half-life.
    # No artificial lag for the *current descriptive* snapshot; pregame study retains it.
    descriptive=[dict(r,available=r["t"]) if r["year"]==2026 else r for r in prepared]
    desc=C.defaultdict(list)
    for r in descriptive:desc[r["player_id"]].append(r)
    census={};private_rows=[]
    for r in raw:
        if r["year"]!=2026:continue
        m=r["raw"].get("minutes")
        if not a.number(m) or m<=0:continue
        pid=r["player_id"];p=census.setdefault(pid,{"names":set(),"clubs":C.Counter(),"last":None})
        p["names"].add(r["source_name"] or "");p["clubs"][r["club_id"]]+=m
        if p["last"] is None or r["t"]>p["last"]["t"]:p["last"]=r
    for pid,entry in census.items():
        cur=[r for r in desc.get(pid,[]) if r["year"]==2026]
        last=entry["last"];club=clubs.get(last["club_id"],"");pos=last["values"].get("position")
        p=e.profile(desc.get(pid,[]),pos,observed,models) if pos in models else {"rating":None,"confidence":0}
        minutes=sum(r["m"] for r in cur)
        eligible=p["rating"] is not None and p["confidence"]>=25 and minutes>=450 and observed-last["t"]<=60*86400
        private_rows.append({"provider_player_id":pid,"name":last["source_name"],"club":club,"position":pos,"rating":p["rating"],"confidence":p["confidence"],"eligible":eligible,"observed_minutes":sum(entry["clubs"].values()),"validated_minutes":minutes,"club_stints":dict(entry["clubs"]),"status":"candidate" if eligible else "insufficient_or_unvalidated_evidence"})
    # Explicitly retain season-endpoint participants missing from match-level archive.
    for s in season:
        pid=str(a.b.get(s,"player","id") or "")
        if not pid:continue
        key=c.f.identity("player",c.P,pid)
        if key in census:continue
        relevant=[x for x in a.b.arr(s.get("statistics")) if a.b.get(x,"league","id")==71 and a.b.get(x,"league","season")==2026 and ((a.number(a.b.get(x,"games","minutes")) and a.b.get(x,"games","minutes")>0) or (a.number(a.b.get(x,"games","appearences")) and a.b.get(x,"games","appearences")>0))]
        if relevant:private_rows.append({"provider_player_id":key,"name":a.b.get(s,"player","name"),"club":None,"position":None,"rating":None,"confidence":0,"eligible":False,"status":"season_endpoint_only"})
    assert len({x["provider_player_id"] for x in private_rows})==len(private_rows)
    # Compare recency alternatives only on identical retrospective target observations.
    keys=("90","120","180","240","current_only","neutral");errors={k:[0.,0.] for k in keys};n=0;alln=0;byrole=C.Counter();squad=C.defaultdict(lambda:[0.,0.])
    for r in prepared:
        if r["year"]!=2026:continue
        alln+=1;hist=by[r["player_id"]];axes=e.target(r,models)
        e.HALF=original
        pre=e.profile(hist,r["pos"],r["t"],models)
        if pre["rating"] is not None and pre["confidence"]>=25:
            v=squad[r["fixture_id"],r["club_id"]];v[0]+=r["m"];v[1]+=r["m"]*pre["rating"]
        target=[(k,e.score(z)) for k,z in zip(("offense","defense"),axes) if z is not None]
        if not target:continue
        preds={}
        for h in (90,120,180,240):
            e.HALF=h*86400
            p=e.profile(hist,r["pos"],r["t"],models)
            if all(p[k] is not None for k,v in target):preds[str(h)]=mean([p[k] for k,v in target])
        e.HALF=original
        p=e.profile([x for x in hist if x["year"]==2026],r["pos"],r["t"],models)
        if all(p[k] is not None for k,v in target):preds["current_only"]=mean([p[k] for k,v in target])
        if len(preds)!=5:continue
        preds["neutral"]=50.;actual=mean([v for k,v in target]);n+=1;byrole[r["pos"]]+=1
        for k,v in preds.items():errors[k][0]+=abs(v-actual);errors[k][1]+=(v-actual)**2
    e.HALF=original
    cov=[squad[k][0]/m for k,m in den.items() if m>0]
    report={"observed_private":len(private_rows),"eligible_descriptive":sum(r["eligible"] for r in private_rows),"comparative_descriptive":comparison([r for r in private_rows if r["club"]],roster),"field_numeric_availability_by_role":fields,"temporal_sensitivity":{"paired_rows":n,"total_core_2026_rows":alln,"roles":dict(byrole),"metrics":{k:{"mae":round(v[0]/n,5),"rmse":round(math.sqrt(v[1]/n),5)} for k,v in errors.items()} if n else {},"note":"Retrospective seven-day simulated lag, frozen prior-year calibration; common sample; not point-in-time certified"},"af_squad":{"team_fixture_observations":len(cov),"coverage_mean":round(mean(cov),6) if cov else None,"team_fixture_90pct_or_more":sum(v>=.9 for v in cov),"team_fixture_full":sum(v>=1-1e-9 for v in cov),"note":"Actual post-match minutes, pregame retrospective ratings; no predictive promotion"}}
    return report,private_rows
def run(w,mode):
    roster=a.load(ROOT/"dados-br/elencos.json")["elencos"];old=a.read_rank(w)
    matched=[r for r,pid in a.identity_candidates(old,roster)]
    baseline=comparison(matched,roster)
    assert baseline["n_clubs"]==20 and baseline["n_players"]==281
    if mode=="recovered":
        state,season,recovery=recovered(w);observed=e.stamp(recovery["snapshot"])
    else:
        state=a.r2.load(w/"state.json");season=[];recovery=None;observed=e.stamp("2026-11-27T20:24:53Z")
    model=a.load(w/"e04.json")
    assert model["version"]=="E04.1" and model["production_ready"] is False
    result,private=profiles(state,model["folds"]["2026"]["models"],observed,roster,season)
    report={"version":"AFP-R3-study","mode":mode,"baseline_normalized_20_clubs":baseline,"research":result,"recovery":{k:recovery.get(k) for k in ("public_finals","provider_catalogued","detailed_fixtures","participant_ids","season_pagination_complete","season_endpoint_positive_ids","season_endpoint_only_ids","api_requests","stop_reason")} if recovery else None,"publication":"BLOCKED","rights_certified":False,"identity_certified":False,"semantic_certified":False,"provider_benchmark":"NOT_RUN_NO_SPORTMONKS_TRIAL_CREDENTIALS","api_requests":0}
    a.save(w/"study-report.json",report);a.save(w/"ranking-private.json",private)
    print("AFP-R3 STUDY AGGREGATE "+json.dumps(report,ensure_ascii=False,sort_keys=True))
if __name__=="__main__":
    os.umask(0o077)
    if sys.argv[1]=="test":
        assert ranks([2,4,2])==[2.5,1,2.5] and corr([1,2,3],[3,2,1])==-1
        print("AFP-R3 study correlation and rank tests PASS")
    else:
        w=Path(sys.argv[2]).resolve();assert ROOT not in w.parents and w!=ROOT
        (download if sys.argv[1]=="download" else run)(w,sys.argv[3])
