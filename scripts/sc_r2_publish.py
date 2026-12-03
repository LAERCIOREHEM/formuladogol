#!/usr/bin/env python3
"""SC-R2: gated Pages staging, independent factual/scientific components and durable editorial delivery."""
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import json
import os
import re
import tempfile
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from af_season_freeze import ROOT, inspect, read, key, factual_revision, OFFICIAL_PROOF, sporting_release
from sc_r2_analytics import build as audit_build, cuts
from sc_r2_dossier import page, table, esc, scientific, retrospective, supplements, rankings, position_audit, e4_build, E4
from editorial_delivery import Remote, deliver_group, check_article, REQUIRED

from sc_closure_shell import attach
from gerar_status_vagas_libertadores import compact
from sc_r4_preseason import composition as preseason_composition, IDENTITY, CBF_URL
SITE="https://formuladogol.com.br"
PREFIX="sc-r2-2026-"
R38=PREFIX+"r38.html"
RETRO=PREFIX+"retrospectiva.html"
AUDIT=PREFIX+"auditoria.html"
PANEL=PREFIX+"painel.html"
CSV=PREFIX+"metricas.csv"
JSON=PREFIX+"metricas.json"
MANIFEST=PREFIX+"manifest.json"
NAMES={R38:"Rodada 38: o desfecho do Brasileirão 2026",RETRO:"Retrospectiva do Brasileirão 2026",
       AUDIT:"AF-Previsão 2026 — acertos, erros e aprendizados",PANEL:"Painel científico 2026"}
OWNED=set(NAMES)|{CSV,JSON,MANIFEST}
NS="http://www.sitemaps.org/schemas/sitemap/0.9"
LINK_ID="sc-r2-2026-links"

def digest(raw):return hashlib.sha256(raw).hexdigest()
def encoded(x):return (json.dumps(x,ensure_ascii=False,sort_keys=True,allow_nan=False)+"\n").encode()
def factual(root):
    state=inspect(root)
    official=state["official_closure_certified"]
    release=sporting_release(root,state) if not official else None
    if state["concluded"]!=380 or not (official or release):
        return None
    results=read(root,"resultados.json");table_data=read(root,"tabela.json")
    table_rows=sorted(table_data["tabela"],key=lambda x:x["pos"])
    finals=results["resultados"]
    r38=[x for x in finals if x["rodada"]==38]
    if len(r38)!=10:raise ValueError("R38 cardinality")
    return {"official_closure":official,"sporting_release":release,"forecast_revision":state["forecast_revision"],
            "factual_revision":factual_revision(results,table_data),"classification":table_rows,"official_discipline":read(root,OFFICIAL_PROOF)["discipline"] if official else [],
            "finals":finals,"r38":r38,"verified_at":state["official_verified_at"] if official else release["authorized_at"]}

def factual_body(d):
    t=d["classification"]
    body='<h2>Classificação final</h2><p>Campeão confirmado: '+esc(t[0]["time"])+'. Rebaixados: '+esc(", ".join(x["time"] for x in t[-4:]))+'.</p>'
    cards={x["time"]:x for x in d["official_discipline"]}
    fields=["pos","time","pontos","jogos","vitorias","empates","derrotas","gp","gc","sg"]
    body+=table(["Posição","Clube","P","J","V","E","D","GP","GC","SG"]+(["CA","CV"] if cards else []),
                [tuple(x[k] for k in fields)+((cards[x["time"]]["ca"],cards[x["time"]]["cv"]) if cards else ()) for x in t])
    body+='<p>CA/CV: disciplina oficial CBF. Desempates conforme o artigo 15 do REC.</p>' if cards else '<p>Classificação esportiva pela ESPN e pelos placares reconciliados; a homologação e os cartões oficiais da CBF ainda não constam nesta revisão. Mirassol e Grêmio estão empatados nos quatro critérios iniciais. A ordem entre eles não altera a permanência dos dois: 44 pontos, contra 43 do 17º.</p>'
    body+='<p>Gols registrados: '+str(sum(x["placar_mandante"]+x["placar_visitante"] for x in d["finals"]))+'. Destinos continentais são apresentados somente quando sustentados por fatos e regras documentados.</p>'
    for label,rows in cuts(d["finals"],[x["time"] for x in t]).items():
        if label=="geral":continue
        body+='<h2>'+esc(label.capitalize())+'</h2>'+table(["Clube","P","J","GP","GC","SG","Aproveitamento %"],[(x["time"],x["pontos"],x["jogos"],x["gp"],x["gc"],x["sg"],x["aproveitamento_pct"]) for x in rows])
    return body

def continental_body(d,root):
    """Deterministic allocation for the documented 2026 final configuration."""
    names=[x["time"] for x in d["classification"]]
    def final(path):
        events=compact(read(root,"dados-br/competicoes-af-previsao/"+path))["eventos"]
        return events[0] if len(events)==1 else {}
    cup,lib,sula=(final(p) for p in ("copa-do-brasil.json","libertadores.json","sul-americana.json"))
    finalists={cup.get("mandante",{}).get("nome"),cup.get("visitante",{}).get("nome")}
    if (len(names)==20 and finalists=={"Grêmio","Palmeiras"} and "Grêmio" in names[:16]
        and "Grêmio" not in names[:7] and "Palmeiras" in names[:4]
        and lib.get("concluido") and lib.get("estado")=="post" and lib.get("vencedor")=="Palmeiras"
        and sula.get("concluido") and sula.get("estado")=="post" and sula.get("vencedor")=="Boca Juniors"):
        groups=names[:5]+["Grêmio"];prelim=names[5:7];south=[n for n in names[:16] if n not in groups+prelim][:6]
        if len(set(groups+prelim+south))!=14 or len(south)!=6:
            raise ValueError("Continental partition")
        status="Final da Copa do Brasil ainda pendente." if not cup.get("concluido") else "Resultado da Copa do Brasil: "+esc(cup.get("vencedor"))
        return '<h2>Libertadores e Sul-Americana</h2><p>Palmeiras campeão da Libertadores e Boca Juniors campeão da Sul-Americana. '+status+' Grêmio permaneceu na Série A. Pela regra de repasse utilizada pelo projeto (art. 4º do REC), se o Palmeiras vencer a Copa, o Grêmio herda a vaga de grupos; se o Grêmio vencer, usa a vaga de campeão. Nos dois casos, a vaga preliminar sobreposta retorna ao Brasileiro. São oito clubes brasileiros na Libertadores, seis na fase de grupos e dois na preliminar, e seis na Sul-Americana, sujeitas à homologação e a decisões administrativas posteriores.</p>'+table(["Destino esportivo","Clubes"],[("Libertadores · fase de grupos",", ".join(groups)),("Pré-Libertadores",", ".join(prelim)),("Sul-Americana",", ".join(south))])+'<p><a href="/analises/copa-do-brasil-2026-finalistas.html">Regra da Copa e repasses</a></p>'
    return '<h2>Libertadores e Sul-Americana</h2><p>Configuração continental ainda não conciliada integralmente. As vagas dependem dos resultados das competições, elegibilidade e repasses previstos no regulamento; não antecipamos destinos não comprovados.</p>'
def final_pages(d,root):
    release=d.get("sporting_release")
    intro='<p>Os dez resultados finais da rodada foram reconciliados com a classificação da CBF.</p>'
    if release:
        intro=('<p>O Grêmio venceu o Mirassol por 1 a 0 e escapou do rebaixamento. Santos 4 a 0 Botafogo e Cruzeiro 3 a 2 Internacional definiram as duas últimas quedas, ao lado de Remo e Chapecoense. O Bahia bateu o Atlético-MG por 2 a 1, fez 60 pontos e terminou em quinto. Flamengo fechou com 82, Palmeiras com 75 e Cruzeiro com 72.</p>'
               '<p>Não há repasse pela queda do Grêmio: o clube permaneceu na Série A. A distribuição continental é detalhada a seguir com as regras de repasse e a ressalva de homologação. Novorizontino, Juventude, Fortaleza e Vila Nova sobem da Série B.</p>'
               '<p>Fontes: <a href="'+esc(release["standings_source"])+'">ESPN</a> · <a href="'+esc(release["access_source"])+'">CBF: acessos</a> · <a href="'+esc(release["corroboration"])+'">Resultados e rebaixados: UOL</a>.</p>')
    top=d["classification"]; champion=top[0]; runner=top[1]; relegated=top[-4:]
    by_team={x["time"]:x for x in top}
    narrative='<h2>O título e a luta pela permanência</h2><p>'+esc(champion["time"])+' encerrou o campeonato com '+str(champion["pontos"])+' pontos, '+str(champion["vitorias"])+' vitórias e saldo de '+str(champion["sg"])+' gols. A diferença para '+esc(runner["time"])+' foi de '+str(champion["pontos"]-runner["pontos"])+' pontos. A disputa pela permanência terminou com '+esc(top[15]["time"])+' em '+str(top[15]["pontos"])+' pontos e '+esc(top[16]["time"])+' em '+str(top[16]["pontos"])+' pontos.</p>'
    narrative+='<h2>Os quatro rebaixados</h2>'+table(["Clube","Pontos","Vitórias","Saldo"],[(x["time"],x["pontos"],x["vitorias"],x["sg"]) for x in relegated])
    narrative+=continental_body(d,root)
    narrative+='<h2>Temporada 2027</h2><p>A composição esportiva é de 16 remanescentes da Série A mais quatro acessos da Série B; na Série B, 12 remanescentes, quatro rebaixados da A e quatro acessos da C. Consulte as identidades, origens e fontes documentais nas tabelas, sem atribuir posições competitivas antes do início.</p><p><a href="/estatisticas.html#stats/table/2027-a">Série A 2027</a> · <a href="/estatisticas.html#stats/table/2027-b">Série B 2027</a></p>'
    divisions=preseason_composition(read(root,IDENTITY),[x["time"] for x in d["classification"]],True,a_source=release["standings_source"] if release else CBF_URL,crest_exists=lambda i:(root/"research/fdg2027/sl02-release"/i["escudo"].removeprefix("/sl02/")).is_file())
    if all(v["confirmados_esportivamente"]==20 for v in divisions.values()):
        for division,v in divisions.items():
            narrative+='<h3>Série '+division+' · 2027</h3>'+table(["Clube","Origem esportiva"],[(x["nome"],x["origem"]) for x in v["clubes"]])
    bodies={R38:intro+narrative+'<h2>Os dez jogos da rodada</h2>'+table(["Mandante","Placar","Visitante"],[(key(x)[1],str(x["placar_mandante"])+" × "+str(x["placar_visitante"]),key(x)[2]) for x in d["r38"]])+factual_body(d),
            RETRO:factual_body(d)}
    # Ranking and complementary data may not veto reconciled facts.
    status={}
    extras={}
    for name,fn in (("supplements",lambda:supplements(root,d["finals"])),("rankings",lambda:rankings(root,d["classification"],380))):
        try:extras[name]=fn();status[name]="AVAILABLE_WITH_DECLARED_COVERAGE"
        except (ValueError,KeyError,TypeError,AssertionError,OSError) as exc:
            status[name]="PENDING";print("::warning::SC-R2 "+name+" pending: "+type(exc).__name__)
    if len(extras)==2:
        bodies[RETRO]+=retrospective({**d,**extras})
    else:
        bodies[RETRO]+="<h2>Dados complementares</h2><p>Consolidação complementar pendente; fatos oficiais preservados.</p>"
        if "supplements" in extras:
            s=extras["supplements"]
            bodies[RETRO]+=table(["Indicador","Cobertura","Soma"],[(k,str(v["n"])+"/"+str(v["total"]),v["soma"]) for k,v in s["coverage"].items()])
        if "rankings" in extras:
            r=extras["rankings"]
            bodies[RETRO]+=table(["Clube","Tabela","AF-Score posição","AF-Squad posição"],[(x["time"],x["pos_tabela"],x["rank_score"],x["rank_squad"]) for x in r["compare"]])+"<p>AF-Player e AF-Squad: R5 experimental parcial, não integral.</p>"
    exports={}
    try:
        a=audit_build(root)
        if (not (a["official_closure"] or release) or not a["documentary_coverage_ready"] or a["coverage"]["factual_finals"]!=380
            or a["factual_revision"]!=d["factual_revision"] or e4_build(root)!=read(root,E4)):
            raise ValueError("Scientific gate pending")
        payload={**d,"metrics":a["metrics"],"coverage":a["coverage"],"by_round":a["by_round"],
                 "by_club":a["by_club"],"by_model":a["by_model_version"],"methodology":a["methodology"],
                 "position_audit":position_audit(root,d["classification"],d["official_closure"])}
        m=a["metrics"];c=a["coverage"]
        lead='<h2>O que o modelo realmente antecipou</h2><p>Dos 380 resultados do campeonato, '+str(c["documented_predictions"])+' possuem previsões comprovadamente anteriores ao jogo. A avaliação usa essa coorte, sem reconstruir previsões passadas. O desfecho V/E/D agregado mede a categoria mais provável; o placar modal mede outra decisão e os dois não devem ser confundidos.</p><p>O modelo acertou '+str(m["acertos_ved_top1"])+' desfechos agregados entre '+str(m["previsoes_ved_top1_avaliaveis"])+' avaliáveis, '+str(m["placares_exatos"])+' placares exatos e '+str(m["top3_confirmados"])+' resultados entre os três placares mais prováveis. A calibração e as referências na mesma coorte permitem avaliar a qualidade probabilística sem confundir acerto bruto com superioridade estatística.</p>'
        bodies[AUDIT]=lead+scientific(payload)
        bodies[PANEL]=bodies[AUDIT]+'<h2>Exportação agregada</h2><a href="'+CSV+'">CSV</a> · <a href="'+JSON+'">JSON</a>'
        exports[JSON]=encoded({k:payload[k] for k in ("metrics","coverage","by_round","methodology")})
        buf=io.StringIO();w=csv.writer(buf);w.writerow(["rodada","n","brier_div3","log_loss"])
        for rnd,x in sorted(a["by_round"].items(),key=lambda x:int(x[0])):w.writerow([rnd,x["jogos"],x["brier_multiclasse_div3"],x["log_loss"]])
        exports[CSV]=buf.getvalue().encode()
        status["scientific"]="CERTIFIED_COHORT"
    except (ValueError,KeyError,TypeError,AssertionError,OSError) as exc:
        status["scientific"]="PENDING";print("::warning::SC-R2 science pending: "+type(exc).__name__)
    links=" · ".join('<a href="/analises/'+name+'">'+esc(NAMES[name])+'</a>' for name in NAMES if name in bodies)
    files={}
    for name,body in bodies.items():
        text=page(NAMES[name],body,False,"analises/"+name)
        if release:
            text=text.replace("Campeão e rebaixamentos finais aguardam reconciliação oficial neste pacote.", "Campeão e rebaixados já apurados; homologação da CBF pendente.").replace("fatos oficiais preservados", "fatos esportivos preservados")
            text=text.replace("Brasileirão 2026 · fechamento oficial reconciliado","Brasileirão 2026 · fechamento esportivo; homologação CBF pendente")
        text=re.sub(r"<nav>.*?</nav>","<nav>"+links+' · <a href="/analises/">Análises</a> · <a href="/acuracia.html">Acurácia</a></nav>',text,count=1)
        text=text.replace("<main>","<main data-fdg-editorial-id=\""+name[:-5]+"\" data-sc-r2-factual-revision=\""+d["factual_revision"]+"\">",1)
        files[name]=attach(text).encode()
    files.update(exports)
    return files,status

def update_links(site,names,sporting=False):
    links="".join('<li><a href="/analises/'+n+'">'+esc(NAMES[n])+'</a></li>' for n in names)
    section='<section id="'+LINK_ID+'"><h2>Encerramento '+('esportivo' if sporting else 'oficial')+' 2026</h2><ul>'+links+'</ul></section>' if names else ""
    for name in ("analises/index.html","acuracia.html"):
        path=site/name
        raw=path.read_text(encoding="utf-8")
        raw=re.sub(r'<section id="'+LINK_ID+r'">.*?</section>',"",raw,flags=re.S)
        if section:
            match=re.search(r"</main>",raw,re.I)
            if not match:match=re.search(r"</body>",raw,re.I)
            if not match:raise ValueError("No insertion point: "+name)
            raw=raw[:match.start()]+section+raw[match.start():]
        path.write_text(raw,encoding="utf-8")
    path=site/"sitemap.xml";tree=ET.parse(path);root=tree.getroot()
    for elem in list(root):
        loc=elem.find("{"+NS+"}loc")
        if loc is not None and (loc.text or "").startswith(SITE+"/analises/"+PREFIX):root.remove(elem)
    for n in names:
        item=ET.SubElement(root,"{"+NS+"}url");ET.SubElement(item,"{"+NS+"}loc").text=SITE+"/analises/"+n
    ET.register_namespace("",NS);tree.write(path,encoding="utf-8",xml_declaration=True)

def stage(site,root=ROOT):
    site=site.resolve();folder=site/"analises"
    if not folder.is_dir():raise ValueError("Site analyses missing")
    state=factual(root)
    if state is None:
        # Never ship a candidate or leave stale definitive files in a rebuilt artifact.
        for n in OWNED:
            if (folder/n).exists():raise ValueError("Premature SC-R2 file: "+n)
        print("SC-R2 WAITING_FINAL: no public output")
        return None
    files,status=final_pages(state,root)
    articles=[{"id_editorial":n[:-5],"slug":n,"url":SITE+"/analises/"+n,"tipo":"sc-r2","titulo":NAMES[n],
               "email_assunto":"Fórmula do Gol — "+NAMES[n],"email_chamada":"Encerramento esportivo do Brasileirão 2026." if state.get("sporting_release") else "Encerramento oficial do Brasileirão 2026.",
               "sha256":digest(files[n])} for n in (R38,RETRO,AUDIT) if n in files]
    for a in articles:check_article(a)
    manifest={"schema":1,"state":"OFFICIALLY_RECONCILED" if state.get("official_closure",True) else "SPORTING_RELEASE","season":2026,"factual_revision":state["factual_revision"],
              "forecast_revision":state["forecast_revision"],"verified_at":state["verified_at"],"status":status,
              "files":{n:digest(raw) for n,raw in files.items()},"artigos":articles}
    for n in OWNED:
        if n not in files and n!=MANIFEST:(folder/n).unlink(missing_ok=True)
    for n,raw in files.items():
        p=folder/n;p.write_bytes(raw)
    update_links(site,[n for n in NAMES if n in files],bool(state.get("sporting_release")))
    (folder/MANIFEST).write_bytes(encoded(manifest))
    verify_local(site)
    print("SC-R2 staged:",status,"files",len(files))
    return manifest

def verify_local(site):
    folder=site/"analises";p=folder/MANIFEST
    if not p.exists():return None
    doc=json.loads(p.read_bytes())
    if doc["state"] not in ("OFFICIALLY_RECONCILED","SPORTING_RELEASE") or doc["season"]!=2026 or not {R38,RETRO}<=set(doc["files"]) or not set(doc["files"])<=OWNED-{MANIFEST}:
        raise ValueError("Invalid SC-R2 manifest")
    for n,h in doc["files"].items():
        if digest((folder/n).read_bytes())!=h:raise ValueError("SC-R2 hash mismatch: "+n)
        if n in NAMES:
            text=(folder/n).read_text(encoding="utf-8")
            if 'rel="canonical" href="'+SITE+"/analises/"+n+'"' not in text or "noindex,nofollow" in text:raise ValueError("SC-R2 SEO mismatch")
    if (doc["status"]["scientific"]=="CERTIFIED_COHORT") != ({AUDIT,PANEL,CSV,JSON}<=set(doc["files"])):raise ValueError("Partial scientific bundle")
    if {a["slug"] for a in doc["artigos"]}!=({R38,RETRO,AUDIT}&set(doc["files"])):raise ValueError("SC-R2 outbox mismatch")
    for a in doc["artigos"]:
        check_article(a)
        if a["sha256"]!=doc["files"][a["slug"]]:raise ValueError("SC-R2 editorial hash mismatch")
    return doc

def public_bytes(name):
    url=SITE+"/analises/"+name
    req=urllib.request.Request(url,headers={"Cache-Control":"no-cache","User-Agent":"FDG-SC-R2/1"})
    with urllib.request.urlopen(req,timeout=20) as res:
        if res.status!=200 or res.geturl().split("?")[0]!=url:raise ValueError("SC-R2 public identity mismatch")
        return res.read(4_000_000)

def certify_public(site,fetch=public_bytes):
    doc=verify_local(site)
    if doc is None:return None
    if fetch(MANIFEST)!=(site/"analises"/MANIFEST).read_bytes():raise ValueError("SC-R2 public revision mismatch")
    for n,h in doc["files"].items():
        if digest(fetch(n))!=h:raise ValueError("SC-R2 public bytes mismatch: "+n)
    print("SC-R2 public bytes certified:",len(doc["files"]))
    return doc

def notify(site):
    doc=certify_public(site)
    if doc is None or doc["state"]!="OFFICIALLY_RECONCILED":return
    env=dict(os.environ)
    if any(not env.get(k,"").strip() for k in REQUIRED):
        print("::warning::SC-R2 SMTP configuration unavailable; no delivery initiated")
        return
    store=Remote(env)
    deliver_group(doc["artigos"],store,env,confirm=lambda a,run:digest(public_bytes(a["slug"]))==a["sha256"])

def main():
    p=argparse.ArgumentParser();p.add_argument("action",choices=("stage","verify","public","notify"));p.add_argument("--site-root",type=Path,required=True);a=p.parse_args()
    if a.action=="stage":stage(a.site_root)
    elif a.action=="verify":verify_local(a.site_root)
    elif a.action=="public":certify_public(a.site_root)
    else:notify(a.site_root)
if __name__=="__main__":main()
