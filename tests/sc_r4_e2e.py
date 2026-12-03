#!/usr/bin/env python3
"""Real offline closure, proof gates and Pages redirect in disposable Git worktree."""
import copy, json, subprocess, sys, tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT/"scripts"),str(ROOT/"research/fdg2027/sl02-release")]
import sc_r4_preseason as p
import af_season_freeze as sc
from overlay import approved,native,verify_global_headers

def write(root,rel,d):
    (root/rel).write_text(json.dumps(d,ensure_ascii=False)+"\n")
def commit(root,*paths):
    subprocess.run(["git","-C",str(root),"add",*paths],check=True)
    subprocess.run(["git","-C",str(root),"-c","user.name=SC-R4 test","-c","user.email=test@example.invalid","commit","-m","SC-R4 synthetic local proof"],check=True,stdout=subprocess.DEVNULL)
def close(root):
    files=("resultados.json","jogos.json","tabela.json","dados-br/calendario-completo.json")
    r,g,t,c=[sc.read(root,x) for x in files]
    assert len(r["resultados"])==370 and len(g["jogos"])==10
    clubs={x["time"]:x for x in t["tabela"]}
    for item in g["jogos"]:
        f=copy.deepcopy(item);f.update(estado="post",concluido=True,adiado=False,placar_mandante=0,placar_visitante=0)
        r["resultados"].append(f)
        next(x for x in c["jogos"] if sc.key(x)==sc.key(f)).update(estado="post",concluido=True)
        for name in sc.key(f)[1:]:
            z=clubs[name];z["jogos"]+=1;z["empates"]+=1;z["pontos"]+=1
    g["jogos"]=[];g["total_jogos"]=0;r["total_resultados"]=380
    t["tabela"]=sorted(clubs.values(),key=lambda x:(x["pontos"],x["vitorias"],x["sg"],x["gp"]),reverse=True)
    for i,z in enumerate(t["tabela"],1):z["pos"]=i
    for rel,d in zip(files,(r,g,t,c)):write(root,rel,d)
    return r,t,files
def run(root,site):
    pins=sc.verify(root)["sha256"]
    site.mkdir()
    (site/"dados-br").mkdir()
    (site/"dados-br/probabilidades-brasileirao.json").write_bytes((root/"dados-br/probabilidades-brasileirao.json").read_bytes())
    (site/"index.html").write_text(native((root/"index.html").read_text(),"index.html"))
    (site/"estatisticas.html").write_text(approved((root/"estatisticas.html").read_text(),site))
    initial=p.stage(site,root)
    assert initial["display_default"]==2026 and initial["state"]=="WAITING_FINAL"
    assert p.ROOT_REDIRECT in (site/"index.html").read_text()
    assert p.verify(site,root)==initial
    assert verify_global_headers(site)["pages"]==5
    r,t,paths=close(root)
    waiting=p.stage(site,root)
    assert waiting["state"]=="FACTS_RECONCILED_PENDING_CBF" and waiting["display_default"]==2026
    proof={"schema":1,"season":2026,"source":sc.CBF_URL,"verified_at":"2026-12-03T03:00:00+00:00","factual_revision":sc.factual_revision(r,t),"standings":sc.standings_projection(t),"discipline_schema":1,"discipline":[{"time":x["time"],"jogos":38,"ca":0,"cv":0} for x in sc.standings_projection(t)]}
    write(root,sc.OFFICIAL_PROOF,proof)
    try:p.build(root)
    except ValueError as e:assert "not committed" in str(e)
    else:raise AssertionError("uncommitted official proof accepted")
    commit(root,*paths,sc.OFFICIAL_PROOF)
    final=p.stage(site,root)
    assert final["display_default"]==2027 and final["state"]=="PRESEASON_READY"
    assert final["administrative_proof"] is None and final["administrative_state"]=="AWAITING_OFFICIAL_2027_HOMOLOGATION"
    assert all(v["confirmados_esportivamente"]==20 for v in final["divisions"].values())
    assert p.GATED_REDIRECT in (site/"index.html").read_text()
    assert p.verify(site,root)==final
    assert p.certify_public(site,root,fetch=lambda rel:(site/rel).read_bytes())==final
    admin={"schema":1,"season":2027,"factual_revision":proof["factual_revision"],"verified_at":"2026-12-03T03:00:00+00:00","sources":[sc.CBF_URL],"pending_decisions":["synthetic pending"],"divisions":{k:[c["id"] for c in v["clubes"]] for k,v in final["divisions"].items()}}
    write(root,p.ADMIN,admin);commit(root,p.ADMIN)
    blocked=p.stage(site,root)
    assert blocked["state"]=="BLOCKED_ADMINISTRATIVE_DOCUMENT" and blocked["display_default"]==2026
    assert p.ROOT_REDIRECT in (site/"index.html").read_text()
    admin["pending_decisions"]=[];write(root,p.ADMIN,admin);commit(root,p.ADMIN)
    official=p.stage(site,root)
    assert official["display_default"]==2027 and official["administrative_state"]=="DOCUMENTED"
    assert all(c["confirmacao_administrativa"]=="DOCUMENTADA" for v in official["divisions"].values() for c in v["clubes"])
    assert official["calendar"] is None
    ids=admin["divisions"]["A"]
    calendar={"schema":1,"season":2027,"source":sc.CBF_URL,"composition_sha256":official["administrative_proof"]["sha256"],"fixtures":[{"division":"A","home":ids[0],"away":ids[1],"round":1,"kickoff":"2027-03-01T19:00:00-03:00"}]}
    write(root,p.CALENDAR,calendar);commit(root,p.CALENDAR)
    documented=p.stage(site,root)
    assert documented["calendar_state"]=="OFFICIAL_DOCUMENTED"
    assert "2027-03-01T19:00:00-03:00" in (site/p.ROUTE/"serie-a/index.html").read_text()
    assert not documented["forecast_activation"] and not documented["sporting_activation"]
    assert p.verify(site,root)==documented
    assert sc.verify(root)["sha256"]==pins
    print("SC-R4 E2E PASS: pre-FINAL, 380 no CBF, uncommitted proof rejected, 40/40, default transition, administrative block and recovery, official calendar, 8 pins")
if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        root=Path(tmp)/"checkout";site=Path(tmp)/"site"
        subprocess.run(["git","worktree","add","--detach",str(root),"HEAD"],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
        # Restore only sporting inputs from the verified 370/10 snapshot in this disposable worktree.
        subprocess.run(["git","restore","--source=61fbce41c91652e3e0d5dde4c4709fe551d8542c","--worktree","--","dados-br","tabela.json","resultados.json","jogos.json","espn_eventos.json"],cwd=root,check=True)
        try:run(root,site)
        finally:subprocess.run(["git","worktree","remove","--force",str(root)],cwd=ROOT,check=True)
