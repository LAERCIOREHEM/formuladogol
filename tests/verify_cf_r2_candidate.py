import json, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.reconciliar_af_continental import validate_continental_transaction, verify_consistency
def load(path):return json.loads((ROOT/path).read_text())
snaps,h=validate_continental_transaction()
assert verify_consistency(h)["ok"]
p=load("dados-br/probabilidades-brasileirao.json")
audit=load("dados-br/auditoria-probabilidades.json")
assert p["simulacao"]["quantidade"]==2000000 and len(p["clubes"])==20
assert p["titulo_matematico_2026"]["campeao"]=="Flamengo"
assert p["titulo_matematico_2026"]["confirmado"]
assert p["hash_entrada"]==audit["hash_entrada"]
assert audit["integracao_continental"]["competicoes"]["libertadores"]["campeao"]=="Palmeiras"
assert audit["integracao_continental"]["competicoes"]["sul_americana"]["campeao"]=="Boca Juniors"
for team in p["clubes"]:
    d=team["probabilidades_detalhes"];q=team["probabilidades_pct"]
    assert abs(sum(q[k] for k in ("libertadores","sul_americana","sem_competicao_continental"))-100)<1e-6
    for k in ("libertadores","sul_americana","sem_competicao_continental"):
        if d[k]["certeza_estrutural"]:assert d[k]["ocorrencias"]==2000000 and d[k]["exibicao"]=="100%"
        if d[k]["impossivel_estruturalmente"]:assert d[k]["ocorrencias"]==0 and d[k]["exibicao"]=="0%"
b=next(t for t in p["clubes"] if t["clube"]=="Bahia")
assert b["probabilidades_pct"]["libertadores"]==100
assert b["probabilidades_pct"]["sul_americana"]==0
assert b["probabilidades_detalhes"]["libertadores"]["certeza_estrutural"]
assert b["probabilidades_detalhes"]["sul_americana"]["impossivel_estruturalmente"]
print("CF-R2 certified 2,000,000 scenarios, all 20 clubs, Bahia 100/0, Flamengo title")
