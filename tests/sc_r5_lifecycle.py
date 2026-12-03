#!/usr/bin/env python3
"""Integrated actual SC-R2/3/4 staging; synthetic facts only in local worktree."""
import json, subprocess, sys, tempfile, argparse, functools, http.server, shutil, threading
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

def check_frontend(site,root,doc):
    # Actual generated route + manifest, not an artificial HTML stub.
    from playwright.sync_api import sync_playwright
    for rel in ("sl02/shell.js","sl02/shell.css"):
        target=site/rel;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(root/"research/fdg2027/sl02-release"/Path(rel).name,target)
    shutil.copytree(root/"research/fdg2027/sl02-release/crests",site/"sl02/crests",dirs_exist_ok=True)
    for rel in ("img/header-formula-do-gol-v2.png","manifest.webmanifest","js/br-pwa.js","css/br-pwa.css"):
        target=site/rel;target.parent.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(root/rel,target)
    handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(site))
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin="http://127.0.0.1:"+str(server.server_port)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            page=browser.new_page(viewport={"width":390,"height":844},service_workers="block")
            errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
            for rel in ("temporadas/2027/","temporadas/2027/serie-a/","temporadas/2027/serie-b/"):
                page.goto(origin+"/"+rel,wait_until="domcontentloaded")
                node=page.locator('[data-sc-r5-lifecycle][data-state="verified"]')
                node.wait_for(timeout=10000)
                assert str(doc["finals"])+"/380 FINAL" in node.inner_text()
                assert page.locator('link[rel="canonical"]').get_attribute("href")=="https://formuladogol.com.br/"+rel
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            page.route("**/season-lifecycle.json",lambda r:r.fulfill(status=503,body="unavailable"))
            page.reload(wait_until="domcontentloaded")
            page.locator('[data-sc-r5-lifecycle][data-state="unverified"]').wait_for(timeout=10000)
            assert not errors,errors
            browser.close()
    finally:server.shutdown()
    print("SC-R5 frontend PASS: actual manifest and routes; fail-closed observation on transport failure")

def run(root,base,with_browser=False):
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
    if with_browser:check_frontend(pre,root,doc)
    assert doc["readiness_2027"]["decision"]=="NO_GO"
    assert doc["readiness_2027"]["historical_chain"]["runs_pinned"]==12
    candidate=root/"research/fdg2027/e12/release-candidate.json"
    original=candidate.read_bytes()
    modified=json.loads(original);modified["activation_authorized"]=True
    candidate.write_text(json.dumps(modified))
    try:demand_failure(lambda:s.desired(root))
    finally:candidate.write_bytes(original)
    assert not s.recovery_needed(root,lambda _: (_ for _ in ()).throw(AssertionError("pre-FINAL fetch")))
    assert s.notify_recovery(root,lambda _: (_ for _ in ()).throw(AssertionError("pre-FINAL fetch")))=="waiting_final"
    r,t=close(root)
    _,pending=assemble("pending")
    assert pending["factual_state"]=="FACTS_RECONCILED_PENDING_CBF" and pending["display_default"]==2026
    write(root,freeze.OFFICIAL_PROOF,proof(root,r,t))
    demand_failure(lambda:s.desired(root))
    commit(root)
    final,doc=assemble("final")
    assert doc["official_reconciled"] and doc["finals"]==380 and doc["display_default"]==2027
    if with_browser:check_frontend(final,root,doc)
    assert doc["preseason"]["confirmed"]=={"A":20,"B":20} and doc["archive"]["current_revision"]
    assert not s.recovery_needed(root,lambda rel:(final/rel).read_bytes())
    assert s.recovery_needed(root,lambda rel:b"stale component" if rel==s.ARCHIVE else (final/rel).read_bytes())
    assert s.recovery_needed(root,lambda _:(pre/s.PATH).read_bytes())
    from sc_r2_e2e import MemoryLedger, SMTPFake
    ledger=MemoryLedger();receipts=[]
    env={"SMTP_USER":"synthetic@example.invalid","EMAIL_DESTINO":"synthetic@example.invalid","GITHUB_RUN_ID":"synthetic"}
    def fetch(rel):return (final/rel).read_bytes()
    def connect(_):return SMTPFake(receipts)
    assert s.notify_recovery(root,fetch,env,ledger,connect)=="sent"
    assert s.notify_recovery(root,fetch,env,ledger,connect)=="nothing_pending"
    assert len(receipts)==1 and ledger.doc["total_notificacoes"]==2
    assert s.notify_recovery(root,lambda rel:(pre/rel).read_bytes(),env,ledger,connect)=="publication_pending"
    assert len(receipts)==1
    print("SC-R5 outbox recovery PASS: real staged hashes, grouped SMTP simulation, no replay or stale send")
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
    policy=root/r4.PRESENTATION_POLICY
    old=policy.read_bytes()
    policy.write_text('{"schema":1,"mode":"hold_2026"}\n')
    demand_failure(lambda:s.desired(root))
    def commit_policy():
        subprocess.run(["git","add",r4.PRESENTATION_POLICY],cwd=root,check=True)
        subprocess.run(["git","-c","user.name=SC-R5","-c","user.email=synthetic@example.invalid","commit","-m","synthetic presentation policy"],cwd=root,check=True,stdout=subprocess.DEVNULL)
    commit_policy()
    _,held=assemble("held")
    assert held["display_default"]==2026 and held["official_reconciled"] and held["archive"]["current_revision"]==doc["archive"]["current_revision"]
    policy.write_bytes(old);commit_policy()
    _,recovered=assemble("recovered")
    assert recovered["display_default"]==2027 and recovered["factual_revision"]==doc["factual_revision"]
    assert freeze.verify(root)["sha256"]==pins
    print("SC-R5 INTEGRATED PASS: 370/380 gates, committed CBF, 40 identities, tamper, stale public and transient provider recovery, 8 immutable pins; no paid calls or notifications")

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--browser",action="store_true");args=parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="sc-r5-") as tmp:
        base=Path(tmp);root=base/"checkout"
        subprocess.run(["git","worktree","add","--detach",str(root),"HEAD"],cwd=ROOT,check=True)
        # Restore only sporting inputs from the verified 370/10 snapshot in this disposable worktree.
        subprocess.run(["git","restore","--source=61fbce41c91652e3e0d5dde4c4709fe551d8542c","--worktree","--","dados-br","tabela.json","resultados.json","jogos.json","espn_eventos.json"],cwd=root,check=True)
        try:run(root,base,args.browser)
        finally:subprocess.run(["git","worktree","remove","--force",str(root)],cwd=ROOT,check=True)
