"""One bounded, resumable aggregate prefetch; no fixture calls, no publication."""
import collections as C,os,sys,time
from pathlib import Path
from pipeline import setup,save,a,u,r2,merge_team
from runtime import recover,official
from quota import Budget,eligible,Deferred
from ledger import Ledger,gh
PIN={"artifact_id":15855476242,"digest":"sha256:b4649e5245669480698180d4c03bd224c2db25470d0dbd99b2c5e18241e4f8e3","run_id":47360026077}
HEAD="6ae32c8533ca21ee176be37e1ef1eb5db8662f34"
def main(w):
    ledger=Ledger()
    d,ls=ledger.read()
    assert d["progress"]==PIN and d.get("checkpoint") is None and d.get("hf1_exception",{}).get("run_id")==47360026077
    assert gh(["repos/LAERCIOREHEM/formuladogol/pulls/95"])["head"]["sha"]==HEAD
    assert recover(w,partial=True)
    p=w/"progress.json";progress=a.load(p)
    assert progress["target"]==official() and progress["base"]=="R5"
    cache=progress["hf1_private_evidence"]
    assert len(cache)==12 and set(cache)==set(progress["hf1_scope"])
    state,season,private,keys=setup(w)
    groups=C.defaultdict(list)
    for f in cache.values():
        for g in a.b.arr(f.get("players")):
            tid=str(a.b.get(g,"team","id"))
            for r in a.b.arr(g.get("players")):
                if not a.b.get(r,"player","id"):
                    active=any((u.count(a.b.get(s,"games","minutes")) or 0)>0 for s in a.b.arr(r.get("statistics")))
                    groups[tid].append((r,active))
    assert sum(len(v) for v in groups.values())==21 and sum(active for v in groups.values() for _,active in v)==2
    # Active identities first, then other affected clubs, limited to observed remaining quota.
    targets=sorted(groups,key=lambda tid:(-sum(active for _,active in groups[tid]),-len(groups[tid]),tid))
    budget=Budget(os.environ["API_FOOTBALL_KEY"],limit=16)
    q=budget.status()
    print("HF1 AGGREGATE PLAN",{"clubs":len(targets),"active_clubs":sum(any(active for _,active in rows) for rows in groups.values()),"provider_remaining":q["remaining"],"module_remaining":ledger.available()})
    if not eligible(q) or ledger.available()==0:return
    d,ls=ledger.read()
    assert d["progress"]==PIN and d.get("hf1_aggregate_prefetch") is None
    d["hf1_aggregate_prefetch"]={"at":int(time.time()),"run_id":int(os.environ["GITHUB_RUN_ID"]),"source_artifact":PIN["artifact_id"],"max_calls":16}
    ledger.write(d,ls,"ops(afp): claim bounded affected-club aggregate prefetch")
    pages=progress.setdefault("hf1_aggregate_pages",{})
    def persist():
        tmp=p.with_suffix(".tmp");save(tmp,progress);os.replace(tmp,p)
    completed=0;incomplete=0
    for tid in targets:
        if tid in progress["teams"]:continue
        partial=pages.setdefault(tid,{})
        total=None;seen=set();fresh=[]
        try:
            for page in range(1,11):
                if str(page) not in partial:
                    if budget.used>=16 or ledger.available()==0:raise Deferred("bounded aggregate budget")
                    response=budget.call("players",{"league":71,"season":2026,"team":tid,"page":page})
                    partial[str(page)]=response;persist()
                response=partial[str(page)]
                paging=response.get("paging",{});rows=a.b.arr(response.get("response"));n=paging.get("total")
                assert paging.get("current")==page and type(n) is int and 1<=n<=10 and (total is None or total==n) and rows
                ids=[str(a.b.get(x,"player","id") or "") for x in rows]
                assert "" not in ids and len(set(ids))==len(ids) and not seen.intersection(ids)
                total=n;seen.update(ids);fresh.extend(rows)
                if page==total:break
            assert page==total
            merge_team(season,fresh,tid)
            progress["teams"][tid]=fresh;persist();completed+=1
        except Deferred:
            incomplete+=1;break
        except AssertionError:
            # Retain raw evidence for audit; never mark an invalid aggregate complete.
            incomplete+=1
            print("HF1 AGGREGATE integrity guard rejected team response; evidence retained")
            break
    # Evaluate exact normalized full/display names only, no fuzzy matching or new IDs.
    matched=C.Counter()
    for tid,records in groups.items():
        fresh=progress["teams"].get(tid,[])
        idx=C.defaultdict(set)
        for row in fresh:
            pid=str(a.b.get(row,"player","id") or "")
            if not pid or not any(str(a.b.get(s,"team","id"))==tid and a.b.get(s,"league","id")==71 and a.b.get(s,"league","season")==2026 for s in a.b.arr(row.get("statistics"))):continue
            for name in (a.b.get(row,"player","name")," ".join(str(a.b.get(row,"player",k) or "") for k in ("firstname","lastname")).strip()):
                if a.b.norm(name):idx[a.b.norm(name)].add(pid)
        for r,active in records:
            ids=idx.get(a.b.norm(a.b.get(r,"player","name")),set())
            matched[("active" if active else "inactive")+":"+("unique" if len(ids)==1 else "ambiguous" if len(ids)>1 else "unmatched")]+=1
    print("HF1 AGGREGATE RESULT",{"paid_calls":budget.used,"completed_clubs":completed,"incomplete_clubs":incomplete,"cached_clubs":len(progress["teams"]),"matches":dict(matched),"module_remaining":ledger.available()})
    persist()
if __name__=="__main__":
    os.umask(0o077);main(Path(sys.argv[1]).resolve())
