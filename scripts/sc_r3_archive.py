#!/usr/bin/env python3
"""SC-R3: offline archive of certified factual revisions, generated from Git.
No forecast generation, remote writes, provider requests, or raw private exports.
The only network action is read-only HTTP verification after Pages deployment.
"""
from __future__ import annotations
import argparse, hashlib, html, json, re, subprocess, time
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from af_season_freeze import ROOT, MARKER, OFFICIAL_PROOF, CBF_URL, inspect, factual_state, factual_revision, standings_projection, key, read
from sc_closure_shell import attach
from sc_hf2_discipline import proof_valid as discipline_proof_valid
SITE="https://formuladogol.com.br"
ROUTE="acervo/2026/serie-a"
NS="http://www.sitemaps.org/schemas/sitemap/0.9"
FACTS=("resultados.json","jogos.json","tabela.json","dados-br/calendario-completo.json")
PUBLIC_FORECAST={"dados-br/probabilidades-brasileirao.json","dados-br/probabilidades-jogos.json","dados-br/probabilidades-por-pontuacao.json","dados-br/auditoria-probabilidades.json","dados-br/historico-probabilidades.json","dados-br/marcos-af-previsao.json"}
SOURCES=("dados-br/ranking-desempenho.json","dados-br/auditoria-ranking-desempenho.json","dados-br/lideres-jogadores.json","dados-br/estatisticas-competicao.json","dados-br/auditoria-reconciliacao-publicos.json","research/fdg2027/afp-r4-final/approved-ranking.json","research/fdg2027/afp-r4-final/approved-release.json","research/fdg2027/sl02-release/afp-r5-squad.json","dados-br/historico-probabilidades-jogos.json","dados-br/historico-probabilidades-continentais.json")
R2="analises/sc-r2-2026-"
R2_NAMES={"r38.html","retrospectiva.html","auditoria.html","painel.html","metricas.csv","metricas.json"}
HEX=re.compile(r"^[0-9a-f]{64}$")
def encoded(obj):return (json.dumps(obj,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False)+"\n").encode()
def sha(raw):return hashlib.sha256(raw).hexdigest()
def esc(v):return html.escape(str(v),quote=True)
def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],stderr=subprocess.DEVNULL)
def git_file(root,commit,path):
    return git(root,"show",commit+":"+path)
def git_ref(root,commit,path):
    try:
        blob=git(root,"rev-parse",commit+":"+path).decode().strip()
        return {"commit":commit,"path":path,"git_blob":blob}
    except subprocess.CalledProcessError:return None
def project(results,calendar):
    agenda={key(x):x for x in calendar["jogos"]}
    out=[]
    for f in sorted(results["resultados"],key=key):
        r,a,b=key(f);cal=agenda[(r,a,b)]
        out.append({"rodada":r,"mandante":a,"visitante":b,"event_id":str(f["event_id"]),
                    "data_iso":str(cal.get("data_iso") or f.get("data_iso") or ""),
                    "estadio":str(cal.get("estadio") or ""),
                    "placar_mandante":f["placar_mandante"],"placar_visitante":f["placar_visitante"]})
    return out
def records(rows,table):
    goals=lambda x:x["placar_mandante"]+x["placar_visitante"]
    margin=lambda x:abs(x["placar_mandante"]-x["placar_visitante"])
    mg=max(map(goals,rows));mm=max(map(margin,rows))
    return {"gols":sum(map(goals,rows)),"maior_placar_total":{"gols":mg,"jogos":[x for x in rows if goals(x)==mg]},
            "maior_margem":{"gols":mm,"jogos":[x for x in rows if margin(x)==mm]},
            "melhor_ataque":[x["time"] for x in table if x["gp"]==max(t["gp"] for t in table)],
            "melhor_defesa":[x["time"] for x in table if x["gc"]==min(t["gc"] for t in table)]}
def proof_valid(proof,r,g,t,c):
    f=factual_state(r,g,t,c)
    return (f["concluded"]==380 and f["remaining"]==0 and proof.get("schema")==1 and proof.get("season")==2026
            and proof.get("source")==CBF_URL and proof.get("standings")==standings_projection(t)
            and proof.get("factual_revision")==factual_revision(r,t) and bool(proof.get("verified_at")) and discipline_proof_valid(proof))
def historical(root):
    """Rebuild previous certified factual versions from immutable Git objects, never current mutable files."""
    commits=git(root,"log","--first-parent","--reverse","--format=%H","HEAD","--",OFFICIAL_PROOF).decode().splitlines()
    versions={}
    for commit in commits:
        try:
            raw=git_file(root,commit,OFFICIAL_PROOF)
        except subprocess.CalledProcessError:continue # proof removal is not a certified revision
        proof=json.loads(raw)
        r,g,t,c=[json.loads(git_file(root,commit,p)) for p in FACTS]
        if not proof_valid(proof,r,g,t,c):
            print("::warning::SC-R3 historical proof not reconciled:",commit);continue
        rows=project(r,c);table=standings_projection(t)
        payload={"schema":1,"season":2026,"division":"BRA-A","state":"OFFICIALLY_RECONCILED",
                 "factual_revision":proof["factual_revision"],"official":{"source":CBF_URL,"verified_at":proof["verified_at"],"proof_sha256":sha(raw)},
                 "source_commit":commit,"sources":{p:{"sha256":sha(git_file(root,commit,p)),**git_ref(root,commit,p)} for p in (*FACTS,OFFICIAL_PROOF)},
                 "classification":table,"official_discipline":proof["discipline"],"results_and_calendar":rows,"champion":table[0],
                 "campaign":[x for x in rows if table[0]["time"] in (x["mandante"],x["visitante"])],
                 "records":records(rows,table)}
        payload["revision"]=sha(encoded(payload))
        versions[payload["revision"]]=payload
    return versions
def scorer(root,rows):
    """Only call a scorer ranking complete when the event ledger reconciles the total goals."""
    try:
        p=read(root,"dados-br/lideres-jogadores.json");c=p["completude"]["artilharia"];rs=p["artilharia"]
        n=c.get("jogos_lidos",0);own=c.get("gols_contra_ignorados");total=sum(x["placar_mandante"]+x["placar_visitante"] for x in rows)
        good=(p.get("temporada")==2026 and p.get("status")=="valido" and n==380 and c.get("total_jogos_declarado")==380
              and c.get("jogos_invalidos_ignorados")==0 and c.get("jogos_pendentes_detalhes")==0
              and c.get("eventos_locais_autoritativos") is True and p.get("preservado_de_execucao_anterior",{}).get("artilharia") is False
              and p.get("fonte_aceita",{}).get("artilharia")=="dados-br/jogos-detalhes.json"
              and rs and c.get("jogadores_publicados")==len(rs) and type(own) is int and own>=0
              and all(type(x.get("gols")) is int and x["gols"]>=0 and isinstance(x.get("nome"),str) and x["nome"] for x in rs)
              and sum(x["gols"] for x in rs)==c.get("total_eventos_contabilizados")==total-own)
        return {"state":"EVENT_LEDGER_RECONCILED" if good else "PENDING","coverage":n,"expected":380,"source_date":p.get("atualizado_em"),
                "leaders":[{k:x.get(k) for k in ("nome","time","gols","jogos")} for x in rs if x["gols"]==max(y["gols"] for y in rs)] if good else [],
                "note":"Estatística derivada de eventos validados, não título individual homologado pela CBF."}
    except (OSError,ValueError,KeyError,TypeError):return {"state":"PENDING","coverage":None,"expected":380,"leaders":[]}
def r2_links(site,current,forecast_revision=None):
    if not current:return {"state":"WAITING_FINAL","files":{}}
    path=site/(R2+"manifest.json")
    if not path.is_file():raise ValueError("SC-R3 requires staged SC-R2 official manifest")
    d=json.loads(path.read_bytes())
    if (d.get("season")!=2026 or d.get("state")!="OFFICIALLY_RECONCILED" or d.get("factual_revision")!=current["factual_revision"] or d.get("forecast_revision")!=forecast_revision
        or not {"sc-r2-2026-r38.html","sc-r2-2026-retrospectiva.html"}<=set(d["files"])):raise ValueError("SC-R3 SC-R2 revision mismatch")
    files={}
    for n,h in d["files"].items():
        if not n.startswith("sc-r2-2026-") or n.removeprefix("sc-r2-2026-") not in R2_NAMES or not HEX.fullmatch(h):raise ValueError("SC-R3 invalid SC-R2 file")
        rel="analises/"+n;raw=(site/rel).read_bytes()
        if sha(raw)!=h:raise ValueError("SC-R3 SC-R2 bytes mismatch")
        files[rel]={"sha256":h,"bytes":len(raw)}
    science=d["status"]["scientific"]
    if (science=="CERTIFIED_COHORT") != all(R2+x in files for x in ("auditoria.html","painel.html","metricas.csv","metricas.json")):raise ValueError("SC-R3 incomplete science bundle")
    return {"state":science,"status":d["status"],"manifest":"/"+R2+"manifest.json","manifest_sha256":sha(path.read_bytes()),"files":files,
            "note":"Referências para a edição SC-R2 publicada, não dados privados nem nova previsão."}
CSS="""*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#182b40;font:16px/1.55 system-ui,sans-serif}main{max-width:1120px;margin:auto;padding:24px 16px}header{border-bottom:3px solid #15776d;padding-bottom:16px}h1{font-size:clamp(26px,5vw,42px);line-height:1.15}h2{font-size:23px;margin-top:28px}a{color:#12655e;overflow-wrap:anywhere}nav{display:flex;flex-wrap:wrap;gap:16px}section,.scroll{background:#fff;border:1px solid #cbd5e1;border-radius:10px;padding:14px;margin:12px 0}.scroll{overflow:auto;max-width:100%}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:8px;border-bottom:1px solid #cbd5e1;white-space:nowrap}.notice{border-left:4px solid #b47b00;padding:12px}code{overflow-wrap:anywhere}ul{padding-left:20px} @media(prefers-color-scheme:dark){body{background:#101b2a;color:#e6eff8}section,.scroll{background:#17283b;border-color:#3a4a5b}a{color:#7ce1cf}td,th{border-color:#3a4a5b}}"""
def page(title,body,route,historical_page=False):
    robots='<meta name="robots" content="noindex,follow">' if historical_page else ""
    return attach('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>'+esc(title)+' | Fórmula do Gol</title><meta name="description" content="Acervo documental da Série A 2026, fatos e previsões preservadas.">'
            '<link rel="canonical" href="'+SITE+"/"+esc(route)+'">'+robots+'<style>'+CSS+'</style></head><body><main><header>'
            '<strong>FÓRMULA DO GOL · ACERVO</strong><h1>'+esc(title)+'</h1><nav><a href="/museu.html">Museu</a><a href="/'+ROUTE+'/">Acervo 2026</a><a href="/estatisticas.html?temporada=2026#stats/prob">Estatísticas de 2026</a><a href="/acuracia.html">Acurácia</a></nav></header>'+body+
            '<footer><p>Dados derivados dos resultados documentados. <a href="'+CBF_URL+'">Classificação oficial CBF</a>. Site independente; não redistribui dados privados ou bases brutas de terceiros.</p></footer></main></body></html>').encode()
def table(headers,rows):
    return '<div class="scroll" tabindex="0" role="region" aria-label="Tabela rolável"><table><thead><tr>'+''.join('<th scope="col">'+esc(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(x)+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def scores(rows):
    return table(("Rodada","Data","Mandante","Placar","Visitante","Estádio"),[(r["rodada"],r["data_iso"].replace("T"," "),r["mandante"],str(r["placar_mandante"])+" × "+str(r["placar_visitante"]),r["visitante"],r["estadio"]) for r in rows])
def version_page(v):
    c=v["champion"];t=v["classification"];rev=v["revision"];r=v["records"]
    body='<p class="notice">Revisão histórica oficialmente reconciliada em '+esc(v["official"]["verified_at"])+'. 380 FINAL · 20 clubes × 38 jogos. Pode ter sido sucedida por correção posterior; consulte o índice.</p>'
    body+='<section><h2>Campeão: '+esc(c["time"])+'</h2><p>'+str(c["pontos"])+' pontos · '+str(c["vitorias"])+' vitórias · '+str(c["empates"])+' empates · '+str(c["derrotas"])+' derrotas · '+str(c["gp"])+' gols pró · '+str(c["gc"])+' gols contra.</p><a href="fatos.json">Fatos e manifesto da revisão (JSON)</a></section>'
    cards={x["time"]:x for x in v["official_discipline"]}
    body+='<h2>Classificação oficial</h2>'+table(("Pos","Clube","P","J","V","E","D","GP","GC","SG","CA","CV"),[tuple(x[k] for k in ("pos","time","pontos","jogos","vitorias","empates","derrotas","gp","gc","sg"))+(cards[x["time"]]["ca"],cards[x["time"]]["cv"]) for x in t])
    body+='<p>CA/CV: totais oficiais CBF da revisão.</p>'
    body+='<h2>Campanha do campeão · 38 partidas</h2>'+scores(v["campaign"])
    body+='<h2>Recordes desta edição</h2><p>'+str(r["gols"])+' gols · melhor ataque: '+esc(", ".join(r["melhor_ataque"]))+' · melhor defesa: '+esc(", ".join(r["melhor_defesa"]))+'</p><h3>Jogos com mais gols (empates preservados)</h3>'+scores(r["maior_placar_total"]["jogos"])+'<h3>Maiores margens de vitória</h3>'+scores(r["maior_margem"]["jogos"])
    body+='<h2>Resultados e agenda histórica · 380 partidas</h2>'+scores(v["results_and_calendar"])
    body+='<h2>Proveniência</h2><p>Revisão factual SC-R1: <code>'+esc(v["factual_revision"])+'</code><br>Commit de origem: <code>'+esc(v["source_commit"])+'</code></p>'
    return page("Brasileirão 2026 — revisão histórica",body,ROUTE+"/revisoes/"+rev+"/",True)
def index_page(doc,versions,awards=False):
    body='<p class="notice" data-sc-r3-state="'+doc["state"]+'">'+("Encerramento oficial reconciliado." if doc["current_revision"] else "Acervo em preparação — campanha final aguarda os 380 resultados FINAL e a confirmação da CBF.")+'</p>'
    body+='<section><h2>Integridade da temporada</h2><p>'+str(doc["concluded"])+'/380 resultados FINAL. Previsão AF-Previsão 1.3 preservada na base 370/10; nenhum recálculo.</p><p><a href="manifest.json">Manifesto verificável SHA-256</a> · <a href="/dados-br/season-lifecycle.json">Ciclo da temporada</a> · <a href="/temporadas/2027/">Composição documental 2027</a></p></section>'
    if doc["current_revision"]:
        v=versions[doc["current_revision"]];c=v["champion"]
        body+='<section><h2>Campeão: '+esc(c["time"])+'</h2><p>'+str(c["pontos"])+' pontos · 38 jogos. <a href="revisoes/'+v["revision"]+'/">Classificação, campanha, recordes e todos os resultados</a>.</p>'
        s=doc["artilharia"];body+='<h3>Artilharia</h3>'
        if s["state"]=="EVENT_LEDGER_RECONCILED":body+=table(("Jogador","Clube","Gols"),[(x["nome"],x["time"],x["gols"]) for x in s["leaders"]])+'<p>'+esc(s["note"])+'</p>'
        else:body+='<p>Consolidação complementar pendente. Não se atribui artilharia definitiva sem cobertura conciliada.</p>'
        body+='</section><section><h2>Rankings, editoriais e auditoria</h2><p>AF-Player e AF-Squad R5 são experimentais/parciais; AF-Score conforme cobertura. Auditoria científica: '+esc(doc["sc_r2"]["state"])+'.</p><ul>'
        for rel in doc["sc_r2"]["files"]:
            body+='<li><a href="/'+esc(rel)+'">'+esc(rel.split("/")[-1].replace("sc-r2-2026-",""))+'</a></li>'
        body+='</ul></section>'
    if awards:
        body+='<section><h2>Os melhores do Brasileirão 2026</h2><p><a href="/analises/fdg-best-xi-2026.html">Troféu Fórmula do GOL — reportagem, seleção e metodologia</a></p></section>'
    body+='<section><h2>Revisões factuais preservadas</h2>'
    if not versions:body+='<p>Nenhuma revisão final publicada.</p>'
    else:
        body+='<ul>'+''.join('<li><a href="revisoes/'+rev+'/">'+esc(v["official"]["verified_at"])+' · '+esc(rev[:12])+'</a>'+(' — vigente' if rev==doc["current_revision"] else ' — histórica')+'</li>' for rev,v in reversed(list(versions.items())))+'</ul>'
    body+='</section><section><h2>Previsões imutáveis</h2><p>Oito arquivos protegidos por hash e referência Git; seis de acesso público na apresentação vigente. Arquivos internos não são exportados. As revisões factuais não alteram a previsão congelada.</p><p>Revisão <code>'+esc(doc["forecast"]["revision"])+'</code></p><p><a href="/acuracia.html">Acurácia e metodologia</a></p></section>'
    return page("Acervo histórico · Brasileirão Série A 2026",body,ROUTE+"/")
def museum(site,doc,current):
    path=site/"museu.html";s=path.read_text(encoding="utf-8")
    s=re.sub(r'<section\b[^>]*\bid="sc-r3-2026"[^>]*>.*?</section>',"",s,flags=re.S)
    section='<section class="panel" id="sc-r3-2026" data-sc-r3-state="'+doc["state"]+'"><div class="panel-inner"><div class="kicker">Acervo documental</div><h2>Brasileirão 2026</h2>'
    if current:
        c=current["champion"];section+='<p>Campeão confirmado na classificação final CBF: <strong>'+esc(c["time"])+'</strong> · '+str(c["pontos"])+' pontos em 38 jogos.</p><p><a href="/'+ROUTE+'/revisoes/'+current["revision"]+'/">Campanha, classificação e recordes</a></p>'
        scorers=doc["artilharia"]
        if scorers["state"]=="EVENT_LEDGER_RECONCILED":section+='<p>Artilharia documentada: '+esc("; ".join(x["nome"]+" ("+str(x["gols"])+" gols)" for x in scorers["leaders"]))+'.</p>'
        else:section+='<p>Artilharia final: consolidação complementar pendente.</p>'
    else:section+='<p>Campanha final em preparação: '+str(doc["concluded"])+'/380 resultados FINAL. Encerramento condicionado à confirmação oficial da CBF.</p>'
    section+='<p><a href="/'+ROUTE+'/">Acessar acervo histórico 2026 e manifesto</a></p></div></section>'
    if "</main>" not in s:raise ValueError("SC-R3 museum main missing")
    s=s.replace("</main>",section+"</main>",1).replace("1959–2025","1959–2026")
    path.write_text(s,encoding="utf-8")
def sitemap(site):
    p=site/"sitemap.xml";tree=ET.parse(p);root=tree.getroot()
    ET.register_namespace("",NS)
    url=SITE+"/"+ROUTE+"/"
    for node in list(root):
        loc=node.find("{"+NS+"}loc")
        if loc is not None and loc.text==url:root.remove(node)
    node=ET.SubElement(root,"{"+NS+"}url");ET.SubElement(node,"{"+NS+"}loc").text=url
    awards_url=SITE+"/analises/fdg-best-xi-2026.html"
    if (site/"analises/fdg-best-xi-2026.html").is_file():
        for item in list(root):
            loc=item.find("{"+NS+"}loc")
            if loc is not None and loc.text==awards_url:root.remove(item)
        item=ET.SubElement(root,"{"+NS+"}url");ET.SubElement(item,"{"+NS+"}loc").text=awards_url
    tree.write(p,encoding="utf-8",xml_declaration=True)
def stage(site,root=ROOT):
    state=inspect(root);freeze=read(root,MARKER);head=git(root,"rev-parse","HEAD").decode().strip()
    versions=historical(root);current=None
    if state["official_closure_certified"]:
        revision=factual_revision(read(root,"resultados.json"),read(root,"tabela.json"))
        proof_sha=sha((root/OFFICIAL_PROOF).read_bytes())
        current=next((v for v in reversed(list(versions.values())) if v["factual_revision"]==revision and v["official"]["proof_sha256"]==proof_sha),None)
        if current is None:raise ValueError("SC-R3 official proof not persisted in Git")
    # No current definitive files on the initial pre-final build. Older certified revisions survive a pending correction.
    folder=site/ROUTE;folder.mkdir(parents=True,exist_ok=True)
    archive={}
    for rev,v in versions.items():
        sub=folder/"revisoes"/rev;sub.mkdir(parents=True,exist_ok=True)
        for name,raw in (("fatos.json",encoded(v)),("index.html",version_page(v))):
            p=sub/name;p.write_bytes(raw);archive[str(p.relative_to(site))]={"sha256":sha(raw),"bytes":len(raw)}
    if (folder/"revisoes").exists():
        for p in (folder/"revisoes").iterdir():
            if p.name not in versions:raise ValueError("SC-R3 unexpected revision directory")
    forecast={"state":"FROZEN","revision":state["forecast_revision"],"concluded":370,"remaining":10,"model":freeze["model"],"simulations":freeze["simulations"],
              "files":{p:{"sha256":h,"git_blob":freeze["protected"][p]["git_blob"],"commit":freeze["base_commit"],"public":p in PUBLIC_FORECAST} for p,h in state["sha256"].items()}}
    doc={"schema":1,"season":2026,"division":"BRA-A","state":state["state"],"concluded":state["concluded"],"remaining":state["remaining"],
         "current_revision":current["revision"] if current else None,"forecast":forecast,"source_commit":head,
         "versions":[{"revision":v["revision"],"factual_revision":v["factual_revision"],"verified_at":v["official"]["verified_at"],"source_commit":v["source_commit"],"url":"/"+ROUTE+"/revisoes/"+v["revision"]+"/"} for v in versions.values()],
         "revision_files":archive,"source_references":{p:git_ref(root,head,p) for p in SOURCES},
         "sc_r2":r2_links(site,current,state["forecast_revision"]),"artilharia":scorer(root,current["results_and_calendar"]) if current else {"state":"WAITING_FINAL","leaders":[]},
         "rights":"Derived factual projections only. Raw protected forecasts and third-party detail datasets remain in the authorized Git repository; no private export. SC-R2 linked artifacts keep their own coverage and provenance."}
    (folder/"manifest.json").write_bytes(encoded(doc));(folder/"index.html").write_bytes(index_page(doc,versions,(site/"analises/fdg-best-xi-2026.html").is_file()));museum(site,doc,current);sitemap(site)
    verify_local(site,root)
    print("SC-R3 staged:",doc["state"],"certified historical revisions",len(versions),"current",doc["current_revision"])
    return doc
def verify_local(site,root=ROOT):
    d=json.loads((site/ROUTE/"manifest.json").read_bytes());f=inspect(root)
    if d["state"]!=f["state"] or d["concluded"]!=f["concluded"] or d["remaining"]!=f["remaining"] or d["forecast"]["revision"]!=f["forecast_revision"]:raise ValueError("SC-R3 state mismatch")
    if bool(d["current_revision"])!=f["official_closure_certified"]:raise ValueError("SC-R3 official gate mismatch")
    if {p:v["sha256"] for p,v in d["forecast"]["files"].items()}!=f["sha256"]:raise ValueError("SC-R3 frozen hashes mismatch")
    versions=historical(root);expected={ROUTE+"/revisoes/"+rev+"/"+name for rev in versions for name in ("fatos.json","index.html")}
    if set(d["revision_files"])!=expected or {x["revision"] for x in d["versions"]}!=set(versions):raise ValueError("SC-R3 missing historical revisions")
    for rel,v in d["revision_files"].items():
        raw=(site/rel).read_bytes()
        if len(raw)!=v["bytes"] or sha(raw)!=v["sha256"]:raise ValueError("SC-R3 archive bytes mismatch "+rel)
        rev=rel.split("/")[-2]
        if raw!=(encoded(versions[rev]) if rel.endswith("fatos.json") else version_page(versions[rev])):raise ValueError("SC-R3 immutable version mismatch")
    if d["current_revision"]:
        v=versions.get(d["current_revision"])
        if v is None or v["factual_revision"]!=factual_revision(read(root,"resultados.json"),read(root,"tabela.json")) or v["official"]["proof_sha256"]!=sha((root/OFFICIAL_PROOF).read_bytes()):raise ValueError("SC-R3 current revision mismatch")
    if (site/ROUTE/"index.html").read_bytes()!=index_page(d,versions,(site/"analises/fdg-best-xi-2026.html").is_file()):raise ValueError("SC-R3 index mismatch")
    if d["sc_r2"]!=r2_links(site,versions.get(d["current_revision"]),f["forecast_revision"]):raise ValueError("SC-R3 SC-R2 reference mismatch")
    m=(site/"museu.html").read_text(encoding="utf-8")
    if m.count('id="sc-r3-2026"')!=1 or 'data-sc-r3-state="'+d["state"]+'"' not in m or 'href="/'+ROUTE+'/"' not in m:raise ValueError("SC-R3 museum link missing")
    return d
def public_url(rel):
    return SITE+"/"+(rel.removesuffix("index.html") if rel.startswith(ROUTE+"/") and rel.endswith("/index.html") else rel)
def public_stream(rel):
    url=public_url(rel)
    req=Request(url,headers={"Cache-Control":"no-cache","User-Agent":"FDG-SC-R3/1","Accept-Encoding":"identity"})
    response=urlopen(req,timeout=40)
    if response.status!=200 or response.geturl()!=url:
        response.close();raise ValueError("SC-R3 public identity mismatch "+rel)
    return response
def public_bytes(rel):
    with public_stream(rel) as r:
        raw=r.read(8_000_001)
        if len(raw)>8_000_000:raise ValueError("SC-R3 public archive exceeds size cap")
        return raw
def public_hash(rel):
    h=hashlib.sha256();size=0
    with public_stream(rel) as r:
        while block:=r.read(1024*1024):
            size+=len(block)
            if size>64*1024*1024:raise ValueError("SC-R3 forecast size cap")
            h.update(block)
    return h.hexdigest()
def certify_public(site,root=ROOT,fetch=public_bytes,fetch_hash=public_hash):
    d=verify_local(site,root)
    paths=[ROUTE+"/index.html",ROUTE+"/manifest.json","museu.html",*d["revision_files"]]
    for rel in paths:
        raw=(site/rel).read_bytes()
        for attempt in range(5):
            try:
                if fetch(rel)==raw:break
                if attempt==4:raise ValueError("SC-R3 public bytes mismatch "+rel)
            except (OSError,ValueError):
                if attempt==4:raise
            time.sleep(3)
        print("SC-R3 LIVE",rel,sha(raw))
    for rel in sorted(PUBLIC_FORECAST):
        expected=d["forecast"]["files"][rel]["sha256"]
        if sha((site/rel).read_bytes())!=expected or fetch_hash(rel)!=expected:raise ValueError("SC-R3 public forecast changed "+rel)
        print("SC-R3 LIVE PIN",rel,expected)
    core=json.loads(fetch("dados-br/af-core-manifest.json"))
    if (core.get("forecast_state")!="FROZEN" or core.get("forecast_revision")!=d["forecast"]["revision"]
        or core.get("forecast_concluded")!=370 or core.get("forecast_remaining")!=10
        or core.get("closure_state")!=d["state"] or core.get("concluidos")!=d["concluded"] or core.get("restantes")!=d["remaining"]):
        raise ValueError("SC-R3 public core state mismatch")
    print("SC-R3 LIVE PASS:",d["state"],"current",d["current_revision"],"eight repository pins; six LIVE public pins; archive and museum exact bytes")
    return d
def main():
    p=argparse.ArgumentParser();p.add_argument("action",choices=("stage","verify","public"));p.add_argument("--site-root",type=Path,required=True);a=p.parse_args()
    {"stage":stage,"verify":verify_local,"public":certify_public}[a.action](a.site_root)
if __name__=="__main__":main()
