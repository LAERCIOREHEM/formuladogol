"""Offline equivalence and cooldown tests; all fixtures are synthetic."""
import copy
from rejection_diagnostics import diagnose,selective_plan,LEGACY_COMPLETION,WINDOW,r2
def fixture():
    f={"fixture":{"id":1,"date":"2026-12-02T22:00:00+00:00"},"league":{"id":71,"season":2026},"teams":{"home":{"id":11,"name":"Bahia"},"away":{"id":22,"name":"Palmeiras"}},"goals":{"home":1,"away":0}}
    f["players"]=[{"team":{"id":tid},"players":[{"player":{"id":tid*100+i+1},"statistics":[{"games":{"minutes":90}}]} for i in range(11)]} for tid in (11,22)]
    return f
expected=fixture()
cases=0
def check(change,reason=None):
    global cases
    raw=copy.deepcopy(expected);change(raw)
    out=diagnose(raw,expected)
    assert out["valid"]==r2.validate_football(raw,expected)
    assert (reason in out["reason_codes"]) if reason else out["valid"]
    # Report includes types/counts only, never private athlete identifiers.
    assert all("id" not in x and "player" not in x for x in out["group_counts"])
    cases+=1
check(lambda x:None)
check(lambda x:x["fixture"].update(id=2),"fixture_id_mismatch")
check(lambda x:x["teams"]["home"].update(name="Flamengo"),"fixture_identity_mismatch")
check(lambda x:x["league"].update(id=72),"league_id_mismatch")
check(lambda x:x["league"].update(season=2025),"season_mismatch")
check(lambda x:x["goals"].update(home=2),"score_mismatch")
check(lambda x:x["players"].pop(),"team_group_count")
check(lambda x:x["players"][0]["team"].update(id=99),"team_id_mismatch")
check(lambda x:x["players"][0]["players"][0]["player"].update(id=None),"missing_player_id")
check(lambda x:x["players"][0]["players"][1]["player"].update(id=1101),"duplicate_player_id")
for v in ("90",None,0,-1,{},[],float("nan")):
    check(lambda x,v=v:x["players"][0]["players"][0]["statistics"][0]["games"].update(minutes=v),"fewer_than_11_strict_positive_minutes")
check(lambda x:x["players"][0]["players"][0].update(statistics=[{"games":{"minutes":None}},{"games":{"minutes":90}}]),"fewer_than_11_strict_positive_minutes")
check(lambda x:x["players"][0]["players"][0].update(statistics=[]),"fewer_than_11_strict_positive_minutes")
check(lambda x:x["players"][0]["players"][0]["statistics"][0]["games"].update(minutes=True))
check(lambda x:x["players"][0]["players"][0]["statistics"][0]["games"].update(minutes=45.5))
a={str(i):{k:LEGACY_COMPLETION-300 for k in ("single","grouped","players")} for i in range(12)}
ids=list(a)
assert selective_plan(ids,a,{},LEGACY_COMPLETION+WINDOW-1)==([],[],ids)
assert selective_plan(ids,a,{},LEGACY_COMPLETION+WINDOW)==([],ids,[])
a["0"]["players"]=LEGACY_COMPLETION+WINDOW
assert selective_plan(ids,a,{},LEGACY_COMPLETION+WINDOW)==([],ids[1:],["0"])
assert selective_plan(["new"],{}, {},LEGACY_COMPLETION)==(["new"],[],[])
print(f"AFP-R6 GRANULAR DIAGNOSTIC PASS: {cases} validator-equivalent cases; 12-fixture cooldown and selective retry tests; zero provider calls")

from rejection_diagnostics import exceptional_scope
legacy={fid:{k:{"valid":False} for k in ("single","grouped","players")} for fid in ids}
assert exceptional_scope(ids,a,legacy)==sorted(ids)
assert exceptional_scope(ids[:-1],a,legacy)==[]
assert exceptional_scope(ids+["new"],a,legacy)==[]
legacy["0"]["players"]["reason_codes"]=["missing_player_id"]
assert exceptional_scope(ids,a,legacy)==[]
print("AFP-R6 HF1 exact twelve-fixture scope PASS")
