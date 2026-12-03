#!/usr/bin/env python3
"""SC-R3 real isolated closure and corrected factual revision; no provider or remote writes."""
import copy,json,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"scripts"),str(ROOT/"tests"),str(ROOT)]
import af_season_freeze as sc
import sc_r2_publish as r2
import sc_r3_archive as a
from sc_r2_e2e import close,write,synthetic_cbf
from sc_r1_confirm_closure import parse_standings
def commit(root):
    subprocess.run(["git","-C",str(root),"add",*a.FACTS,sc.OFFICIAL_PROOF],check=True)
    subprocess.run(["git","-C",str(root),"-c","user.name=SC-R3 synthetic","-c","user.email=test@example.invalid","commit","-m","Synthetic CBF closure (local test only)"],check=True,stdout=subprocess.DEVNULL)
def proof(root,r,t):
    return {"schema":1,"season":2026,"source":sc.CBF_URL,"verified_at":"2026-12-03T03:00:00+00:00","factual_revision":sc.factual_revision(r,t),"standings":parse_standings(synthetic_cbf(t)),"discipline_schema":1,"discipline":[{"time":x["time"],"jogos":38,"ca":0,"cv":0} for x in sc.standings_projection(t)]}
def setup(root,site):
    (site/"analises").mkdir(parents=True)
    for n in ("acuracia.html","analises/index.html"):(site/n).write_text("<html><body><main>Original</main></body></html>",encoding="utf8")
    (site/"museu.html").write_bytes((root/"museu.html").read_bytes())
    (site/"sitemap.xml").write_text('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://formuladogol.com.br/museu.html</loc></url></urlset>')
def run(root,site):
    before=sc.verify(root)["sha256"];setup(root,site)
    d=a.stage(site,root);assert d["state"]=="WAITING_FINAL" and d["current_revision"] is None and not d["versions"]
    assert not (site/a.ROUTE/"revisoes").exists()
    assert a.stage(site,root)==d
    # Browser fixture: use actual museum HTML and archive output, not mocked stage.
    import shutil
    preview=site.parent/"preview";shutil.copytree(site,preview)
    r,t=close(root)
    d=a.stage(site,root);assert d["state"]=="FACTS_RECONCILED_PENDING_CBF" and d["current_revision"] is None
    p=proof(root,r,t);write(root,sc.OFFICIAL_PROOF,{**p,"factual_revision":"invalid"})
    assert a.stage(site,root)["current_revision"] is None
    write(root,sc.OFFICIAL_PROOF,p)
    try:a.stage(site,root)
    except ValueError as e:assert "not persisted" in str(e)
    else:raise AssertionError("uncommitted proof accepted")
    commit(root);r2.stage(site,root)
    first=a.stage(site,root);rev=first["current_revision"];assert rev and len(first["versions"])==1
    v=json.loads((site/a.ROUTE/"revisoes"/rev/"fatos.json").read_bytes())
    assert len(v["results_and_calendar"])==380 and len(v["campaign"])==38 and v["champion"]["pos"]==1
    assert first["artilharia"]["state"]=="PENDING" and first["sc_r2"]["state"]=="PENDING"
    assert len(first["forecast"]["files"])==8 and sum(x["public"] for x in first["forecast"]["files"].values())==6
    assert a.stage(site,root)==first
    original=(site/a.ROUTE/"revisoes"/rev/"fatos.json").read_bytes()
    path=site/a.ROUTE/"revisoes"/rev/"fatos.json";path.write_bytes(original+b" ")
    try:a.verify_local(site,root)
    except ValueError:pass
    else:raise AssertionError("tampered archive accepted")
    path.write_bytes(original)
    # Factual correction, same participants, points unchanged; standings re-sorted by official criteria.
    game=next(x for x in r["resultados"] if x["rodada"]==38)
    game["placar_mandante"]+=1;game["placar_visitante"]+=1
    for club in sc.key(game)[1:]:
        x=next(y for y in t["tabela"] if y["time"]==club);x["gp"]+=1;x["gc"]+=1
    t["tabela"].sort(key=lambda x:(x["pontos"],x["vitorias"],x["sg"],x["gp"]),reverse=True)
    for i,x in enumerate(t["tabela"],1):x["pos"]=i
    write(root,"resultados.json",r);write(root,"tabela.json",t)
    # Old historical revision remains accessible but not represented as the current closure.
    # SC-R2 files for the older revision must not be present in a fresh artifact.
    pending_site=site.parent/"pending";setup(root,pending_site)
    waiting=a.stage(pending_site,root);assert waiting["state"]=="FACTS_RECONCILED_PENDING_CBF" and waiting["current_revision"] is None and len(waiting["versions"])==1
    p2=proof(root,r,t);p2["verified_at"]="2026-12-04T03:00:00+00:00";write(root,sc.OFFICIAL_PROOF,p2);commit(root)
    r2.stage(site,root);second=a.stage(site,root)
    assert second["current_revision"]!=rev and len(second["versions"])==2 and path.read_bytes()==original
    assert a.stage(site,root)==second
    # Fresh build recovers both versions from Git, not previous Pages artifact.
    rebuilt=site.parent/"rebuilt";setup(root,rebuilt);r2.stage(rebuilt,root);assert a.stage(rebuilt,root)==second
    for rel,meta in second["revision_files"].items():assert (rebuilt/rel).read_bytes()==(site/rel).read_bytes()
    # Real scientific certificate: recover historical predictions from Git (no forecasting).
    from auditar_historico_placares_af import audit,OUTPUT
    from gerar_resultados_af_e3 import project,DESTINATION
    from gerar_acuracia_placares_e4 import build as e4_build
    e1=audit(root);write(root,OUTPUT,e1)
    raw=(root/OUTPUT).read_bytes();write(root,DESTINATION,project(json.loads(raw),raw))
    write(root,r2.E4,e4_build(root))
    full=r2.stage(rebuilt,root);assert full["status"]["scientific"]=="CERTIFIED_COHORT"
    certified=a.stage(rebuilt,root);assert certified["sc_r2"]["state"]=="CERTIFIED_COHORT"
    assert len(certified["sc_r2"]["files"])==6 and len(certified["versions"])==2
    # Exercise the unmodified production global-header gate on every generated closure page.
    import shutil
    from overlay import verify_global_headers
    header_site=site.parent/"header-proof";header_site.mkdir()
    for rel in [a.ROUTE+"/index.html",*[x for x in certified["revision_files"] if x.endswith(".html")],*[x for x in certified["sc_r2"]["files"] if x.endswith(".html")]]:
        target=header_site/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(rebuilt/rel,target)
    assert verify_global_headers(header_site)["pages"]==7
    print("SC-R3/SC-R2 shared masthead contract PASS (7 generated HTML pages)")
    # Real shell runtime for browser fixtures, with local original assets.
    for target_site in (preview,rebuilt):
        (target_site/"sl02").mkdir(exist_ok=True)
        for asset in ("shell.js","shell.css"):
            shutil.copyfile(root/"research/fdg2027/sl02-release"/asset,target_site/"sl02"/asset)
        (target_site/"img").mkdir(exist_ok=True)
        shutil.copyfile(root/"img/header-formula-do-gol-v2.png",target_site/"img/header-formula-do-gol-v2.png")
    assert (rebuilt/a.ROUTE/"revisoes"/rev/"fatos.json").read_bytes()==original
    # Stage and read-only public checker exercise exact archive, pins and core response using local bytes.
    for rel in a.PUBLIC_FORECAST:
        target=rebuilt/rel;target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes((root/rel).read_bytes())
    write(rebuilt,"dados-br/af-core-manifest.json",{"forecast_state":"FROZEN","forecast_revision":certified["forecast"]["revision"],"forecast_concluded":370,"forecast_remaining":10,"closure_state":"OFFICIALLY_RECONCILED","concluidos":380,"restantes":0})
    assert a.certify_public(rebuilt,root,fetch=lambda rel:(rebuilt/rel).read_bytes(),fetch_hash=lambda rel:a.sha((rebuilt/rel).read_bytes()))==certified
    assert sc.verify(root)["sha256"]==before
    print("SC-R3 FULL SCIENCE PASS: real E1/E3/E4, SC-R2 six certified artifacts linked; archive/public checker exact bytes.")
    print("SC-R3 PASS: real freeze, pre-final/380-without-CBF/invalid/uncommitted proof, 380+CBF synthetic, two immutable versions, correction pending, clean rebuild, all 8 pins, incomplete extras labeled.")
    return preview,rebuilt
if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser();p.add_argument("--output",type=Path);args=p.parse_args()
    with tempfile.TemporaryDirectory(prefix="sc-r3-") as d:
        root=Path(d)/"checkout";site=Path(d)/"site"
        subprocess.run(["git","worktree","add","--detach",str(root),"HEAD"],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
        # Restore only sporting inputs from the verified 370/10 snapshot in this disposable worktree.
        subprocess.run(["git","restore","--source=61fbce41c91652e3e0d5dde4c4709fe551d8542c","--worktree","--","dados-br","tabela.json","resultados.json","jogos.json","espn_eventos.json"],cwd=root,check=True)
        try:
            preview,final=run(root,site)
            if args.output:
                import shutil
                args.output.mkdir(parents=True,exist_ok=True)
                for n,src in (("preview",preview),("final",final)):
                    shutil.copytree(src,args.output/n,dirs_exist_ok=True,ignore=shutil.ignore_patterns("dados-br"))
        finally:subprocess.run(["git","worktree","remove","--force",str(root)],cwd=ROOT,check=True)
