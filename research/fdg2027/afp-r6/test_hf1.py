"""Offline contract regression for automatic post-FINAL and team replacement."""
import json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from pipeline import merge_team,changes,restore_complete_aggregate_cache,reconcile_appearance_counts,a,r3
from ledger import transition,check,WINDOW
from runtime import validate,FILE
def stat(team,games):
    return {"team":{"id":team},"league":{"id":71,"season":2026},"games":{"appearences":games,"minutes":games*60}}
def player(pid,*stats):
    return {"player":{"id":pid,"name":"Fixture only"},"statistics":list(stats)}
old=[player(1,stat(1,3),stat(2,4)),player(2,stat(2,2))]
fresh=[player(1,stat(1,4)),player(3,stat(1,1))]
out=merge_team(old,fresh,"1")
assert len(out)==3 and out[0]["statistics"]==[stat(2,4),stat(1,4)]
assert old[0]["statistics"]==[stat(1,3),stat(2,4)]
try:merge_team(old,[player(3,stat(1,1))],"1")
except AssertionError:pass
else:raise AssertionError("dropped transferred player")
assert merge_team(out,fresh,"1")==out
# Complete retained pages are reused without a network Budget instance.
page={"paging":{"current":1,"total":1},"response":fresh}
cache={"teams":{},"hf1_aggregate_pages":{"1":{"1":page}}}
assert restore_complete_aggregate_cache(cache,old)==1 and cache["teams"]["1"]==fresh
assert restore_complete_aggregate_cache(cache,old)==0
incomplete={"teams":{},"hf1_aggregate_pages":{"1":{"1":{**page,"paging":{"current":1,"total":2}}}}}
assert restore_complete_aggregate_cache(incomplete,old)==0 and not incomplete["teams"]
# Exact-minute proof is mandatory; raw provider rows must be immutable.
import copy
def fixture(i,mins):
    return {"fixture":{"id":i},"players":[{"team":{"id":1},"players":[{"player":{"id":1},"statistics":[{"games":{"minutes":mins}}]}]}]}
fixtures={"1":fixture(1,40),"2":fixture(2,20)}
state={"catalog":{"2026":fixtures},"historical":fixtures}
assess=r3.assess
try:
    r3.assess=lambda raw,expected:(True,False)  # isolate reconciliation from R2 integration
    raw=[player(1,{"team":{"id":1},"league":{"id":71,"season":2026},"games":{"appearences":0,"minutes":60},"goals":{"total":1}})]
    snapshot=copy.deepcopy(raw)
    derived,evidence=reconcile_appearance_counts(state,raw)
    assert raw==snapshot and derived[0]["statistics"][0]["games"]["appearences"]==2
    assert derived[0]["statistics"][0]["goals"]==raw[0]["statistics"][0]["goals"] and len(evidence)==1
    assert evidence[0]["source_aggregate"]==raw[0]["statistics"][0]
    raw[0]["statistics"][0]["games"]["minutes"]=61
    derived,evidence=reconcile_appearance_counts(state,raw)
    assert not evidence and derived==raw
finally:r3.assess=assess
# No reset or refund when an interrupted run already reserved 80 calls.
d={"schema":1,"reservations":[]}
for i in range(80):d=transition(d,100000+i*13,str(i))
assert len(check(d,101100))==80
try:transition(d,101100,"blocked")
except RuntimeError:pass
else:raise AssertionError("quota reset on retry")
assert len(check(d,100000+WINDOW))==79
root=HERE.parents[2]
wf=(root/".github/workflows/fdg-afp-r6.yml").read_text()
assert "workflow_dispatch:" in wf and "schedule:" in wf and "git push origin HEAD:main" in wf and "gh workflow run deploy.yml --ref main" in wf
assert "gh workflow run fdg-afp-r6.yml --ref main" in (root/".github/workflows/atualizar-brasileirao.yml").read_text()
if "--offline" in sys.argv:
    print("AFP-R6 offline PASS: team replacement, dedup, transfer retention, reservation ceiling and automatic trigger")
    sys.exit(0)
assert FILE.is_file();d=validate(json.loads(FILE.read_bytes()))
assert len(d["squad"]["rows"])==20 and len(d["official_finals"])>=363
assert len(d["seasons"]["2026"]["rows"])>=740
# R6 public snapshot must reject an added private provider field.
d["seasons"]["2026"]["rows"][0]["provider_id"]="fixture"
try:validate(d)
except AssertionError:pass
else:raise AssertionError("private field leaked")
print("AFP-R6 HF1 contract PASS: team replacement, dedup, transfer retention, real public candidate and automatic trigger")
