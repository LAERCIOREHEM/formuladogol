#!/usr/bin/env python3
"""SC-R2 candidate artifact builder. Offline; never writes public data in checkout."""
from __future__ import annotations
import argparse
import csv
import hashlib
import html
import json
import math
import sys
from pathlib import Path
from collections import defaultdict
from sc_r2_analytics import build as audit_build, ROOT
from af_season_freeze import read, key, inspect, CBF_URL
from gerar_acuracia_placares_e4 import build as e4_build
from gerar_acuracia_af_previsao import build_timelines

SL02 = ROOT / "research/fdg2027/sl02-release"
sys.path.insert(0, str(SL02))
from afp_r4_public import validate_r4
from afp_r5_public import project as project_r5

PLAYER = "research/fdg2027/afp-r4-final/approved-ranking.json"
CERT = "research/fdg2027/afp-r4-final/approved-release.json"
SQUAD = "research/fdg2027/sl02-release/afp-r5-squad.json"
E4 = "dados-br/acuracia-placares-af-2026.json"
SOURCES = ["dados-br/ranking-desempenho.json","dados-br/auditoria-ranking-desempenho.json",
           "dados-br/estatisticas-competicao.json","dados-br/lideres-jogadores.json",
           "dados-br/auditoria-reconciliacao-publicos.json",PLAYER,CERT,SQUAD,E4]

def ranks(rows, field, target):
    valid = sorted((r for r in rows if r.get(field) is not None), key=lambda r:-r[field])
    for r in rows:
        r[target] = 1+sum(x[field]>r[field] for x in valid) if r.get(field) is not None else None
    return sorted(rows,key=lambda r:(r[target] is None,r[target] or 0,str(r.get("name",r.get("time","")))))

def rankings(root, table, finals):
    raw=(root/PLAYER).read_bytes()
    validate_r4(raw,read(root,CERT))
    projected=json.loads(project_r5(raw,read(root,SQUAD)))
    players=projected["seasons"]["2026"]["rows"]
    players=ranks(players,"rating","rank_geral")
    squad=projected["squad"]
    sq=ranks(squad["rows"],"rating","rank_squad")
    score=read(root,SOURCES[0]); audit=read(root,SOURCES[1])
    clubs={r["time"]:r for r in table}
    current=score["ranking"]
    if len(current)!=20 or {r["time"] for r in current}!=set(clubs) or {r["club"] for r in sq}!=set(clubs):
        raise ValueError("Ranking clubs do not reconcile")
    for r in current:
        if not isinstance(r["score"],(int,float)) or not math.isfinite(r["score"]) or not 0<=r["score"]<=100:
            raise ValueError("Invalid AF-Score")
    score_ready=(finals==380 and audit.get("total_com_estatisticas")==380 and
                 all(r["jogos"]==clubs[r["time"]]["jogos"] and r["pontos"]==clubs[r["time"]]["pontos"]
                     and r["gp"]==clubs[r["time"]]["gp"] and r["gc"]==clubs[r["time"]]["gc"]
                     and r["metricas"]["jogos_com_boxscore"]==38 for r in current))
    collective=ranks([{k:r[k] for k in ("time","score","ataque","defesa","dominio","eficiencia","disciplina","jogos")} for r in current],"score","rank_score")
    by_squad={x["club"]:x for x in sq}
    compare=[{"time":x["time"],"pos_tabela":clubs[x["time"]]["pos"],"rank_score":x["rank_score"],
              "af_score":x["score"],"rank_squad":by_squad[x["time"]]["rank_squad"],
              "af_squad":by_squad[x["time"]]["rating"],
              "diferenca_rank_score_tabela":x["rank_score"]-clubs[x["time"]]["pos"]} for x in collective]
    return {"af_score":{"state":"COMPLETE_DATA" if score_ready else "PARTIAL","source_date":score["atualizado_em"],
                        "boxscore_games":audit["total_com_estatisticas"],"rows":collective},
            "af_player":{"state":"PARTIAL_EXPERIMENTAL","source_date":projected["as_of"],
                         "coverage":projected["seasons"]["2026"]["coverage"],"rows":players,
                         "rated":sum(p["rating"] is not None for p in players),"total":len(players),
                         "note":"Notas R5 preservadas; faixas de minutos, confiança e cobertura não são intervalos estatísticos; identidade não integralmente reconciliada."},
            "af_squad":{"state":"PARTIAL_EXPERIMENTAL","source_date":squad["as_of"],"rows":sq,
                        "note":"Média R5 validada por passagem e minutos conhecidos; não reponderar por clube atual nem imputar minutos."},
            "compare":compare,"note":"Comparar posições, não subtrair notas de escalas metodologicamente distintas. Não afirmar completude do AFP-R6."}

def supplements(root, finals):
    competition=read(root,SOURCES[2]); leaders=read(root,SOURCES[3]); attendance=read(root,SOURCES[4])
    ids={str(f["event_id"]) for f in finals}
    valid=[r for r in attendance["por_partida"] if str(r.get("event_id")) in ids and r.get("estado")=="CONFIRMADO"]
    if len({str(r["event_id"]) for r in valid})!=len(valid):
        raise ValueError("Duplicate attendance")
    public=[r for r in valid if isinstance(r.get("publico_presente"),(int,float)) and r["publico_presente"]>=0]
    income=[r for r in valid if isinstance(r.get("renda"),(int,float)) and r["renda"]>=0]
    coverage={"publico":{"n":len(public),"total":len(ids),"soma":sum(r["publico_presente"] for r in public)},
              "renda":{"n":len(income),"total":len(ids),"soma":round(sum(r["renda"] for r in income),2)}}
    seq=defaultdict(list)
    ordered=sorted(finals,key=lambda f:(str(f.get("data_iso") or ""),str(f["event_id"])))
    for f in ordered:
        _,a,b=key(f); h,v=f["placar_mandante"],f["placar_visitante"]
        seq[a].append("V" if h>v else "E" if h==v else "D")
        seq[b].append("V" if v>h else "E" if h==v else "D")
    def longest(values, allowed):
        best=run=0
        for x in values:
            run=run+1 if x in allowed else 0;best=max(best,run)
        return best
    streaks={club:{label:longest(values,allowed) for label,allowed in
              (("vitorias","V"),("invencibilidade","VE"),("sem_vencer","ED"),("derrotas","D"))} for club,values in seq.items()}
    factual_goals=sum(f["placar_mandante"]+f["placar_visitante"] for f in finals)
    max_goals=max((f["placar_mandante"]+f["placar_visitante"] for f in finals),default=0)
    max_margin=max((abs(f["placar_mandante"]-f["placar_visitante"]) for f in finals),default=0)
    records={label:[{"rodada":f["rodada"],"mandante":key(f)[1],"visitante":key(f)[2],
                       "placar":[f["placar_mandante"],f["placar_visitante"]]} for f in finals if fn(f)==maximum]
             for label,fn,maximum in (("mais_gols",lambda f:f["placar_mandante"]+f["placar_visitante"],max_goals),
                                      ("maior_margem",lambda f:abs(f["placar_mandante"]-f["placar_visitante"]),max_margin))}
    return {"coverage":coverage,"gols":factual_goals,"streaks":dict(streaks),"records":records,
            "competition_summary":competition["resumo"],"source_date":competition["atualizado_em"],
            "leaders":{"state":"SOURCE_REPORTED","coverage":leaders["completude"],"date":leaders["atualizado_em"],
                       "artilharia":[{k:r.get(k) for k in ("nome","time","gols","jogos","media_por_jogo")} for r in leaders["artilharia"]],
                       "assistencias":[{k:r.get(k) for k in ("nome","time","assistencias","jogos","media_por_jogo")} for r in leaders["assistencias"]]},
            "pending":[k for k,v in coverage.items() if v["n"]!=v["total"]]}

def position_audit(root, table, official):
    if not official:
        return {"state":"WAITING_OFFICIAL_FINAL","milestones":[]}
    # History is byte-pinned at SC-R1 before R38, no new probabilities.
    timelines=build_timelines(read(root,"dados-br/historico-probabilidades.json"))
    actual={r["time"]:r for r in table}
    groups=defaultdict(list)
    for club, rows in timelines.items():
        if club not in actual:continue
        latest={r["jogos_atuais"]:r for r in rows if 1<=r["jogos_atuais"]<=37}
        for games,r in latest.items():
            groups[games].append((actual[club],r))
    output=[]
    for games,pairs in sorted(groups.items()):
        row={"apos_jogos":games}
        for name,forecast,observed in (("posicao","posicao_media_estimada","pos"),("pontos","pontos_projetados","pontos")):
            errs=[abs(float(r[forecast])-a[observed]) for a,r in pairs if isinstance(r.get(forecast),(int,float)) and math.isfinite(r[forecast])]
            row[name]={"n":len(errs),"mae":sum(errs)/len(errs) if errs else None}
        output.append(row)
    return {"state":"FROZEN_HISTORY_EVALUATED","milestones":output,
            "note":"Histórico íntegro no congelamento pré-R38; marcos por jogos do clube, não estimativa independente de 20 clubes; anterioridade individual do snapshot não certificada por este componente."}

def dossier(root=ROOT):
    a=audit_build(root); e4=e4_build(root)
    if e4!=read(root,E4):raise ValueError("E4 stale or not reproducible")
    f=read(root,"resultados.json")["resultados"]
    table=a["classification"]; s=supplements(root,f)
    r=rankings(root,table,len(f))
    return {"schema":1,"season":2026,"state":"CANDIDATE_ONLY","official_closure":a["official_closure"],
            "documentary_coverage_ready":a["documentary_coverage_ready"],
            "factual_revision":a["factual_revision"],"forecast_revision":a["forecast_revision"],
            "sources":{p:hashlib.sha256((root/p).read_bytes()).hexdigest() for p in SOURCES},
            "coverage":a["coverage"],"classification":table,"cuts":a["statistical_cuts"],
            "metrics":a["metrics"],"by_round":a["by_round"],"by_club":a["by_club"],"by_model":a["by_model_version"],
            "methodology":a["methodology"],"position_audit":position_audit(root,table,a["official_closure"]),
            "supplements":s,"rankings":r,"r38":[{"mandante":key(x)[1],"visitante":key(x)[2],
                     "placar":[x["placar_mandante"],x["placar_visitante"]]} for x in f if x["rodada"]==38]}

def esc(x):return html.escape(str(x))
def fmt(x):return "—" if x is None else f"{x:.4f}".rstrip("0").rstrip(".").replace(".",",") if isinstance(x,float) else str(x)
def table(headers, rows):
    return '<div class="scroll"><table><thead><tr>'+''.join('<th scope="col">'+esc(x)+'</th>' for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(fmt(x))+'</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'
CSS="""*{box-sizing:border-box}body{margin:0;font:16px/1.55 system-ui,sans-serif;color:#203747;background:#f3f6f7}main{max-width:1120px;margin:auto;padding:24px 16px}header{border-bottom:3px solid #12663d;margin-bottom:24px}h1{font-size:clamp(22px,4vw,36px);line-height:1.15;overflow-wrap:anywhere}p{max-width:90ch}h2{overflow-wrap:anywhere}h2{font-size:22px;margin-top:32px}nav{display:flex;gap:12px;flex-wrap:wrap}a{color:#12655e}section,.scroll{background:white;border:1px solid #cbd5e1;border-radius:10px;padding:14px;margin:12px 0}.scroll{overflow:auto;max-width:100%}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{text-align:left;padding:8px 10px;border-bottom:1px solid #cbd5e1;white-space:normal;min-width:72px}.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,190px),1fr));gap:12px}.kpis section{margin:0}.value{font-size:30px;font-weight:700}.bar{height:12px;background:#d9e4ed;border-radius:8px;overflow:hidden}.bar span{display:block;height:100%;background:#15776d}.notice{border-left:4px solid #bb7900;padding:12px}.chart{width:100%;max-width:540px;height:auto}svg text{fill:currentColor}svg .axis{stroke:currentColor;opacity:.65}svg .ideal{stroke:#82909e;stroke-dasharray:4 4}svg circle{fill:#15776d;stroke:white;stroke-width:1}html[data-fdg-release-theme=dark] body{color:#e6eff8;background:#101b2a}html[data-fdg-release-theme=dark] body section,html[data-fdg-release-theme=dark] body .scroll{background:#17283b;border-color:#3a4a5b}html[data-fdg-release-theme=dark] body th,html[data-fdg-release-theme=dark] body td{border-color:#3a4a5b}html[data-fdg-release-theme=dark] body a{color:#7ce1cf}html[data-fdg-release-theme=dark] body svg circle{fill:#7ce1cf} @media(prefers-color-scheme:dark){html:not([data-fdg-release-theme=light]) body{color:#e6eff8;background:#101b2a}html:not([data-fdg-release-theme=light]) body section,html:not([data-fdg-release-theme=light]) body .scroll{background:#17283b;border-color:#3a4a5b}html:not([data-fdg-release-theme=light]) body a{color:#7ce1cf}}"""
def page(title, body, preview, slug):
    mode="PRÉVIA INTERNA — temporada ainda não certificada" if preview else "Brasileirão 2026 · fechamento oficial reconciliado"
    robots='<meta name="robots" content="noindex,nofollow">' if preview else '<link rel="canonical" href="https://formuladogol.com.br/'+slug+'">'
    links=' · '.join('<a href="'+url+'">'+label+'</a>' for url,label in
                    (("painel.html","Painel"),("r38.html","Rodada 38"),("retrospectiva.html","Retrospectiva"),("auditoria.html","Auditoria")))
    return '<!doctype html><html lang="pt-BR"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'+robots+'<title>'+esc(title)+' | Fórmula do GOL</title><meta name="description" content="'+esc(title+' — evidências, cobertura e metodologia do Brasileirão 2026')+'"><style>'+CSS+'</style><body><main><header><strong>FÓRMULA DO GOL / 2026</strong><h1>'+esc(title)+'</h1><p class="notice">'+mode+'</p><nav>'+links+'</nav></header>'+body+'<footer><p>Fonte esportiva: <a href="'+CBF_URL+'">CBF</a> · registros auditados e dados derivados do Fórmula do GOL. Sem imagens de terceiros.</p></footer></main></body></html>'
def calibration(m):
    out=""
    for name,bins in m["calibracao_ved"].items():
        dots="".join(f'<circle cx="{30+b["previsto_pct"]*2.4:.2f}" cy="{270-b["observado_pct"]*2.4:.2f}" r="{min(8,3+math.sqrt(b["amostra"])/3):.2f}"><title>n={b["amostra"]}</title></circle>' for b in bins)
        out+='<section><h3>'+esc(name)+'</h3><svg class="chart" viewBox="0 0 310 305" role="img" aria-label="Calibração: probabilidade prevista no eixo X, frequência observada no eixo Y"><path class="axis" d="M30 30V270H270" fill="none"/><path class="ideal" d="M30 270L270 30"/>'+dots+'<text x="10" y="25">100%</text><text x="250" y="290">100%</text><text x="125" y="300">Previsto</text></svg>'+table(["Faixa %","n","Previsto %","Observado %","IC95%"],[(b["faixa_pct"],b["amostra"],b["previsto_pct"],b["observado_pct"],b["ic95_wilson_pct"]) for b in bins])+'</section>'
    return out
def scientific(d):
    m=d["metrics"]; c=d["coverage"]; b=m["benchmark_empirico_coorte_comum"]
    def k(label,val):return '<section><small>'+esc(label)+'</small><div class="value">'+esc(fmt(val))+'</div></section>'
    return '<p>Somente previsões pré-jogo comprovadas; '+esc(c["documented_predictions"])+' de '+esc(c["factual_finals"])+' resultados. Não representa amostra aleatória.</p><div class="kpis">'+''.join(k(x,y) for x,y in [
        ("V/E/D agregado (%)",m["taxa_ved_top1_pct"]),("V/E/D modal (%)",m["ved_modal"]["taxa_pct"]),
        ("Placar exato (%)",m["taxa_placar_exato_pct"]),("Top 3 (%)",m["taxa_top3_pct"]),
        ("Brier / 3",m["brier_multiclasse_div3"]),("Log Loss",m["log_loss"])])+'</div><h2>Acertos e erros</h2>'+table(["Indicador","Acertos","Avaliáveis","Erros"],[
        ("V/E/D agregado",m["acertos_ved_top1"],m["previsoes_ved_top1_avaliaveis"],m["previsoes_ved_top1_avaliaveis"]-m["acertos_ved_top1"]),
        ("Placar exato",m["placares_exatos"],m["jogos"],m["jogos"]-m["placares_exatos"]),
        ("Top 3",m["top3_confirmados"],m["jogos"],m["jogos"]-m["top3_confirmados"])])+'<h2>Referências na mesma coorte</h2>'+table(["Referência","n","Brier","Log Loss"],[
        ("AF — todos",m["jogos"],m["brier_multiclasse_div3"],m["log_loss"]),("Uniforme",m["jogos"],m["benchmark_uniforme"]["brier"],m["benchmark_uniforme"]["log_loss"]),
        ("AF — coorte empírica",b["amostra"],b["brier_af"],b["log_loss_af"]),("Empírica anterior",b["amostra"],b["brier_referencia"],b["log_loss_referencia"])])+'<h2>Calibração</h2>'+calibration(m)+'<h2>Erro de gols e classificação</h2><p>MAE gols por equipe: '+esc(fmt(m["erro_absoluto_medio_gols_por_equipe"]))+' · total: '+esc(fmt(m["erro_absoluto_medio_total_gols"]))+'</p><p>'+esc(d["position_audit"]["state"])+'</p>'+table(["Jogos do clube","n posição","MAE posição","n pontos","MAE pontos"],[(r["apos_jogos"],r["posicao"]["n"],r["posicao"]["mae"],r["pontos"]["n"],r["pontos"]["mae"]) for r in d["position_audit"]["milestones"]])+'<h2>Evolução por rodada</h2>'+table(["Rodada","n","V/E/D %","Brier","Log Loss"],[(r,x["jogos"],x["taxa_ved_top1_pct"],x["brier_multiclasse_div3"],x["log_loss"]) for r,x in sorted(d["by_round"].items(),key=lambda x:int(x[0]))])+'<h2>Por clube</h2>'+table(["Clube","n","V/E/D %","Brier"],[(r,x["jogos"],x["taxa_ved_top1_pct"],x["brier_multiclasse_div3"]) for r,x in d["by_club"].items()])+'<h2>Por versão</h2>'+table(["Versão","n","Brier","Log Loss"],[(r,x["jogos"],x["brier_multiclasse_div3"],x["log_loss"]) for r,x in d["by_model"].items()])+'<h2>Exclusões e limitações</h2>'+table(["Motivo","n"],c["exclusions"].items())+''.join('<p><strong>'+esc(k)+':</strong> '+esc(v)+'</p>' for k,v in d["methodology"].items())
def retrospective(d):
    r=d["rankings"]; s=d["supplements"]; t=d["classification"]
    text=('<p>Campeão confirmado: '+esc(t[0]["time"])+'. Rebaixados: '+esc(", ".join(x["time"] for x in t[-4:]))+'.</p>') if d["official_closure"] else '<p>Campeão e rebaixamentos finais aguardam reconciliação oficial neste pacote.</p>'
    text+='<p>Gols observados: '+esc(s["gols"])+' · Público e renda: cobertura explícita; não estimar dados ausentes.</p>'+table(["Clube","P","J","V","E","D","GP","GC"],[(x["time"],x["pontos"],x["jogos"],x["vitorias"],x["empates"],x["derrotas"],x["gp"],x["gc"]) for x in t])
    text+='<h2>Rankings comparados</h2><p>'+esc(r["af_player"]["state"])+' — '+esc(r["af_player"]["source_date"])+'. '+esc(r["note"])+'</p>'+table(["Clube","Tabela","AF-Score posição","AF-Score","AF-Squad posição","AF-Squad"],[(x["time"],x["pos_tabela"],x["rank_score"],x["af_score"],x["rank_squad"],x["af_squad"]) for x in r["compare"]])
    text+='<h2>AF-Player geral e por posição</h2><p>'+esc(r["af_player"]["note"])+'</p>'+table(["Geral","Atleta","Clube","Posição","Rank posição","Nota","Faixa minutos","Confiança"],[(x["rank_geral"],x["name"],x["club"],x["position"],x["position_rank"],x["rating"],x["minute_band"],x["confidence"]) for x in r["af_player"]["rows"]])
    text+='<h2>Artilharia e assistências</h2>'+table(["Atleta","Clube","Gols"],[(x["nome"],x["time"],x["gols"]) for x in s["leaders"]["artilharia"][:20]])+table(["Atleta","Clube","Assistências"],[(x["nome"],x["time"],x["assistencias"]) for x in s["leaders"]["assistencias"][:20]])+'<h2>Complementos</h2>'+table(["Indicador","Cobertura","Soma"],[(k,f'{x["n"]}/{x["total"]}',x["soma"]) for k,x in s["coverage"].items()])
    return text
def render(d, target, preview=True):
    if not preview and not d["official_closure"]:raise ValueError("CBF gate required")
    target.mkdir(parents=True,exist_ok=True)
    r38=('<p>Resultados definitivos da rodada, reconciliados com a tabela oficial.</p>'+table(["Mandante","Placar","Visitante"],[(x["mandante"]," × ".join(map(str,x["placar"])),x["visitante"]) for x in d["r38"]])) if d["official_closure"] else '<p>Aguardando dez resultados FINAL e prova CBF. Nenhum fato futuro será antecipado.</p>'
    docs={"painel.html":("Painel científico",scientific(d)+"<h2>Exportação agregada</h2><a href='metricas.csv'>CSV</a> · <a href='metricas.json'>JSON</a>"),
          "r38.html":("Rodada 38 — os fatos decisivos",r38),
          "retrospectiva.html":("Retrospectiva do Brasileirão 2026",retrospective(d)),
          "auditoria.html":("AF-Previsão 2026 — acertos, erros e aprendizados",scientific(d))}
    for name,(title,body) in docs.items():
        (target/name).write_text(page(title,body,preview,"analises/2026/"+name),encoding="utf-8")
    export={"coverage":d["coverage"],"metrics":d["metrics"],"by_round":d["by_round"],"methodology":d["methodology"],"official_closure":d["official_closure"]}
    (target/"metricas.json").write_text(json.dumps(export,ensure_ascii=False,sort_keys=True,allow_nan=False),encoding="utf-8")
    with (target/"metricas.csv").open("w",encoding="utf-8",newline="") as file:
        writer=csv.writer(file);writer.writerow(["rodada","n","brier_div3","log_loss"])
        for r,x in sorted(d["by_round"].items(),key=lambda x:int(x[0])):writer.writerow([r,x["jogos"],x["brier_multiclasse_div3"],x["log_loss"]])
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(target.iterdir()) if p.is_file() and p.name!="manifest.json"}
    manifest={"season":2026,"state":"PREVIEW" if preview else "FINAL_CANDIDATE","factual_revision":d["factual_revision"],
              "forecast_revision":d["forecast_revision"],"sources":d["sources"],"files":hashes,
              "publication_authorized":False,"delivery":"NOT_SENT"}
    (target/"manifest.json").write_text(json.dumps(manifest,sort_keys=True,ensure_ascii=False),encoding="utf-8")
    return manifest
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--output",type=Path,required=True);p.add_argument("--preview",action="store_true");a=p.parse_args()
    target=a.output.resolve()
    if target==ROOT or ROOT in target.parents:raise ValueError("Candidate output must be outside checkout")
    d=dossier()
    if not a.preview and (not d["official_closure"] or not d["documentary_coverage_ready"]):raise ValueError("Official and scientific gates required")
    m=render(d,target,a.preview)
    print(json.dumps({"coverage":d["coverage"],"rankings":{k:v["state"] for k,v in d["rankings"].items() if isinstance(v,dict)},"complements":d["supplements"]["coverage"],"manifest":m},ensure_ascii=False))
if __name__=="__main__":main()
