#!/usr/bin/env python3
"""Integrated actual SC-R2/3/4 staging; synthetic facts only in local worktree."""
import json, subprocess, sys, tempfile
from pathlib import Path
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"scripts"),str(ROOT/"tests"),str(ROOT)]
import af_season_freeze as freeze
import sc_r2_publish as r2
import sc_r3_archive as r3
import sc_r4_preseason as r4
import sc_r5_lifecycle as s
import importlib.util
spec=importlib.util.spec_from_file_location("sc_r3_archive_test",ROOT/"tests/sc_r3_archive.py")
fixture=importlib.util.module_from_spec(spec)
spec.loader.exec_module(fixture)
setup,close,proof,commit,write=(fixture.setup,fixture.close,fixture.proof,fixture.commit,fixture.write)

def demand_failure(fn):
    try:
        fn()
    except (ValueError, OSError):
        return
    raise AssertionError("invalid state accepted")

def run(root,base):
    pins=freeze.verify(root)["sha256"]
    def assemble(name):
        site=base/name
        setup(root,site)
        (site/"index.html").write_text(r4.ROOT_REDIRECT)
        r2.stage(site,root);r3.stage(site,root);r4.stage(site,root)
        doc=s.stage(site,root)
        assert s.verify(site,root)==doc
        assert s.public(site,root,fetch=lambda rel:(site/rel).read_bytes())==doc
        assert s.stage(site,root)==doc
        return site,doc
    pre,doc=assemble("pre")
    assert doc["factual_state"]=="WAITING_FINAL" and doc["finals"]==370 and doc["display_default"]==2026
    assert doc["analytics"]["delivery_gate"]=="BLOCKED"
    assert doc["readiness_2027"]["decision"]=="NO_GO"
    candidate=root/"research/fdg2027/e12/release-candidate.json"
    original=candidate.read_bytes()
    modified=json.loads(original);modified["activation_authorized"]=True
    candidate.write_text(json.dumps(modified))
    try:demand_failure(lambda:s.desired(root))
    finally:candidate.write_bytes(original)
    assert not s.recovery_needed(root,lambda _: (_ for _ in ()).throw(AssertionError("pre-FINAL fetch")))
    r,t=close(root)
    _,pending=assemble("pending")
    assert pending["factual_state"]=="FACTS_RECONCILED_PENDING_CBF" and pending["display_default"]==2026
    write(root,freeze.OFFICIAL_PROOF,proof(root,r,t))
    demand_failure(lambda:s.desired(root))
    commit(root)
    final,doc=assemble("final")
    assert doc["official_reconciled"] and doc["finals"]==380 and doc["display_default"]==2027
    assert doc["preseason"]["confirmed"]=={"A":20,"B":20} and doc["archive"]["current_revision"]
    assert not s.recovery_needed(root,lambda _:(final/s.PATH).read_bytes())
    assert s.recovery_needed(root,lambda _:(pre/s.PATH).read_bytes())
    def not_found(_):raise HTTPError("https://formuladogol.com.br/"+s.PATH,404,"Not found",None,None)
    assert s.recovery_needed(root,not_found)
    def unavailable(_):raise HTTPError("https://formuladogol.com.br/"+s.PATH,503,"Unavailable",None,None)
    demand_failure(lambda:s.recovery_needed(root,unavailable))
    def identity_error(_):raise ValueError("unexpected redirect")
    demand_failure(lambda:s.recovery_needed(root,identity_error))
    target=final/s.PATH;raw=target.read_bytes();target.write_bytes(raw+b" ")
    demand_failure(lambda:s.verify(final,root));target.write_bytes(raw)
    target=final/s.PRESEASON;raw=target.read_bytes();target.write_bytes(raw+b" ")
    demand_failure(lambda:s.verify(final,root));target.write_bytes(raw)
    demand_failure(lambda:s.public(final,root,fetch=lambda rel:b"stale" if rel==s.ARCHIVE else (final/rel).read_bytes()))
    assert freeze.verify(root)["sha256"]==pins
    print("SC-R5 INTEGRATED PASS: 370/380 gates, committed CBF, 40 identities, tamper, stale public and transient provider recovery, 8 immutable pins; no paid calls or notifications")

if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="sc-r5-") as tmp:
        base=Path(tmp);root=base/"checkout"
        subprocess.run(["git","worktree","add","--detach",str(root),"HEAD"],cwd=ROOT,check=True)
        try:run(root,base)
        finally:subprocess.run(["git","worktree","remove","--force",str(root)],cwd=ROOT,check=True)
