"""HF1 visual publication exception; never pause live monitoring.

The exception is limited to the exact reviewed HF1 path set, with season and
release mode unchanged. Mixed/data/worker/model changes fail closed. Before
upload, verify the package contains every already-public final score and is
not behind the current main sporting inputs. No external sports API or writes.
"""
import argparse,json,subprocess
from datetime import datetime
from pathlib import Path
from urllib.request import Request,urlopen
ROOT=Path(__file__).resolve().parent
HOST="https://formuladogol.com.br"
PREFIX="research/fdg2027/sl02-release/"
MODE=PREFIX+"release-mode.json"
VISUAL={PREFIX+x for x in ("app.js","design.css","shell.css","shell.js","overlay.py")}
ALLOWED=VISUAL|{PREFIX+x for x in ("HF1.md","HF2.md","R1.md","UX-HF1.md","UX-HF2.md","UX-HF3.md","AFP-R2.md","test_afp_real_browser.py","test_afp_public_browser.py","release.py","qa.py","public_browser.py","visual_guard.py")}|{".github/workflows/deploy.yml",".github/workflows/fdg2027-sl02-release.yml"}
# R5: limited derived-only frontend changes; existing anti-regression remains mandatory.
ALLOWED|={PREFIX+x for x in ("afp_r5_public.py","afp_r5_export.py","afp-r5-squad.json","afp_public.py","AFP-R5.md")}|{".github/workflows/fdg-afp-r5.yml"}
ALLOWED|={PREFIX+x for x in ('test_ux_r6.py','UX-R6.md')}
ALLOWED|={PREFIX+x for x in ("test_live_r2_browser.py","LIVE-R2.md","test_live_r2_publication.py","probe_live_r2.py")}|{"docs/implementation-contracts/FDG-LIVE-R2.json"}
ALLOWED|={PREFIX+x for x in ("afp_r6_public.py","test_afp_real_browser.py")}|{".github/workflows/fdg-afp-r6.yml",".github/workflows/atualizar-brasileirao.yml","docs/implementation-contracts/FDG-AFP-R6.json"}|{"research/fdg2027/afp-r6/"+x for x in ("pipeline.py","quota.py","ledger.py","runtime.py","test_hf1.py","approved-snapshot.json")}
# Exact, already browser-certified R4 release. No generic research path exception.
R4_BASE="f44954f131aca0ddf35fba275a028980c4fe8aea"
R4_MERGE="025104f061cb449851b19d4a8c1a6afc8348e5c5"
R4_PREFIX="research/fdg2027/afp-r4-final/"
R4_FILES={PREFIX+x for x in ("afp_public.py","afp_r4_public.py","app.js","design.css","overlay.py","public_browser.py","test_afp_real_browser.py")}|{R4_PREFIX+x for x in ("README.md","approved-ranking.json","approved-release.json","export.py")}|{".github/workflows/fdg-afp-r4-final.yml",".github/workflows/fdg2027-sl02-release.yml"}
R4_REPAIR={PREFIX+"visual_guard.py",".github/workflows/deploy.yml"}
def git(*args):return subprocess.check_output(["git",*args],text=True).strip()
def is_visual(paths,before,after):
    return bool(paths&VISUAL) and paths<=ALLOWED and before==after=={"schema":1,"mode":"sl02","season":2026}
def r4_path_contract(release_paths,repair_paths,before,after):
    return release_paths==R4_FILES and bool(repair_paths) and repair_paths<=R4_REPAIR and before==after=={"schema":1,"mode":"sl02","season":2026}
def r4_recovery(before,after):
    # A retry is eligible only for the exact merged release and its narrowly
    # scoped guard repair. Any additional frontend/data/model change fails closed.
    if before!=R4_MERGE or not after:return False
    try:
        old=json.loads(git("show",R4_BASE+":"+MODE));new=json.loads(git("show",after+":"+MODE))
        release=set(git("diff","--name-only",R4_BASE,R4_MERGE).splitlines())
        repair=set(git("diff","--name-only",R4_MERGE,after).splitlines())
        if not r4_path_contract(release,repair,old,new):return False
        if git("rev-parse",after)!=git("rev-parse","HEAD"):return False
        from afp_r4_public import r4_payload
        return r4_payload() is not None
    except (ValueError,AssertionError,OSError,ImportError,subprocess.CalledProcessError):return False
# Exact INT-R1 release already certified in PR95 (18/18, including browser).
# Only its first public publication may use the established visual-only path.
# No change to the general schedule guard or permission to ignore other fixtures.
R6_PUBLIC_BASE="72cfd3ae91eeb121581846cfa2fb6d6149b4a0bb"
R6_MERGE="448813063eb1c6f5bd8168164717361a5a7a8f11"
R6_SNAPSHOT="research/fdg2027/afp-r6/approved-snapshot.json"
R6_BLOB="6029e33459f1380c82aaeb854834abc61bcca085"
R6_REPAIR={R6_SNAPSHOT,PREFIX+"visual_guard.py",".github/workflows/deploy.yml","docs/CURRENT_STATE.md","docs/SESSION_HANDOFF.md","docs/CHANGELOG.md","docs/DECISIONS.md","dados-br/auditoria-publicos-identidade.json","dados-br/auditoria-publicos.json","dados-br/estado-publicos-ia.json"}
def r6_path_contract(paths,before,after):
    return R6_SNAPSHOT in paths and paths<=R6_REPAIR and before==after=={"schema":1,"mode":"sl02","season":2026}
def r6_recovery(after):
    try:
        # Use actually deployed source, not event.before (which can be an
        # unpublished data commit). The reviewed release is pinned exactly.
        before=read_public("/dados-br/status-deploy.json")["source_commit"]
        if before!=R6_PUBLIC_BASE:return False
        if git("rev-parse",after)!=git("rev-parse","HEAD"):return False
        if git("rev-parse",R6_MERGE+"^1")!=before:return False
        subprocess.run(["git","merge-base","--is-ancestor",R6_MERGE,after],check=True)
        old=json.loads(git("show",before+":"+MODE));new=json.loads(git("show",after+":"+MODE))
        paths=set(git("diff","--name-only",R6_MERGE,after).splitlines())
        if not r6_path_contract(paths,old,new):return False
        if git("rev-parse",after+":"+R6_SNAPSHOT)!=R6_BLOB:return False
        from afp_r6_public import payload
        raw=payload()
        if not raw:return False
        d=json.loads(raw);local=json.loads(Path("resultados.json").read_text())
        assert d["official_finals"]=={k:list(v) for k,v in final_scores(local).items()}
        assert len(d["official_finals"])==380
        assert d["seasons"]["2026"]["coverage"]=={"catalogued":380,"detailed":352}
        assert len(d["seasons"]["2026"]["rows"])==752 and len(d["squad"]["rows"])==20
        af=json.loads(Path("dados-br/af-core-manifest.json").read_text())
        assert af["forecast_state"]=="FROZEN" and (af["forecast_concluded"],af["forecast_remaining"])==(370,10)
        assert af["forecast_revision"]=="220baab945c65b13c18d68dfa91a3d2ffddee1ee57acff4eb94cf02842cc158f"
        # Exact approved candidate, not a new sporting release. The mandatory
        # existing preupload anti-regression and public browser checks follow.
        return True
    except (AssertionError,ValueError,KeyError,TypeError,OSError,ImportError,subprocess.CalledProcessError):return False
def classify(before,after):
    if not before or not after:return False
    try:
        a=json.loads(git("show",before+":"+MODE));b=json.loads(git("show",after+":"+MODE))
        paths=set(git("diff","--name-only",before,after).splitlines())
        return is_visual(paths,a,b)
    except (ValueError,subprocess.CalledProcessError):return False
def final_scores(doc):
    rows=doc["resultados"]
    result={str(x["event_id"]):(x["placar_mandante"],x["placar_visitante"]) for x in rows}
    assert len(rows)==len(result),"Duplicate FINAL ID"
    assert all(all(isinstance(n,int) and n>=0 for n in v) for v in result.values()),"Invalid FINAL score"
    return result
def verify_data(public,local,public_af,local_af):
    old,new=final_scores(public),final_scores(local)
    assert all(k in new and new[k]==v for k,v in old.items()),"Visual deploy would remove or change an already-published FINAL"
    assert len(new)==local_af["concluidos"] and len(old)==public_af["concluidos"]
    assert local_af["concluidos"]+local_af["restantes"]==380
    assert datetime.fromisoformat(local_af["calculado_em"])>=datetime.fromisoformat(public_af["calculado_em"]),"AF snapshot older than public"
    return len(new)
def read_public(path):
    req=Request(HOST+path+"?hf1_visual_guard=1",headers={"Cache-Control":"no-cache","User-Agent":"FDG-HF1-VisualGuard/1.0"})
    with urlopen(req,timeout=20) as r:return json.load(r)
def preupload(site):
    # The normal Pages workflow serializes all publications. If the sporting
    # source changes while this visual package builds, fail closed; the normal
    # queued data-triggered deploy will assemble the latest main.
    subprocess.run(["git","fetch","--no-tags","origin","main"],check=True)
    changed=git("diff","--name-only","HEAD","FETCH_HEAD","--","jogos.json","resultados.json","tabela.json","espn_eventos.json","transmissoes.json","dados-br","analises")
    assert not changed,"New sporting source while building; use queued current-main deploy: "+changed[:500]
    local=lambda p:json.loads((site/p).read_text(encoding="utf-8"))
    n=verify_data(read_public("/resultados.json"),local("resultados.json"),read_public("/dados-br/af-core-manifest.json"),local("dados-br/af-core-manifest.json"))
    print("HF1 VISUAL GUARD PASS:",n,"FINALs retained; current-main source verified; monitoring unchanged",flush=True)
def selftest():
    mode={"schema":1,"mode":"sl02","season":2026}
    assert r4_path_contract(R4_FILES,R4_REPAIR,mode,mode)
    assert not r4_path_contract(R4_FILES|{"resultados.json"},R4_REPAIR,mode,mode)
    assert not r4_path_contract(R4_FILES,R4_REPAIR|{PREFIX+"app.js"},mode,mode)
    assert not r4_path_contract(R4_FILES,R4_REPAIR,mode,dict(mode,season=2027))
    assert not r4_path_contract(R4_FILES,set(),mode,mode)
    assert not r4_recovery("unapproved","unapproved")
    assert r6_path_contract({R6_SNAPSHOT,PREFIX+"visual_guard.py"},mode,mode)
    assert not r6_path_contract({R6_SNAPSHOT,"resultados.json"},mode,mode)
    assert not r6_path_contract({R6_SNAPSHOT,PREFIX+"app.js"},mode,mode)
    assert not r6_path_contract({R6_SNAPSHOT},mode,dict(mode,season=2027))
    assert not r6_path_contract({PREFIX+"visual_guard.py"},mode,mode)
    paths={PREFIX+"app.js",PREFIX+"visual_guard.py",".github/workflows/deploy.yml"}
    assert is_visual(paths,mode,mode)
    assert is_visual(paths|{PREFIX+"afp-r5-squad.json",PREFIX+"afp_r5_public.py"},mode,mode)
    assert not is_visual(paths|{PREFIX+"afp-r5-squad.json","dados-br/ranking-desempenho.json"},mode,mode)
    assert is_visual(paths|{PREFIX+"R1.md",PREFIX+"public_browser.py",PREFIX+"qa.py",".github/workflows/fdg2027-sl02-release.yml"},mode,mode)
    for x in ("resultados.json","dados-br/probabilidades-brasileirao.json","cloudflare/push-worker/src/index.js",MODE,"sw.js"):
        assert not is_visual(paths|{x},mode,mode)
    assert not is_visual(paths,dict(mode,mode="legacy"),mode)
    assert not is_visual({".github/workflows/deploy.yml"},mode,mode)
    def results(n):return {"resultados":[{"event_id":str(i),"placar_mandante":1,"placar_visitante":0} for i in range(n)]}
    def af(n):return {"concluidos":n,"restantes":380-n,"calculado_em":"2026-11-26T18:00:00-03:00"}
    assert verify_data(results(2),results(3),af(2),af(3))==3
    for new in (results(1),{"resultados":[{"event_id":"0","placar_mandante":0,"placar_visitante":0},results(2)["resultados"][1]]}):
        try:verify_data(results(2),new,af(2),af(len(new["resultados"])))
        except AssertionError:pass
        else:raise AssertionError("Sporting regression was accepted")
    print("HF1 VISUAL GUARD FIXTURES PASS: allowlist, mixed changes, season, activation, missing/altered FINAL")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("action",choices=("classify","r4-recovery","r6-recovery","preupload","self-test"));p.add_argument("--before",default="");p.add_argument("--after",default="");p.add_argument("--site-root",type=Path)
    a=p.parse_args()
    if a.action=="classify":print("true" if classify(a.before,a.after) else "false")
    elif a.action=="r4-recovery":print("true" if r4_recovery(a.before,a.after) else "false")
    elif a.action=="r6-recovery":print("true" if r6_recovery(a.after) else "false")
    elif a.action=="self-test":selftest()
    else:preupload(a.site_root)
