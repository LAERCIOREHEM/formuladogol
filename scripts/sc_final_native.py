"""FDG-SC-FINAL-R1: integrate validated closing editorials into the native Pages index.
No forecast writes, external requests, notifications or source-data changes.
"""
import argparse
import hashlib
import json
from pathlib import Path

PREFIX="sc-r2-2026-"
MANIFEST=PREFIX+"manifest.json"
META={
 PREFIX+"r38.html":("RODADA 38 · FINAL","A última noite: os dez jogos, o desempate por um cartão e as quatro despedidas.",38),
 PREFIX+"retrospectiva.html":("TEMPORADA 2026 · RETROSPECTIVA","Anuário: arquibancadas, bilheterias, protagonistas, vinte clubes e recordes.",None),
 PREFIX+"auditoria.html":("AF-PREVISÃO · AUDITORIA FINAL","Os placares cravados, as zebras e a trajetória histórica das projeções.",None),
}
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def integrate(site):
    folder=site/"analises"
    path=site/"dados-br/analises.json"
    manifest=folder/MANIFEST
    if not manifest.exists():
        return 0
    doc=json.loads(manifest.read_bytes())
    if doc.get("schema")!=1 or doc.get("season")!=2026 or doc.get("state") not in ("SPORTING_RELEASE","OFFICIALLY_RECONCILED"):
        raise ValueError("Invalid final editorial manifest")
    base=json.loads(path.read_bytes())
    if base.get("schema_version",0)<2 or base.get("temporada")!=2026:
        raise ValueError("Invalid native editorial manifest")
    previous={a["slug"]:a for a in base["artigos"] if a.get("slug") in META}
    original=[a for a in base["artigos"] if a.get("slug") not in META]
    added=[]
    stamp=doc["verified_at"]
    for item in doc["artigos"]:
        slug=item["slug"]
        if slug not in META or item["url"]!="https://formuladogol.com.br/analises/"+slug or item["id_editorial"]!=slug[:-5]:
            raise ValueError("Unexpected closing article")
        raw=folder/slug
        if digest(raw)!=item["sha256"] or doc["files"].get(slug)!=item["sha256"]:
            raise ValueError("Closing article hash mismatch")
        if slug.endswith("auditoria.html") and doc["status"]["scientific"]!="CERTIFIED_COHORT":
            raise ValueError("Uncertified scientific article")
        label,summary,round_=META[slug]
        record={**item,"tipo":"sc-r2","categoria":label,"linha_fina":summary,
                "publicado_em":previous.get(slug,{}).get("publicado_em",stamp),
                "modificado_em":stamp,"jogos_concluidos":10 if round_ else 380,
                "jogos_pendentes":0,"origem_editorial":"FDG-EDITORIAL-2.0","factual_revision":doc["factual_revision"]}
        if round_:
            record["rodada"]=round_
        added.append(record)
    if len({a["slug"] for a in added})!=len(added) or not {PREFIX+"r38.html",PREFIX+"retrospectiva.html"}<={a["slug"] for a in added}:
        raise ValueError("Closing editorial cardinality")
    records=original+added
    if len({a["slug"] for a in records})!=len(records) or len({a["id_editorial"] for a in records})!=len(records):
        raise ValueError("Duplicate native editorial")
    base.update(artigos=records,total_artigos=len(records),atualizado_em=max(base.get("atualizado_em",""),stamp))
    path.write_text(json.dumps(base,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return len(added)

def verify_final(site):
    life=json.loads((site/"dados-br/season-lifecycle.json").read_bytes())
    if life["finals"]!=380 or not (life.get("sporting_release") or life["official_reconciled"]):return
    doc=json.loads((site/"analises"/MANIFEST).read_bytes())
    if doc["status"]["scientific"]!="CERTIFIED_COHORT":raise ValueError("Final science not certified")
    index=json.loads((site/"dados-br/analises.json").read_bytes())
    records={a["slug"]:a for a in index["artigos"] if a["slug"] in META}
    if set(records)!=set(META):raise ValueError("Final native editorial missing")
    for name in records:
        if records[name]["sha256"]!=digest(site/"analises"/name):raise ValueError("Native article bytes mismatch")
    metrics=json.loads((site/"analises"/(PREFIX+"metricas.json")).read_bytes())
    e4=json.loads((site/"dados-br/acuracia-placares-af-2026.json").read_bytes())
    if metrics["coverage"]["factual_finals"]!=380 or e4["escopo"]["resultados_finais_auditados"]!=380 or metrics["coverage"]["documented_predictions"]!=e4["metricas"]["jogos"]:raise ValueError("Scientific cohort mismatch")



def integrate_awards(site):
    """Register the frozen editorial edition after original closing gates, without sending mail."""
    slug="fdg-best-xi-2026.html"
    folder=site/"analises"
    page=folder/slug; data=folder/"fdg-best-xi-2026.json"
    if not page.exists() and not data.exists():return 0
    if not page.is_file() or not data.is_file():raise ValueError("Incomplete awards edition")
    edition=json.loads(data.read_bytes())
    if edition["schema"]!=1 or edition["season"]!=2026 or edition["coverage"]["eligible"]!=353 or len(edition["best"])!=11 or len({r["key"] for r in edition["best"]})!=11:raise ValueError("Invalid awards edition")
    if edition["source"]["snapshot_sha256"]!="990f4f80287ff0f838e11ccb68bd14cb1bd09144ad2f3384cc21c7382d9cd956":raise ValueError("Unexpected awards source")
    if 'data-fdg-awards="2026"' not in page.read_text(encoding="utf-8"):raise ValueError("Awards page missing marker")
    life=json.loads((site/"dados-br/season-lifecycle.json").read_bytes())
    if life["finals"]!=380:raise ValueError("Awards require final season")
    path=site/"dados-br/analises.json"; index=json.loads(path.read_bytes())
    records=[a for a in index["artigos"] if a.get("slug")!=slug and a.get("id_editorial")!="fdg-best-xi-2026"]
    stamp=json.loads((site/"dados-br/status-deploy.json").read_bytes()).get("publicado_em") or "2026-12-09T20:00:00-03:00"
    records.append({"id_editorial":"fdg-best-xi-2026","tipo":"fdg-awards","categoria":"FDG BEST XI · 2026","rotulo_menu":"BEST XI","slug":slug,"url":"https://formuladogol.com.br/analises/"+slug,"titulo":"Os melhores do Brasileirão 2026","linha_fina":"Onze protagonistas, sete clubes e disputas por décimos: os escolhidos, TOP 3 por função e metodologia.","publicado_em":stamp,"modificado_em":stamp,"jogos_concluidos":380,"jogos_pendentes":0,"sha256":digest(page),"origem_editorial":"FDG-AWARDS-R1-B"})
    index.update(artigos=records,total_artigos=len(records),atualizado_em=max(index.get("atualizado_em",""),stamp))
    path.write_text(json.dumps(index,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    archive=folder/"index.html"; raw=archive.read_text(encoding="utf-8")
    import re
    raw=re.sub(r'<section id="fdg-awards-2026-link">.*?</section>',"",raw,flags=re.S)
    if "</main>" not in raw:raise ValueError("Awards archive insertion point missing")
    block='<section id="fdg-awards-2026-link" class="analysis-card"><h2>Os melhores do Brasileirão 2026</h2><p>Troféu Fórmula do GOL: a história dos onze escolhidos, seleção 4-3-3, TOP 3 e metodologia.</p><a href="/analises/fdg-best-xi-2026.html">Conhecer a seleção da temporada</a></section>'
    archive.write_text(raw.replace("</main>",block+"</main>",1),encoding="utf-8")
    return 1

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--site-root",type=Path,required=True)
    site=p.parse_args().site_root
    print("FDG-SC-FINAL-R1 native closing articles:",integrate(site))
    verify_final(site)
    print("FDG-AWARDS-R1-B native edition:",integrate_awards(site))
