"""Verify pinned encrypted artifact; export only derived ratings, bands and identity labels."""
import collections as C,hashlib,json,os,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]
sys.path.insert(0,str(HERE.parent/"afp-r3-study"))
import study
sys.path.insert(0,str(HERE.parent/"sl02-release"))
from afp_r4_public import validate_r4,SOURCE_SHA
def download(w):
    a=study.a;repo=a.LOCK["repo"]
    r=json.loads(a.gh("repos/"+repo+"/actions/runs/46185362992"))
    assert r["head_branch"]=="main" and r["head_sha"]=="73744fee5fdf7466a8ff2a88839aed62e623b0fa" and r["conclusion"]=="success"
    m=json.loads(a.gh("repos/"+repo+"/actions/artifacts/15279477036"))
    assert m["name"]=="afp-r4.1-encrypted" and m["workflow_run"]["id"]==46185362992 and m["digest"]=="sha256:"+SOURCE_SHA
    study.fetch_zip(m,"private-r4.1.json.gpg",w/"private.gpg")
def encode(v):return (json.dumps(v,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
def export(w):
    d=json.loads((w/"private.json").read_text());ident=d["identity_evidence"];strong=set(ident["crosswalk_corroborated"].values());weak=set(ident["crosswalk_candidates"].values())
    rows=[]
    for i,r in enumerate(sorted(d["rows"],key=lambda r:(r["name"].casefold(),r["id"])),1):
        clubs=sorted({s["club"] for s in r["stints"]});club=r["last_observed_club"] or clubs[0]
        m=r["minutes"];band=max([v for v in (1,180,450,900,1350,1800) if m is not None and m>=v],default=None)
        rows.append(dict(key="p"+str(i),name=r["name"],club=club,clubs=clubs,position=r["role"] or "U",rating=r["performance"],impact=r["impact"],form=r["form"]["rating"],percentile=r["index"],position_rank=r["position_rank"],confidence=r["confidence"],coverage=r["coverage"],minute_band=band,identity="corroborated" if r["id"] in strong else "candidate" if r["id"] in weak else "provider_only"))
    asof="2026-11-28T20:00:10.571809+00:00"
    payload=encode({"schema":1,"version":"AFP-R4.1","publication":"EXPERIMENTAL_DERIVED","as_of":asof,"seasons":{"2026":{"as_of":asof,"coverage":{"catalogued":363,"detailed":346},"rows":rows}}})
    cert={"schema":1,"version":"AFP-R4.1","decision":"EXPERIMENTAL_OWNER_AUTHORIZED","source_run":46185362992,"source_artifact_sha256":SOURCE_SHA,"data_sha256":hashlib.sha256(payload).hexdigest(),"owner_authorization":"2026-11-28T20:39:40Z","rights_status":"DERIVED_ONLY_NO_LICENSE_ASSERTED","semantic_status":"EXPERIMENTAL","identity_status":"PROVIDER_CENSUS_WITH_UNRESOLVED_CROSSWALK"}
    validate_r4(payload,cert)
    (HERE/"approved-ranking.json").write_bytes(payload);(HERE/"approved-release.json").write_bytes(encode(cert))
    print("R4 DERIVED RELEASE VALIDATED",len(rows),sum(r["percentile"] is not None for r in rows),cert["data_sha256"])
if __name__=="__main__":
    os.umask(0o077);w=Path(sys.argv[2]).resolve();assert ROOT not in w.parents and ROOT!=w
    (download if sys.argv[1]=="download" else export)(w)
