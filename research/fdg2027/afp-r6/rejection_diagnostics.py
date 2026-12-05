"""Private aggregate rejection diagnostics. The original R2 validator remains authoritative."""
import collections as C
import datetime as dt
import math
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"e02"))
import historical_r2 as r2
b=r2.base
WINDOW=86400
# Prior checkpoint used a run-start timestamp for all requests. Conservatively
# wait 24h from the observed completion of its last request, rounded up.
LEGACY_COMPLETION=dt.datetime(2026,12,4,13,53,tzinfo=dt.timezone.utc).timestamp()
ROUTES=frozenset(("single","grouped","players"))

def minute_kind(v):
    if v is None:return "null"
    if isinstance(v,bool):return "boolean"
    if isinstance(v,(int,float)):
        if not math.isfinite(v):return "nonfinite_numeric"
        if v<=0:return "nonpositive_numeric"
        return "positive_numeric"
    if isinstance(v,str):
        try:n=float(v)
        except (ValueError,OverflowError):return "nonnumeric_string"
        return "positive_numeric_string" if math.isfinite(n) and n>0 else "other_string"
    return "other_type"

def diagnose(raw,expected):
    reasons=set()
    if r2.football_id(raw)!=r2.football_id(expected):reasons.add("fixture_id_mismatch")
    if b.football_key(raw)!=b.football_key(expected):reasons.add("fixture_identity_mismatch")
    if b.get(raw,"league","id")!=71:reasons.add("league_id_mismatch")
    if b.get(raw,"league","season")!=b.get(expected,"league","season"):reasons.add("season_mismatch")
    if raw.get("goals")!=expected.get("goals"):reasons.add("score_mismatch")
    groups=b.arr(raw.get("players"))
    expected_teams={str(b.get(expected,"teams",s,"id")) for s in ("home","away")}
    seen={str(b.get(g,"team","id")) for g in groups}
    if len(groups)!=2:reasons.add("team_group_count")
    if seen!=expected_teams:reasons.add("team_id_mismatch")
    rows_summary=[]
    for group in groups:
        rows=b.arr(group.get("players"))
        ids=[str(b.get(p,"player","id") or "") for p in rows]
        types=C.Counter();active=0;missing_statistics=0
        for p in rows:
            stats=b.get(p,"statistics")
            if not isinstance(stats,list) or not stats:
                missing_statistics+=1;continue
            v=b.get(stats[0],"games","minutes")
            types[minute_kind(v)]+=1
            # Exact historical predicate, including its existing bool behavior.
            if isinstance(v,(int,float)) and v>0:active+=1
        missing=ids.count("")
        duplicates=len(ids)-len(set(ids))
        if active<11:reasons.add("fewer_than_11_strict_positive_minutes")
        if missing:reasons.add("missing_player_id")
        if duplicates:reasons.add("duplicate_player_id")
        rows_summary.append({"rows":len(rows),"strict_active":active,"missing_ids":missing,"duplicate_excess":duplicates,"missing_statistics":missing_statistics,"first_minutes_types":dict(sorted(types.items()))})
    valid=r2.validate_football(raw,expected)
    assert valid==(not reasons),"diagnostic/validator divergence"
    return {"valid":valid,"groups":len(groups),"reason_codes":sorted(reasons),"group_counts":rows_summary}

def selective_plan(pending,attempts,diagnostics,now):
    # Previously rejected through all three endpoints: retry only the dedicated
    # player route, after every endpoint's last attempt has cooled down.
    selective=[];normal=[];blocked=[]
    for fid in pending:
        prior=attempts.get(fid,{})
        if not ROUTES<=set(prior):
            normal.append(fid);continue
        last=max(float(prior[k]) for k in ROUTES)
        old=diagnostics.get(fid,{})
        if any("reason_codes" not in old.get(k,{}) for k in ROUTES):
            last=max(last,LEGACY_COMPLETION)
        if now-last>=WINDOW:selective.append(fid)
        else:blocked.append(fid)
    return normal,selective,blocked


def exceptional_scope(pending,attempts,diagnostics):
    """Exactly twelve legacy three-route rejections; never broaden the exception."""
    if len(pending)!=12 or len(set(pending))!=12:return []
    for fid in pending:
        if not ROUTES<=set(attempts.get(fid,{})):return []
        records=diagnostics.get(fid,{})
        if not all(records.get(k,{}).get("valid") is False and "reason_codes" not in records[k] for k in ROUTES):return []
    return sorted(pending)
