"""SC-HF3: read-only association of published AF and factual BRA-A fixtures."""
from collections.abc import Mapping
import re

def fixture_key(g):
    if not isinstance(g, Mapping):
        return None
    def name(side):
        v=g.get(side)
        return v.get("nome") if isinstance(v,Mapping) else v
    h,a,r=name("mandante"),name("visitante"),g.get("rodada")
    if not isinstance(h,str) or not isinstance(a,str) or not h or not a or h==a or type(r) is not int or not 1<=r<=38:
        return None
    if not re.match(r"^2026-\d{2}-\d{2}T",str(g.get("data_iso") or "")) or g.get("temporada",2026)!=2026:
        return None
    if g.get("competicao_chave") not in (None,"","brasileirao") or g.get("espn_league") not in (None,"","bra.1"):
        return None
    return (2026,r,h,a)

def valid_document(doc):
    return isinstance(doc,Mapping) and doc.get("temporada")==2026 and doc.get("status")=="ok" and doc.get("versao_modelo")=="AF-Previsão 1.3" and isinstance(doc.get("jogos"),list)

def event_id(g):
    return str(g.get("event_id") or "") if isinstance(g,Mapping) else ""

def resolve_forecast(doc,g):
    if not valid_document(doc) or not isinstance(g,Mapping) or g.get("estado")!="pre" or g.get("concluido") is True or g.get("adiado") or g.get("data_definir"):
        return {}
    key,ident=fixture_key(g),event_id(g)
    if not key or not ident:return {}
    rows=[x for x in doc["jogos"] if fixture_key(x)==key]
    same_id=[x for x in doc["jogos"] if event_id(x)==ident]
    if len(rows)!=1 or len(same_id)>1 or (same_id and same_id[0] is not rows[0]):return {}
    p=rows[0];pid=event_id(p);modal=p.get("placar_modal")
    if not pid or sum(event_id(x)==pid for x in doc["jogos"])!=1 or p.get("status")!="pre_jogo" or not isinstance(modal,Mapping) or not all(type(modal.get(k)) is int and 0<=modal[k]<=99 for k in ("mandante","visitante")):
        return {}
    return p

def reconcile_flags(rows,doc):
    if not valid_document(doc):return rows
    # Only reconcile the existing derived flag for scheduled R38 cards.
    # Documentary overrides must not add fields to unrelated/LIVE/FINAL records.
    return [
        {**g,"probabilidades_disponiveis":bool(resolve_forecast(doc,g))}
        if g.get("competicao_chave")=="brasileirao" and g.get("rodada")==38
        and g.get("estado")=="pre" and g.get("concluido") is not True
        and "probabilidades_disponiveis" in g else g
        for g in rows
    ]
