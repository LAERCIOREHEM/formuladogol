#!/usr/bin/env python3
"""Real SC-R2 end-to-end on a disposable detached worktree; synthetic factual scores only.
No network, no forecast generation, no remote writes, no real notification delivery.
"""
import copy
import csv
import io
import json
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
sys.path.insert(0,str(ROOT/"scripts"))
import af_season_freeze as sc
import sc_r2_publish as p
from sc_r1_confirm_closure import parse_standings
from auditar_historico_placares_af import audit, OUTPUT
from gerar_resultados_af_e3 import project, DESTINATION
from gerar_acuracia_placares_e4 import build as e4_build
from editorial_delivery import deliver, validate, find

def write(root,name,doc):
    path=root/name;path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(doc,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf-8")

def synthetic_cbf(table):
    fields=("pontos","jogos","vitorias","empates","derrotas","gp","gc","sg")
    header="<tr>"+"".join("<th>"+x+"</th>" for x in ("Classificação","PTS Pontos","J Jogos","V Vitórias","E Empates","D Derrotas","GP Gols Prós","GC Gols Contras","SG Saldos de Gols","CA"))+"</tr>"
    return "<table>"+header+"".join("<tr><td>"+str(x["pos"])+" | 0 | "+x["time"]+" | "+x["time"]+"</td>"+"".join("<td>"+str(x[k])+"</td>" for k in fields)+"<td>0</td></tr>" for x in sc.standings_projection(table))+"</table>"

def close(root):
    r,g,t,c=[sc.read(root,x) for x in ("resultados.json","jogos.json","tabela.json","dados-br/calendario-completo.json")]
    assert len(r["resultados"])==370 and len(g["jogos"])==10,"fixture must be the pre-R38 snapshot"
    clubs={x["time"]:x for x in t["tabela"]}
    for item in g["jogos"]:
        f=copy.deepcopy(item)
        f.update(estado="post",concluido=True,adiado=False,placar_mandante=0,placar_visitante=0,finalizado_em="2026-12-02T23:25:00-03:00")
        r["resultados"].append(f)
        cal=next(x for x in c["jogos"] if sc.key(x)==sc.key(f))
        cal.update(estado="post",concluido=True)
        for club in sc.key(f)[1:]:
            row=clubs[club];row["jogos"]+=1;row["empates"]+=1;row["pontos"]+=1
    g["jogos"]=[];g["total_jogos"]=0;r["total_resultados"]=380
    t["tabela"]=sorted(clubs.values(),key=lambda x:(x["pontos"],x["vitorias"],x["sg"],x["gp"]),reverse=True)
    for i,row in enumerate(t["tabela"],1):row["pos"]=i
    for n,d in zip(("resultados.json","jogos.json","tabela.json","dados-br/calendario-completo.json"),(r,g,t,c)):write(root,n,d)
    return r,t

class MemoryLedger:
    def __init__(self):
        self.doc={"schema_version":2,"notificacoes":[],"reservas":[],"total_notificacoes":0};self.revision=0
    def read(self):return copy.deepcopy(self.doc),str(self.revision)
    def write(self,doc,sha):
        assert sha==str(self.revision);self.doc=copy.deepcopy(validate(doc));self.revision+=1

class SMTPFake:
    def __init__(self,receipts):self.receipts=receipts
    def send_message(self,msg):self.receipts.append(msg["Message-ID"]);return {}
    def quit(self):pass
    def close(self):pass

def run(root,site):
    before=sc.verify(root)["sha256"]
    (site/"analises").mkdir(parents=True)
    for n in ("acuracia.html","analises/index.html"):(site/n).write_text("<html><body><main>Original</main></body></html>",encoding="utf8")
    (site/"sitemap.xml").write_text('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"><url><loc>https://formuladogol.com.br/</loc></url></urlset>')
    assert p.stage(site,root) is None
    r,t=close(root)
    assert sc.inspect(root)["state"]=="FACTS_RECONCILED_PENDING_CBF"
    assert p.stage(site,root) is None
    official=parse_standings(synthetic_cbf(t))
    assert official==sc.standings_projection(t) and all(x["jogos"]==38 for x in official)
    proof={"schema":1,"season":2026,"source":sc.CBF_URL,"verified_at":"2026-12-03T03:00:00+00:00",
           "factual_revision":sc.factual_revision(r,t),"standings":official,"discipline_schema":1,"discipline":[{"time":x["time"],"jogos":38,"ca":0,"cv":0} for x in official]}
    write(root,sc.OFFICIAL_PROOF,{**proof,"factual_revision":"invalid"})
    assert p.stage(site,root) is None
    write(root,sc.OFFICIAL_PROOF,proof)
    assert sc.inspect(root)["official_closure_certified"]
    # E1/E3/E4 deliberately stale (370): run the actual unmocked factual branch.
    first=p.stage(site,root)
    assert first["status"]["scientific"]=="PENDING" and set(first["files"])=={p.R38,p.RETRO}
    assert p.stage(site,root)==first
    # Missing complement/ranking files: facts must still stage, no mocked final_pages.
    saved={}
    for rel in ("dados-br/auditoria-reconciliacao-publicos.json","dados-br/ranking-desempenho.json"):
        path=root/rel;saved[path]=path.read_bytes();path.unlink()
    try:
        partial=p.stage(site,root)
        assert partial["status"]["supplements"]==partial["status"]["rankings"]=="PENDING"
        assert set(partial["files"])=={p.R38,p.RETRO}
    finally:
        for path,raw in saved.items():path.write_bytes(raw)
    # Recover existing documented predictions from the original Git history, never generate.
    e1=audit(root);assert e1["resumo"]["total_resultados_unicos"]==380
    assert e1["resumo"]["partidas_sem_previsao_nao_foram_reconstituidas"]
    assert sum(x["situacao"]=="comprovado" and x["rodada"]==38 for x in e1["jogos"])==10
    assert e1["resumo"]["jogos_com_placar_prejogo_comprovado"]>=198
    write(root,OUTPUT,e1)
    raw=(root/OUTPUT).read_bytes();e3=project(json.loads(raw),raw);write(root,DESTINATION,e3)
    write(root,p.E4,e4_build(root))
    full=p.stage(site,root)
    assert full["status"]["scientific"]=="CERTIFIED_COHORT" and set(full["files"])==p.OWNED-{p.MANIFEST}
    assert p.stage(site,root)==full
    assert p.certify_public(site,lambda n:(site/"analises"/n).read_bytes())==full
    metrics=json.loads((site/"analises"/p.JSON).read_bytes())
    assert metrics["coverage"]["factual_finals"]==380 and metrics["coverage"]["documented_predictions"]==e1["resumo"]["jogos_com_placar_prejogo_comprovado"]
    assert sum(int(x["n"]) for x in csv.DictReader(io.StringIO((site/"analises"/p.CSV).read_text())))==metrics["coverage"]["documented_predictions"]
    urls={x.text for x in ET.parse(site/"sitemap.xml").getroot().iter("{"+p.NS+"}loc")}
    assert all(p.SITE+"/analises/"+n in urls for n in p.NAMES)
    for n in p.NAMES:
        content=(site/"analises"/n).read_text()
        assert 'data-sc-r2-factual-revision="'+proof["factual_revision"]+'"' in content
        assert "noindex,nofollow" not in content
        assert 'rel="canonical" href="'+p.SITE+"/analises/"+n+'"' in content
    for n in ("acuracia.html","analises/index.html"):assert (site/n).read_text().count(p.LINK_ID)==1
    # Real editorial_delivery.deliver and CAS reservation/completion, with memory store and fake SMTP.
    ledger=MemoryLedger();receipts=[]
    env={"SMTP_USER":"test@example.invalid","EMAIL_DESTINO":"test@example.invalid","GITHUB_RUN_ID":"synthetic"}
    for item in full["artigos"]:
        assert deliver(item,ledger,env,confirm=lambda a,r:False,connect=lambda e:SMTPFake(receipts))=="not_public"
        assert deliver(item,ledger,env,confirm=lambda a,r:p.digest((site/"analises"/a["slug"]).read_bytes())==a["sha256"],connect=lambda e:SMTPFake(receipts))=="sent"
        assert deliver(item,ledger,env,confirm=lambda a,r:True,connect=lambda e:SMTPFake(receipts))=="sent"
    assert len(receipts)==len(set(receipts))==3 and ledger.doc["total_notificacoes"]==3
    assert not ledger.doc["reservas"]
    assert sc.verify(root)["sha256"]==before
    print("SC-R2 E2E PASS: 380 synthetic FINAL; actual CBF parser; real E1/E3/E4 recovery; factual-only and full bundle; SEO, CSV/JSON, three simulated SMTP deliveries, repeat suppressed; eight hashes unchanged.")
    print("Synthetic cohort:",metrics["coverage"])

if __name__=="__main__":
    with tempfile.TemporaryDirectory(prefix="sc-r2-e2e-") as d:
        base=Path(d);root=base/"checkout";site=base/"site"
        subprocess.run(["git","worktree","add","--detach",str(root),"HEAD"],cwd=ROOT,check=True,stdout=subprocess.DEVNULL)
        # Restore only sporting inputs from the verified 370/10 snapshot in this disposable worktree.
        subprocess.run(["git","restore","--source=61fbce41c91652e3e0d5dde4c4709fe551d8542c","--worktree","--","dados-br","tabela.json","resultados.json","jogos.json","espn_eventos.json"],cwd=root,check=True)
        try:run(root,site)
        finally:subprocess.run(["git","worktree","remove","--force",str(root)],cwd=ROOT,check=True)
