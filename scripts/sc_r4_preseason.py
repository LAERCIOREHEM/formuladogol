#!/usr/bin/env python3
"""SC-R4 documentary roster and isolated preseason views. Offline, no AF engine."""
from __future__ import annotations
import argparse
import hashlib
import html
import json
import subprocess
import unicodedata
from urllib.parse import urlparse
from urllib.request import Request, urlopen
import time
from pathlib import Path
from af_season_freeze import ROOT, OFFICIAL_PROOF, CBF_URL, inspect, read, standings_projection, factual_revision, sporting_release
from sc_closure_shell import attach

IDENTITY="research/fdg2027/sl02-release/club-identity.json"
R8="research/fdg2027/sl02-release/app.js"
SOURCE_COMMIT="81c4097a59fb236670d137bd3fd40dfe11b18e59"
ROUTE="temporadas/2027"
B_UP=("Novorizontino","Juventude","Fortaleza","Vila Nova")
B_STAY=("Atlético-GO","Athletic","Botafogo-SP","Ceará","CRB","Criciúma","Cuiabá","Goiás","Náutico","Operário-PR","São Bernardo","Sport")
C_UP=("Ferroviária","Inter de Limeira","Maringá","Santa Cruz")
SOURCES={
    "B":"https://www.cbf.com.br/futebol-brasileiro/tabelas/campeonato-brasileiro/serie-b/2026/2009?documento=Documentos+Gerais",
    "playoff":"https://www.cbf.com.br/futebol-brasileiro/noticias/campeonato-brasileiro/campeonato-brasileiro-serie-b/fortaleza-e-vila-nova-garantem-acesso-a-serie-a-de-2027",
    "C":"https://www.cbf.com.br/futebol-brasileiro/noticias/campeonato-brasileiro-serie-c/a/titulo-do-maringa-encerra-ultima-serie-c-com-20-clubes",
    "A":CBF_URL,
}
ZERO=("P","J","V","E","D","GP","GC","SG")
ADMIN="dados-br/composicao-oficial-2027.json"
CALENDAR="dados-br/calendario-oficial-pretemporada-2027.json"
PRESENTATION_POLICY="dados-br/season-presentation-policy.json"
HOST="https://formuladogol.com.br"

def committed(root,path):
    if not (root/path).is_file():return None
    try:
        raw=(root/path).read_bytes()
        if raw!=git(root,"show","HEAD:"+path):return None
        return json.loads(raw)
    except (ValueError,subprocess.CalledProcessError):return None

def official_url(value):
    try:
        p=urlparse(value)
        return p.scheme=="https" and p.hostname in ("cbf.com.br","www.cbf.com.br") and bool(p.path.strip("/"))
    except (TypeError,ValueError,AttributeError):return False

def administrative_proof(root,divisions,official):
    if not official:return None
    d=committed(root,ADMIN)
    expected={k:sorted(c["id"] for c in v["clubes"]) for k,v in divisions.items()}
    if not isinstance(d,dict) or d.get("schema")!=1 or d.get("season")!=2027 or d.get("factual_revision")!=official["factual_revision"] or d.get("pending_decisions")!=[] or not isinstance(d.get("verified_at"),str) or not d["verified_at"] or not isinstance(d.get("sources"),list) or not d["sources"] or not all(official_url(x) for x in d["sources"]):return None
    ids=d.get("divisions")
    if not isinstance(ids,dict) or set(ids)!={"A","B"} or any(not isinstance(ids[k],list) or len(ids[k])!=20 or not all(isinstance(x,str) for x in ids[k]) or sorted(ids[k])!=expected[k] for k in expected):return None
    return {"sources":d["sources"],"verified_at":d["verified_at"],"sha256":sha((root/ADMIN).read_bytes())}

def calendar_proof(root,divisions,admin):
    if not admin:return None
    d=committed(root,CALENDAR)
    if not isinstance(d,dict) or d.get("schema")!=1 or d.get("season")!=2027 or not official_url(d.get("source")) or d.get("composition_sha256")!=admin["sha256"] or not isinstance(d.get("fixtures"),list):return None
    ids={k:{c["id"] for c in v["clubes"]} for k,v in divisions.items()}
    seen=set();out=[]
    from datetime import datetime
    for x in d["fixtures"]:
        if not isinstance(x,dict):return None
        k=x.get("division");home=x.get("home");away=x.get("away");rnd=x.get("round")
        if k not in ids or home not in ids[k] or away not in ids[k] or home==away or type(rnd) is not int or not 1<=rnd<=38:return None
        key=(k,home,away)
        if key in seen:return None
        seen.add(key)
        try:
            stamp=datetime.fromisoformat(x["kickoff"])
            if stamp.year!=2027 or stamp.utcoffset() is None:return None
        except (ValueError,TypeError,KeyError):return None
        out.append({"division":k,"home":home,"away":away,"round":rnd,"kickoff":x["kickoff"]})
    if not out:return None
    return {"source":d["source"],"fixtures":sorted(out,key=lambda x:(x["division"],x["round"],x["kickoff"],x["home"]))}


def demand(ok,message):
    if not ok: raise ValueError("SC-R4: "+message)

def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],stderr=subprocess.DEVNULL)

def sha(raw): return hashlib.sha256(raw).hexdigest()
def encoded(x): return (json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
def sortkey(x): return unicodedata.normalize("NFKD",x).encode("ascii","ignore").decode().casefold()
def esc(x): return html.escape(str(x),quote=True)

def composition(identities, prior_a, closed, *, crest_exists, a_source=CBF_URL):
    """Only a verified official closure may contribute A-2026 identities."""
    rows=identities["clubes"]
    names={x["nome"]:x for x in rows}
    demand(len(rows)==len(names)==len({x["id"] for x in rows}),"ambiguous identity catalogue")
    demand(len(B_UP)==4 and len(B_STAY)==12 and len(C_UP)==4,"B/C documentary counts")
    demand(len(set(B_UP+B_STAY+C_UP))==20,"duplicate B/C identity")
    demand(not closed or len(prior_a)==20 and len(set(prior_a))==20,"invalid official A standings")
    demand(not closed or not set(prior_a).intersection(B_UP+B_STAY+C_UP),"overlapping A/B/C identities")
    groups={"A":[(n,"Acesso da Série B",["B","playoff"]) for n in B_UP],
            "B":[(n,"Permaneceu na Série B",["B"]) for n in B_STAY]+[(n,"Acesso da Série C",["C"]) for n in C_UP]}
    if closed:
        groups["A"] += [(n,"Permaneceu na Série A",["A"]) for n in prior_a[:16]]
        groups["B"] += [(n,"Rebaixamento da Série A",["A"]) for n in prior_a[16:]]
    out={}
    for division,group in groups.items():
        clubs=[]
        for n,origin,source in sorted(group,key=lambda row:sortkey(row[0])):
            demand(n in names,"missing identity "+n)
            i=names[n]
            demand(i["escudo"]=="/sl02/crests/"+i["id"]+".svg" and bool(i["sigla"]) and bool(i["fonte"]) and crest_exists(i),"missing local crest "+n)
            clubs.append({"id":i["id"],"nome":n,"sigla":i["sigla"],"escudo":i["escudo"],"origem":origin,
                          "fontes":[a_source if s=="A" else SOURCES[s] for s in source],"confirmacao_esportiva":"DOCUMENTADA",
                          "confirmacao_administrativa":"AGUARDANDO_HOMOLOGACAO_2027",
                          "estatisticas":dict.fromkeys(ZERO,0)})
        demand(len(clubs)<=20,"division overflow")
        out[division]={"clubes":clubs,"confirmados_esportivamente":len(clubs),"pendentes":20-len(clubs)}
    all_ids=[c["id"] for d in out.values() for c in d["clubes"]]
    demand(len(all_ids)==len(set(all_ids))==(40 if closed else 20),"composition identity overlap")
    return out

def build(root=ROOT):
    state=inspect(root) # verifies eight forecast pins, never runs a generator
    source=git(root,"show",SOURCE_COMMIT+":"+R8).decode()
    for constant,values in (("R8_PROMOTED",B_UP),("R8_B_STAY",B_STAY),("R8_C_PROMOTED",C_UP)):
        demand("const "+constant+"=["+",".join("'"+v+"'" for v in values)+"];" in source,"R8 documentary provenance mismatch")
    demand(all(url in source for k,url in SOURCES.items() if k!="A"),"R8 source mismatch")
    certified=state["official_closure_certified"]
    release=sporting_release(root,state) if not certified else None
    closed=certified or bool(release)
    official=None
    standings=[]
    if certified:
        raw=(root/OFFICIAL_PROOF).read_bytes()
        try:
            persisted=git(root,"show","HEAD:"+OFFICIAL_PROOF)
        except subprocess.CalledProcessError as exc:
            raise ValueError("SC-R4: CBF proof not committed") from exc
        demand(raw==persisted,"CBF proof not committed")
        table=read(root,"tabela.json")
        standings=[x["time"] for x in standings_projection(table)]
        official={"source":CBF_URL,"proof_sha256":sha(raw),"factual_revision":factual_revision(read(root,"resultados.json"),table)}
    if release:
        standings=[x["time"] for x in standings_projection(read(root,"tabela.json"))]
    divisions=composition(read(root,IDENTITY),standings,closed,a_source=release["standings_source"] if release else CBF_URL,crest_exists=lambda i:(root/"research/fdg2027/sl02-release"/i["escudo"].removeprefix("/sl02/")).is_file())
    admin=administrative_proof(root,divisions,official)
    if admin:
        for division in divisions.values():
            for club in division["clubes"]:club["confirmacao_administrativa"]="DOCUMENTADA"
    calendar=calendar_proof(root,divisions,admin)
    # The presentation GO is scoped to official sporting closure and 40/40.
    # Explicit contradictory/pending administrative evidence blocks the switch.
    administrative_block=closed and (root/ADMIN).exists() and admin is None
    policy=committed(root,PRESENTATION_POLICY)
    if (root/PRESENTATION_POLICY).exists():
        demand(policy is not None and policy.get("schema")==1 and policy.get("mode") in ("auto","hold_2026"),"invalid/uncommitted presentation policy")
    hold=bool(policy and policy["mode"]=="hold_2026")
    ready=closed and not administrative_block and not hold
    health={"competition_2027":"EXPECTED_PRESEASON_IDLE","forecast_2026":"EXPECTED_FROZEN",
            "facts_2026":state["state"],"composition":"BLOCKED_ADMINISTRATIVE_DOCUMENT" if administrative_block else "SPORTING_COMPLETE" if closed else "WAITING_FINAL",
            "calendar":"DOCUMENTED" if calendar else "AWAITING_OFFICIAL",
            "presentation_policy":"HOLD_2026" if hold else "AUTO",
            "integrity":"EIGHT_PINS_VERIFIED","runtime_health":"NOT_ASSERTED_BY_STATIC_BUILD"}
    return {"schema":1,"season":2027,"state":"PRESEASON_READY" if ready else "BLOCKED_ADMINISTRATIVE_DOCUMENT" if administrative_block else "PRESENTATION_HOLD" if hold else state["state"],
            "display_default":2027 if ready else 2026,"health":health,"sporting_activation":False,"forecast_activation":False,"af2":"shadow","af_lineup":"off",
            "calendar_state":"OFFICIAL_DOCUMENTED" if calendar else "AWAITING_OFFICIAL_CALENDAR","calendar":calendar,"administrative_state":"DOCUMENTED" if admin else "BLOCKED_DOCUMENT_CONFLICT" if administrative_block else "AWAITING_OFFICIAL_2027_HOMOLOGATION","administrative_proof":admin,
            "closure_2026":state["state"],"factual_completed":state["concluded"],"forecast_state":"FROZEN",
            "forecast_revision":state["forecast_revision"],"forecast_concluded":370,"forecast_remaining":10,
            "forecast_hashes":state["sha256"],"official_a":official,"sporting_release":bool(release),
            "bc_provenance":{"source_commit":SOURCE_COMMIT,"source_path":R8,"verification_reference":"2026-11-30","sources":SOURCES},
            "divisions":divisions}

CSS="""*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#182b40;font:16px/1.5 system-ui,sans-serif}main{max-width:1120px;margin:auto;padding:16px}h1{font-size:clamp(25px,5vw,38px);line-height:1.15}a{color:#12655e;overflow-wrap:anywhere}nav,.filters{display:flex;flex-wrap:wrap;gap:10px;margin:14px 0}.filters a,.season-nav a{padding:6px 10px;border:1px solid #8495a6;border-radius:7px}.filters a[aria-current=true],.season-nav a[aria-current=page]{font-weight:bold;border-width:2px}.scroll{max-width:100%;overflow:auto;background:#fff;border:1px solid #cbd5e1;border-radius:10px}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{text-align:right;padding:8px;border-bottom:1px solid #cbd5e1;white-space:nowrap}th:first-child{text-align:left;position:sticky;left:0;background:#fff}tbody th img{width:24px;height:24px;object-fit:contain;vertical-align:middle;margin-right:8px}small{display:block;color:inherit}.pulse,.panel{padding:14px;border:1px solid #94a3b8;border-radius:10px;margin:16px 0}.pulse{border-left:4px solid #158075}.pulse p{margin:4px 0}.division-grid{display:grid;grid-template-columns:1fr;gap:16px}@media(min-width:1000px){.division-grid{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}@media(prefers-color-scheme:dark){body{background:#101b2a;color:#e6eff8}.scroll,th:first-child{background:#17283b}a{color:#7ce1cf}td,th{border-color:#3a4a5b}}html[data-fdg-release-theme=dark] body{background:#101b2a;color:#e6eff8}html[data-fdg-release-theme=dark] .scroll,html[data-fdg-release-theme=dark] th:first-child{background:#17283b}html[data-fdg-release-theme=dark] a{color:#7ce1cf}html[data-fdg-release-theme=light] body{background:#f3f6fa;color:#182b40}html[data-fdg-release-theme=light] .scroll,html[data-fdg-release-theme=light] th:first-child{background:#fff}html[data-fdg-release-theme=light] a{color:#12655e}"""
SECTIONS={"tabela":"Tabela","estatisticas":"Estatísticas","jogos":"Jogos","ao-vivo":"Ao vivo","analises":"Análises","clubes":"Clubes","mais":"Mais"}
CUTS={"geral":"Geral","turno":"Turno","returno":"Returno","mandante":"Mandante","visitante":"Visitante"}
ROUTE_PATHS=[ROUTE+"/index.html",ROUTE+"/serie-a/index.html",ROUTE+"/serie-b/index.html",ROUTE+"/manifest.json",ROUTE+"/navigation.js"]
LINK_ID="sc-r4-documentary-link"
DOCUMENTARY_LINK='<a id="'+LINK_ID+'" href="/'+ROUTE+'/">Composição documental · 2027</a>'
LEGACY_DOCUMENTARY_BLOCK='<aside class="wrap" id="'+LINK_ID+'"><a href="/'+ROUTE+'/">2027 · Composição documental e tabelas</a><p>Prévia AF-R8 preservada como referência histórica; composição oficial independente neste novo módulo.</p></aside>'
FOOTER_MARKER='<footer class="wrap site-footer fdg-release-footer">'

def verify_documentary_link(s):
    demand(s.count(FOOTER_MARKER)==1,"SL02 footer not found")
    demand(s.count('id="'+LINK_ID+'"')==1 and s.count(DOCUMENTARY_LINK)==1,"documentary navigation missing or duplicated")
    demand(LEGACY_DOCUMENTARY_BLOCK not in s and FOOTER_MARKER+ '<div class="footer">'+DOCUMENTARY_LINK+' · ' in s,"documentary navigation outside footer")
ROOT_REDIRECT="window.location.replace('/estatisticas.html' + (window.location.search || '') + (window.location.hash || ''));"
GATED_REDIRECT="window.location.replace('/estatisticas.html' + (window.location.search || '') + (window.location.hash || '#stats/table'));"
NAV_JS="""(()=>{'use strict';const filters=document.querySelectorAll('[data-cut]');const caption=document.querySelector('[data-cut-caption]');const labels={geral:'Geral',turno:'Turno',returno:'Returno',mandante:'Mandante',visitante:'Visitante'};const host=document.querySelector('[data-fdg-release-shell]');const path=location.pathname;const div=path.includes('/serie-b/')?'B':'A';const division='/temporadas/2027/serie-'+div.toLowerCase()+'/';const sections={stats:'estatisticas',games:'jogos',live:'ao-vivo',articles:'analises',clubs:'clubes',more:'mais'};function set(e,k,v){if(e&&e.getAttribute(k)!==v)e.setAttribute(k,v)}function sync(){const key=location.hash.slice(1);const current=Object.hasOwn(labels,key)?key:'geral';for(const a of filters){if(a.dataset.cut===current)set(a,'aria-current','true');else a.removeAttribute('aria-current')}if(caption)caption.textContent=labels[current]+' · Nenhuma partida disputada';if(!host)return;const season=host.querySelector('[data-season="2027"]'),old=host.querySelector('[data-season="2026"]');set(season,'href','/temporadas/2027/');set(season,'aria-current','true');if(season){season.classList.remove('season-next','season-inactive');season.classList.add('season-active');if(season.textContent!=='2027 · Pré-temporada')season.textContent='2027 · Pré-temporada'}if(old){old.removeAttribute('aria-current');old.classList.remove('season-active');old.classList.add('season-inactive');if(old.textContent!=='2026 · Histórico')old.textContent='2026 · Histórico'}set(host.querySelector('.brandline a'),'href','/temporadas/2027/');for(const a of host.querySelectorAll('.fdg-nav a')){const section=sections[a.dataset.section];if(section){const routes={stats:'stats/table',games:'games/next',articles:'articles',clubs:'clubs',more:'more'};set(a,'href',a.dataset.section==='live'?'/aovivo.html?serie='+div:'/estatisticas.html?serie='+div+'#'+routes[a.dataset.section]);}a.removeAttribute('aria-current');if(section===key)set(a,'aria-current','page')}const text=host.querySelector('.snapshot span:nth-child(2)');if(text&&text.textContent!=='2027 · Pré-temporada')text.textContent='2027 · Pré-temporada'}window.addEventListener('hashchange',sync);document.addEventListener('DOMContentLoaded',()=>{sync();if(host)new MutationObserver(sync).observe(host,{childList:true,subtree:true})},{once:true});sync();})();(()=>{'use strict';const el=document.querySelector('[data-sc-r5-lifecycle]');if(!el)return;const pulse=el.closest('[data-factual-state]');const fail=()=>{el.textContent='Manifesto integrado indisponível ou divergente; dados documentais preservados.';el.dataset.state='unverified'};fetch('/dados-br/season-lifecycle.json',{cache:'no-store',signal:AbortSignal.timeout(5000)}).then(r=>{if(!r.ok)throw Error('HTTP');return r.json()}).then(m=>{if(m?.schema!==1||m.competition!=='BRA-A'||m.factual_season!==2026||m.factual_state!==pulse.dataset.factualState||m.forecast?.state!=='FROZEN'||m.activation?.sporting_2027!==false||m.activation?.mathematics_2027!==false||m.finals+m.remaining!==380)throw Error('manifest');el.dataset.state='verified';el.textContent='Ciclo 2026: '+m.finals+'/380 FINAL · apresentação padrão '+m.display_default+' · motores 2027 inativos.'}).catch(fail)})();"""

def division_url(k):return "/"+ROUTE+"/serie-"+k.lower()+"/"
def links(division):
    return '<nav class="season-nav" aria-label="Temporadas e divisões"><a href="/'+ROUTE+'/">Início 2027</a>'+''.join('<a href="'+division_url(k)+'"'+(' aria-current="page"' if k==division else '')+'>Série '+k+'</a>' for k in ("A","B"))+'<a href="/estatisticas.html?temporada=2026#stats/table">2026 · Histórico</a><a href="/acervo/2026/serie-a/">Acervo 2026</a></nav>'
def pulse(doc):
    closed=doc["closure_2026"]=="OFFICIALLY_RECONCILED"
    factual="Temporada 2026 encerrada e reconciliada" if closed else "Encerramento em reconciliação" if doc["factual_completed"]==380 else "Temporada 2026 em andamento"
    if doc.get("sporting_release"):factual="Fechamento esportivo publicado; homologação CBF pendente"
    cal="Calendário oficial documentado" if doc["calendar"] else "Calendário aguardando fonte oficial"
    return '<aside class="pulse" aria-label="Data Pulse" data-sc-r4-state="'+esc(doc["state"])+'" data-factual-state="'+esc(doc["closure_2026"])+'" data-forecast-state="FROZEN" data-calendar-state="'+esc(doc["calendar_state"])+'"><p><strong>Data Pulse · Pré-temporada</strong></p><p>'+factual+' · '+str(doc["factual_completed"])+'/380 FINAL</p><p>AF-Previsão 1.3 · previsão histórica congelada 370/10 (2 milhões de simulações originais)</p><p>'+cal+' · Modelos em preparação, inativos</p><p>Dados complementares de 2026: consulte a cobertura no acervo. Ausência normal de jogos de 2027 não é falha de atualização.</p><p data-sc-r5-lifecycle role="status">Manifesto integrado: aguardando verificação.</p><a href="/dados-br/season-lifecycle.json">Manifesto do ciclo</a></aside>'
def table_markup(doc,division,compact=False):
    data=doc["divisions"][division]
    cols=("P","J","V","E","D","GP","GC","SG") if not compact else ("P","J")
    rows="".join('<tr data-club-id="'+esc(c["id"])+'"><th scope="row"><img src="'+esc(c["escudo"])+'" alt="" width="24" height="24">'+esc(c["nome"])+'<small>'+esc(c["origem"])+'</small></th>'+''.join('<td>0</td>' for _ in cols)+'</tr>' for c in data["clubes"])
    return '<div class="scroll" tabindex="0" role="region" aria-label="Tabela rolável Série '+division+'"><table aria-label="Pré-temporada Série '+division+'"><thead><tr><th scope="col">Clube</th>'+''.join('<th scope="col">'+k+'</th>' for k in cols)+'</tr></thead><tbody>'+rows+'</tbody></table></div>'
def status(doc,division):
    d=doc["divisions"][division]
    admin="Homologação administrativa documentada." if doc["administrative_proof"] else "Divergência administrativa em análise; transição bloqueada." if doc["administrative_state"]=="BLOCKED_DOCUMENT_CONFLICT" else "Homologação administrativa 2027 aguardada."
    return str(d["confirmados_esportivamente"])+'/20 clubes documentados esportivamente · '+str(d["pendentes"])+' vagas pendentes. '+admin
def document(doc,title,body):
    route=division_url(title[-1]) if title.endswith(("Série A","Série B")) else "/"+ROUTE+"/"
    return attach('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,follow"><meta name="description" content="Pré-temporada documental do Brasileirão 2027; motores matemáticos inativos."><title>'+esc(title)+' | Fórmula do GOL</title><link rel="canonical" href="'+HOST+route+'"><link rel="manifest" href="/manifest.webmanifest"><link rel="stylesheet" href="/css/br-pwa.css?v=20260923-pwa-home-install-v5"><script defer src="/js/br-pwa.js?v=20261201-sc-r5"></script><script defer src="/'+ROUTE+'/navigation.js"></script><style>'+CSS+'</style></head><body><main><h1>'+esc(title)+'</h1>'+body+'</main></body></html>').encode()
def schedule(doc,division):
    if not doc["calendar"]:return '<p>Aguardando calendário oficial. Nenhuma partida ou data estimada é apresentada.</p>'
    names={c["id"]:c["nome"] for c in doc["divisions"][division]["clubes"]}
    fixtures=[x for x in doc["calendar"]["fixtures"] if x["division"]==division]
    return '<p><a href="'+esc(doc["calendar"]["source"])+'">Fonte oficial CBF</a> · '+str(len(fixtures))+' partidas documentadas.</p><ul>'+''.join('<li>R'+str(x["round"])+' · '+esc(names[x["home"]])+' × '+esc(names[x["away"]])+' · <time datetime="'+esc(x["kickoff"])+'">'+esc(x["kickoff"])+'</time></li>' for x in fixtures)+'</ul>'
def page(doc,division):
    body=links(division)+'<nav class="season-nav" aria-label="Módulos 2027">'+''.join('<a href="#'+k+'">'+v+'</a>' for k,v in SECTIONS.items())+'</nav>'
    body+='<p>'+status(doc,division)+'</p><section id="tabela"><h2>Tabela · Série '+division+'</h2><p>Ordem alfabética · sem posições competitivas ou zonas artificiais.</p><nav class="filters" aria-label="Recortes">'+''.join('<a href="#'+k+'" data-cut="'+k+'">'+v+'</a>' for k,v in CUTS.items())+'</nav><p data-cut-caption>Geral · Nenhuma partida disputada</p>'+table_markup(doc,division)+'</section>'
    body+='<section class="panel" id="estatisticas"><h2>Estatísticas</h2><p>Aguardando início oficial. Não há notas AF-Score, AF-Player, AF-Squad ou previsões 2027.</p></section><section class="panel" id="jogos"><h2>Jogos</h2>'+schedule(doc,division)+'</section><section class="panel" id="ao-vivo"><h2>Ao vivo</h2><p>Pré-temporada · coleta esportiva 2027 inativa.</p></section><section class="panel" id="analises"><h2>Análises</h2><a href="/analises/">Arquivo editorial 2026</a> · <a href="/acuracia.html">Auditoria científica histórica</a></section><section class="panel" id="clubes"><h2>Clubes</h2><p>Identidades e origens esportivas na tabela acima. Nenhum desempenho de 2026 é atribuído a 2027.</p><a href="#tabela">Ver participantes</a></section><section class="panel" id="mais"><h2>Mais</h2><a href="/museu.html">Museu</a> · <a href="/copa2026/">Copa 2026</a> · <a href="/alertas.html">Alertas</a> · <a href="/estatisticas.html?temporada=2026#stats/sim">Simulador histórico 2026</a> · <a href="/'+ROUTE+'/manifest.json">Manifesto documental</a></section>'+pulse(doc)
    return document(doc,"Brasileirão 2027 · Série "+division,body)
def home(doc):
    body=links(None)+'<p>Conheça os clubes documentados das Séries A e B. Pré-temporada, sem projeções ou calendário fictício.</p><div class="division-grid">'+''.join('<section><h2><a href="'+division_url(k)+'">Série '+k+'</a></h2><p>'+status(doc,k)+'</p>'+table_markup(doc,k,compact=True)+'</section>' for k in ("A","B"))+'</div><section class="panel"><h2>Acervo Brasileirão 2026</h2><a href="/acervo/2026/serie-a/">Classificação, resultados, rankings e previsões preservadas</a><p><a href="/analises/">Análises e retrospectivas</a> · <a href="/acuracia.html">Auditoria científica</a> · <a href="/museu.html">Museu</a></p></section>'+pulse(doc)
    return document(doc,"Brasileirão 2027 · Pré-temporada",body)
def output_files(doc):
    return {ROUTE+"/index.html":home(doc),ROUTE+"/serie-a/index.html":page(doc,"A"),ROUTE+"/serie-b/index.html":page(doc,"B"),ROUTE+"/manifest.json":encoded(doc),ROUTE+"/navigation.js":NAV_JS.encode()}
def attach_existing(site,doc):
    # Keep the legacy R8 preview and existing deep links available, with a distinct
    # documentary entry point. Only switch the bare landing route after the gate.
    stats=site/"estatisticas.html"
    if stats.is_file():
        s=stats.read_text(encoding="utf8")
        # The historic R8 selector remains unchanged. Put only a compact
        # documentary link in the existing footer, not above the Data Pulse.
        s=s.replace(LEGACY_DOCUMENTARY_BLOCK,"")
        if LINK_ID not in s:
            marker=FOOTER_MARKER+'<div class="footer">'
            demand(s.count(marker)==1,"SL02 footer not found")
            s=s.replace(marker,marker+DOCUMENTARY_LINK+' · ',1)
        verify_documentary_link(s)
        stats.write_text(s,encoding="utf8")
    root=site/"index.html"
    if root.is_file():
        s=root.read_text(encoding="utf8")
        if doc["display_default"]==2027:
            demand(s.count(ROOT_REDIRECT)+s.count(GATED_REDIRECT)==1,"home redirect contract")
            s=s.replace(ROOT_REDIRECT,GATED_REDIRECT,1)
        else:s=s.replace(GATED_REDIRECT,ROOT_REDIRECT,1)
        root.write_text(s,encoding="utf8")
def stage(site,root=ROOT):
    doc=build(root)
    for rel,raw in output_files(doc).items():
        p=site/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(raw)
    attach_existing(site,doc)
    return doc
def verify(site,root=ROOT):
    doc=build(root)
    for rel,raw in output_files(doc).items():
        demand((site/rel).read_bytes()==raw,"staged bytes mismatch "+rel)
    if (site/"estatisticas.html").is_file():verify_documentary_link((site/"estatisticas.html").read_text(encoding="utf8"))
    if (site/"index.html").is_file():
        s=(site/"index.html").read_text()
        demand((GATED_REDIRECT in s)==(doc["display_default"]==2027),"default presentation gate mismatch")
    return doc
def remote(rel):
    suffix=rel.removesuffix("index.html") if rel.startswith(ROUTE+"/") and rel.endswith("/index.html") else rel
    req=Request(HOST+"/"+suffix,headers={"Cache-Control":"no-cache","Accept-Encoding":"identity","User-Agent":"FDG-SC-R4/1"})
    with urlopen(req,timeout=30) as r:
        demand(r.status==200 and r.geturl()==HOST+"/"+suffix,"public identity "+rel)
        raw=r.read(4_000_001);demand(len(raw)<=4_000_000,"public size cap")
        return raw
def certify_public(site,root=ROOT,fetch=remote):
    doc=verify(site,root)
    for rel in (*ROUTE_PATHS,*(p for p in ("index.html","estatisticas.html") if (site/p).is_file())):
        raw=(site/rel).read_bytes()
        for attempt in range(4):
            try:
                if fetch(rel)==raw:break
                if attempt==3:raise ValueError("SC-R4 public bytes mismatch "+rel)
            except (OSError,ValueError):
                if attempt==3:raise
            time.sleep(3)
        print("SC-R4 LIVE",rel,sha(raw))
    print("SC-R4 LIVE PASS",doc["state"],"display",doc["display_default"],"8 repository pins; models inactive")
    return doc
def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",nargs="?",default="stage",choices=("stage","verify","public"))
    p.add_argument("--site-root",type=Path,required=True)
    a=p.parse_args()
    print("SC-R4:",{"stage":stage,"verify":verify,"public":certify_public}[a.action](a.site_root)["state"])
if __name__=="__main__":main()
