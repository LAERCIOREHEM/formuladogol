"""Offline contract regression for automatic post-FINAL and team replacement."""
import json,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
from pipeline import merge_team,changes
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
