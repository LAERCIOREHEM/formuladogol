#!/usr/bin/env python3
"""SC-R4 documentary roster and isolated preseason views. Offline, no AF engine."""
from __future__ import annotations
import argparse
import hashlib
import html
import json
import subprocess
import unicodedata
from pathlib import Path
from af_season_freeze import ROOT, OFFICIAL_PROOF, CBF_URL, inspect, read, standings_projection, factual_revision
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

def demand(ok,message):
    if not ok: raise ValueError("SC-R4: "+message)

def git(root,*args):
    return subprocess.check_output(["git","-C",str(root),*args],stderr=subprocess.DEVNULL)

def sha(raw): return hashlib.sha256(raw).hexdigest()
def encoded(x): return (json.dumps(x,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+"\n").encode()
def sortkey(x): return unicodedata.normalize("NFKD",x).encode("ascii","ignore").decode().casefold()
def esc(x): return html.escape(str(x),quote=True)

def composition(identities, prior_a, closed, *, crest_exists):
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
                          "fontes":[SOURCES[s] for s in source],"confirmacao_esportiva":"DOCUMENTADA",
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
    closed=state["official_closure_certified"]
    official=None
    standings=[]
    if closed:
        raw=(root/OFFICIAL_PROOF).read_bytes()
        demand(raw==git(root,"show","HEAD:"+OFFICIAL_PROOF),"CBF proof not committed")
        table=read(root,"tabela.json")
        standings=[x["time"] for x in standings_projection(table)]
        official={"source":CBF_URL,"proof_sha256":sha(raw),"factual_revision":factual_revision(read(root,"resultados.json"),table)}
    divisions=composition(read(root,IDENTITY),standings,closed,crest_exists=lambda i:(root/"research/fdg2027/sl02-release"/i["escudo"].removeprefix("/sl02/")).is_file())
    return {"schema":1,"season":2027,"state":"COMPOSITION_SPORTING_COMPLETE" if closed else "WAITING_FINAL",
            "display_default":2026,"sporting_activation":False,"forecast_activation":False,"af2":"shadow","af_lineup":"off",
            "calendar_state":"AWAITING_OFFICIAL_CALENDAR","administrative_state":"AWAITING_OFFICIAL_2027_HOMOLOGATION",
            "closure_2026":state["state"],"factual_completed":state["concluded"],"forecast_state":"FROZEN",
            "forecast_revision":state["forecast_revision"],"forecast_concluded":370,"forecast_remaining":10,
            "forecast_hashes":state["sha256"],"official_a":official,
            "bc_provenance":{"source_commit":SOURCE_COMMIT,"source_path":R8,"verification_reference":"2026-11-30","sources":SOURCES},
            "divisions":divisions}

CSS="""*{box-sizing:border-box}body{margin:0;background:#f3f6fa;color:#182b40;font:16px/1.5 system-ui,sans-serif}main{max-width:1100px;margin:auto;padding:16px}h1{font-size:clamp(25px,5vw,38px)}a{color:#12655e}nav,.filters{display:flex;flex-wrap:wrap;gap:12px;margin:16px 0}.scroll{max-width:100%;overflow:auto;background:#fff;border:1px solid #cbd5e1;border-radius:10px}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}td,th{text-align:right;padding:8px;border-bottom:1px solid #cbd5e1;white-space:nowrap}td:first-child,th:first-child{text-align:left;position:sticky;left:0;background:#fff}td img{width:24px;height:24px;object-fit:contain;vertical-align:middle;margin-right:8px}small{display:block;color:inherit}button{font:inherit;padding:6px 12px}button[aria-pressed=true]{font-weight:bold;border:2px solid currentColor}@media(prefers-color-scheme:dark){body{background:#101b2a;color:#e6eff8}.scroll,td:first-child,th:first-child{background:#17283b}a{color:#7ce1cf}td,th{border-color:#3a4a5b}}html[data-fdg-release-theme=dark] body{background:#101b2a;color:#e6eff8}html[data-fdg-release-theme=dark] .scroll,html[data-fdg-release-theme=dark] td:first-child,html[data-fdg-release-theme=dark] th:first-child{background:#17283b}html[data-fdg-release-theme=dark] a{color:#7ce1cf}html[data-fdg-release-theme=light] body{background:#f3f6fa;color:#182b40}html[data-fdg-release-theme=light] .scroll,html[data-fdg-release-theme=light] td:first-child,html[data-fdg-release-theme=light] th:first-child{background:#fff}html[data-fdg-release-theme=light] a{color:#12655e}"""
def page(doc,division):
    data=doc["divisions"][division]
    rows="".join('<tr data-club-id="'+esc(c["id"])+'"><th scope="row"><img src="'+esc(c["escudo"])+'" alt="" width="24" height="24">'+esc(c["nome"])+'<small>'+esc(c["origem"])+'</small></th>'+''.join('<td>0</td>' for _ in ZERO)+'</tr>' for c in data["clubes"])
    return attach('<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,follow"><title>Brasileirão 2027 — Série '+division+' | Fórmula do GOL</title><style>'+CSS+'</style></head><body><main><h1>Brasileirão 2027 · Série '+division+'</h1><p data-sc-r4-state="'+doc["state"]+'">Pré-temporada · '+str(data["confirmados_esportivamente"])+'/20 clubes documentados esportivamente · '+str(data["pendentes"])+' vagas pendentes. Homologação administrativa 2027 aguardada.</p><nav aria-label="Temporadas e divisões"><a href="/temporadas/2027/serie-a/">Série A</a><a href="/temporadas/2027/serie-b/">Série B</a><a href="/estatisticas.html#stats/table">Temporada 2026</a><a href="/acervo/2026/serie-a/">Acervo 2026</a><a href="/museu.html">Museu</a></nav><p>Ordem alfabética, sem posições competitivas. Todos os clubes ainda têm zero partidas em 2027.</p><div class="scroll" tabindex="0" role="region" aria-label="Tabela rolável"><table><thead><tr><th scope="col">Clube</th>'+''.join('<th scope="col">'+k+'</th>' for k in ZERO)+'</tr></thead><tbody>'+rows+'</tbody></table></div><p>Calendário aguardando fonte oficial. Modelos matemáticos inativos. Previsão AF1.3 de 2026 congelada na referência 370/10.</p><p><a href="/temporadas/2027/manifest.json">Manifesto documental</a></p></main></body></html>').encode()

def stage(site,root=ROOT):
    doc=build(root)
    folder=site/ROUTE
    folder.mkdir(parents=True,exist_ok=True)
    for division in ("A","B"):
        sub=folder/("serie-"+division.lower())
        sub.mkdir(exist_ok=True)
        (sub/"index.html").write_bytes(page(doc,division))
    (folder/"manifest.json").write_bytes(encoded(doc))
    return doc

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--site-root",type=Path,required=True)
    a=p.parse_args()
    print("SC-R4 candidate:",stage(a.site_root)["state"])

if __name__=="__main__":main()
