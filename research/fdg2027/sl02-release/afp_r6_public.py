"""R6 derived-only release contract. Private provider IDs never reach Pages."""
import hashlib,json,math,re
from datetime import datetime
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
FILE=ROOT/"research/fdg2027/afp-r6/approved-snapshot.json"
HEX=re.compile(r"^[a-f0-9]{64}$")
PLAYER={"key","name","club","clubs","position","rating","confidence","coverage","minute_band","identity","position_rank"}
SQUAD={"club","rating","participants","rated","known_minutes_coverage","unknown_minutes_stints"}
def number(v):return type(v) in (int,float) and math.isfinite(v) and 0<=v<=100
def encode(x):return (json.dumps(x,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n").encode()
def validate(d):
    required={"schema","version","publication","as_of","seasons","squad","official_finals","identity_unresolved","changes"}
    assert required<=set(d)<=required|{"identity_reconciliation","aggregate_reconciliation"}
    if "aggregate_reconciliation" in d:
        q=d["aggregate_reconciliation"]
        assert set(q)=={"reconciled_stints","affected_clubs","method"}
        assert type(q["reconciled_stints"]) is int and type(q["affected_clubs"]) is int
        assert 1<=q["affected_clubs"]<=min(20,q["reconciled_stints"])
        assert q["method"]=="exact_minutes_positive_match_ledger"
    if "identity_reconciliation" in d:
        q=d["identity_reconciliation"]
        assert set(q)=={"canonical_fixtures","quarantined_records","unique_name_candidates","espn_observed_athletes","espn_observed_appearances"}
        assert all(type(v) is int for v in q.values())
        assert q["canonical_fixtures"]==12 and q["quarantined_records"]==19 and 0<=q["unique_name_candidates"]<=19 and q["espn_observed_athletes"]==1 and q["espn_observed_appearances"]==2
    assert d["schema"]==1 and d["version"]=="AFP-R6" and d["publication"]=="EXPERIMENTAL_DERIVED" and set(d["seasons"])=={"2026"}
    assert datetime.fromisoformat(d["as_of"]).tzinfo is not None
    s=d["seasons"]["2026"];assert set(s)=={"as_of","coverage","rows"} and s["as_of"]==d["as_of"]
    c=s["coverage"];assert set(c)=={"catalogued","detailed"} and all(type(v) is int for v in c.values()) and 346<=c["detailed"]<=c["catalogued"]<=380 and c["catalogued"]>=363
    finals=d["official_finals"];assert len(finals)==c["catalogued"] and all(re.fullmatch(r"\d+",k) and isinstance(v,list) and len(v)==2 and all(type(x) is int and 0<=x<=99 for x in v) for k,v in finals.items())
    rows=s["rows"];assert len(rows)>=740 and len(rows)==len({r["key"] for r in rows})
    for r in rows:
        assert set(r)==PLAYER and re.fullmatch(r"p[1-9]\d*",r["key"]) and isinstance(r["name"],str) and 0<len(r["name"])<=128
        assert r["position"] in ("G","D","M","F","U") and r["club"] in r["clubs"] and len(r["clubs"])==len(set(r["clubs"]))
        assert r["identity"] in ("corroborated","candidate","provider_only","espn_observed") and r["minute_band"] in (None,1,180,450,900,1350,1800)
        assert all(number(r[k]) for k in ("confidence","coverage")) and (r["rating"] is None or number(r["rating"]))
        assert r["position_rank"]==(None if r["rating"] is None else 1+sum(x["position"]==r["position"] and x["rating"] is not None and x["rating"]>r["rating"] for x in rows))
    assert sum(r["identity"]=="espn_observed" for r in rows)==d.get("identity_reconciliation",{}).get("espn_observed_athletes",0)
    squad=d["squad"];assert set(squad)=={"schema","as_of","rows"} and squad["schema"]==1 and squad["as_of"]==d["as_of"]
    assert len(squad["rows"])==20 and {r["club"] for r in squad["rows"]}=={club for r in rows for club in r["clubs"]}
    for r in squad["rows"]:
        assert set(r)==SQUAD and number(r["rating"]) and number(r["known_minutes_coverage"])
        assert all(type(r[k]) is int and r[k]>=0 for k in ("participants","rated","unknown_minutes_stints"))
        assert r["participants"]==sum(r["club"] in x["clubs"] for x in rows) and 0<r["rated"]<=r["participants"] and r["unknown_minutes_stints"]<=r["participants"]
    assert type(d["identity_unresolved"]) is int and d["identity_unresolved"]>=0
    assert len(d["changes"])==len(rows) and {x["key"] for x in d["changes"]}=={r["key"] for r in rows}
    for x in d["changes"]:
        assert set(x)=={"key","delta","position_delta","new"} and type(x["new"]) is bool
        assert x["delta"] is None or (type(x["delta"]) in (int,float) and math.isfinite(x["delta"]) and -100<=x["delta"]<=100)
        assert x["position_delta"] is None or type(x["position_delta"]) is int
    return d
def payload():
    if not FILE.exists():return None
    assert FILE.is_file() and not FILE.is_symlink()
    raw=FILE.read_bytes();d=validate(json.loads(raw))
    assert raw==encode(d),"noncanonical R6 bytes"
    return raw
