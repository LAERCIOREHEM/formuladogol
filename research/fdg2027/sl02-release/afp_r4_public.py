"""Strict publication contract for original experimental derived scores only."""
import collections as C,hashlib,json,math
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
DIR=ROOT/"research/fdg2027/afp-r4-final"
CLUBS=set(json.loads((ROOT/"dados-br/elencos.json").read_text())["elencos"])
SOURCE_SHA="4946b193fcaba3a9fa6dbc5eb31e001ba2c12d4e2e8f01277bcc17cd173c483f"
FIELDS={"key","name","club","clubs","position","rating","impact","form","percentile","position_rank","confidence","coverage","minute_band","identity"}
def score(x):return type(x) in (int,float) and math.isfinite(x) and 0<=x<=100
def validate_r4(payload,cert):
    assert set(cert)=={"schema","version","decision","source_run","source_artifact_sha256","data_sha256","owner_authorization","rights_status","semantic_status","identity_status"}
    assert cert["schema"]==1 and cert["version"]=="AFP-R4.1" and cert["decision"]=="EXPERIMENTAL_OWNER_AUTHORIZED"
    assert cert["source_run"]==46185362992 and cert["source_artifact_sha256"]==SOURCE_SHA and cert["data_sha256"]==hashlib.sha256(payload).hexdigest()
    assert cert["owner_authorization"]=="2026-11-28T20:39:40Z" and cert["rights_status"]=="DERIVED_ONLY_NO_LICENSE_ASSERTED" and cert["semantic_status"]=="EXPERIMENTAL" and cert["identity_status"]=="PROVIDER_CENSUS_WITH_UNRESOLVED_CROSSWALK"
    d=json.loads(payload);assert set(d)=={"schema","version","publication","as_of","seasons"} and d["schema"]==1 and d["version"]=="AFP-R4.1" and d["publication"]=="EXPERIMENTAL_DERIVED" and set(d["seasons"])=={"2026"}
    s=d["seasons"]["2026"];assert set(s)=={"as_of","coverage","rows"} and s["coverage"]=={"catalogued":363,"detailed":346}
    rows=s["rows"];assert len(rows)==740 and len({r["key"] for r in rows})==740
    assert {c for r in rows for c in r["clubs"]}==CLUBS and sum(len(r["clubs"]) for r in rows)==764
    groups=C.defaultdict(list)
    for r in rows:
        assert set(r)==FIELDS and isinstance(r["key"],str) and r["key"].startswith("p") and len(r["key"])<=8
        assert isinstance(r["name"],str) and 0<len(r["name"])<=128 and r["club"] in CLUBS and r["club"] in r["clubs"] and len(set(r["clubs"]))==len(r["clubs"]) and set(r["clubs"])<=CLUBS
        assert r["position"] in ("G","D","M","F","U") and r["minute_band"] in (None,1,180,450,900,1350,1800) and r["identity"] in ("corroborated","candidate","provider_only")
        assert score(r["confidence"]) and score(r["coverage"]) and (r["form"] is None or score(r["form"]))
        if r["percentile"] is None:assert all(r[k] is None for k in ("rating","impact","position_rank"))
        else:
            assert all(score(r[k]) for k in ("rating","impact","percentile")) and type(r["position_rank"]) is int and r["position_rank"]>=1 and r["position"]!="U"
            groups[r["position"]].append(r)
    assert sum(map(len,groups.values()))==738 and sum(r["form"] is not None for r in rows)==726
    for g in groups.values():
        for r in g:
            greater=sum(x["percentile"]>r["percentile"] for x in g);equal=sum(x["percentile"]==r["percentile"] for x in g)
            assert r["position_rank"]==1+greater and abs(r["percentile"]-round(100*(len(g)-greater-equal+.5*equal)/len(g),3))<.001
    return d
def r4_payload():
    data=DIR/"approved-ranking.json";cert=DIR/"approved-release.json"
    if not data.exists() and not cert.exists():return None
    assert data.is_file() and cert.is_file() and not data.is_symlink() and not cert.is_symlink()
    payload=data.read_bytes();validate_r4(payload,json.loads(cert.read_text()));return payload
