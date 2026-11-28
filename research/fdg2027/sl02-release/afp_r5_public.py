"""R5 projection: one individual rating, separately validated derived club averages."""
import hashlib,json,math
from pathlib import Path
ROOT=Path(__file__).resolve().parent
FILE=ROOT/"afp-r5-squad.json"
FIELDS={"club","rating","participants","rated","known_minutes_coverage","unknown_minutes_stints"}
def number(x):return type(x) in (int,float) and math.isfinite(x) and 0<=x<=100
def encode(x):return (json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
def project(raw,squad):
    d=json.loads(raw);assert d["version"]=="AFP-R4.1"
    rows=d["seasons"]["2026"]["rows"]
    assert set(squad)=={"schema","source_sha256","source_run","as_of","rows"}
    assert squad["schema"]==1 and squad["source_sha256"]==hashlib.sha256(raw).hexdigest() and squad["source_run"]==46185362992 and squad["as_of"]==d["as_of"]
    assert len(squad["rows"])==20 and len({r["club"] for r in squad["rows"]})==20
    clubs={c for r in rows for c in r["clubs"]}
    assert {r["club"] for r in squad["rows"]}==clubs
    for r in squad["rows"]:
        assert set(r)==FIELDS and number(r["rating"]) and number(r["known_minutes_coverage"])
        assert all(type(r[k]) is int and r[k]>=0 for k in ("participants","rated","unknown_minutes_stints"))
        assert r["participants"]==sum(r["club"] in x["clubs"] for x in rows) and 0<r["rated"]<=r["participants"] and r["unknown_minutes_stints"]<=r["participants"]
    assert sum(r["participants"] for r in squad["rows"])==764
    result=[]
    for r in rows:
        row={k:r[k] for k in ("key","name","club","clubs","position","rating","confidence","coverage","minute_band","identity")}
        row["position_rank"]=None if r["rating"] is None else 1+sum(x["position"]==r["position"] and x["rating"] is not None and x["rating"]>r["rating"] for x in rows)
        result.append(row)
    assert len(result)==740 and sum(r["rating"] is not None for r in result)==738
    d["seasons"]["2026"]["rows"]=result;d["version"]="AFP-R5";d["squad"]=squad
    return encode(d)
def r5_payload(raw):
    if not FILE.exists():raise ValueError("AF-Squad derived snapshot missing")
    assert FILE.is_file() and not FILE.is_symlink()
    return project(raw,json.loads(FILE.read_text()))
