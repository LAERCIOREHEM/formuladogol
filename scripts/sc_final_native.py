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
 PREFIX+"r38.html":("RODADA 38 · FINAL","Os dez jogos decisivos, campeão, rebaixamento e transição para 2027.",38),
 PREFIX+"retrospectiva.html":("TEMPORADA 2026 · RETROSPECTIVA","Campanhas, rankings, estatísticas e cobertura documental do Brasileirão.",None),
 PREFIX+"auditoria.html":("AF-PREVISÃO · AUDITORIA FINAL","Acertos, erros, calibração e referências na coorte de previsões pré-jogo comprovadas.",None),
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
                "jogos_pendentes":0,"origem_editorial":"FDG-SC-FINAL-R1","factual_revision":doc["factual_revision"]}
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

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--site-root",type=Path,required=True)
    print("FDG-SC-FINAL-R1 native closing articles:",integrate(p.parse_args().site_root))
