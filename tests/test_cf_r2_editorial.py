"""CF-R2: exclusive qualification route is not a championship outcome."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import gerar_analise_continental as e
from copy import deepcopy
e._continental_snapshots_state_hash_lightweight=lambda:"verified"
def row(name,total,route):
    return {"clube":name,"probabilidades_detalhes":{"libertadores":{"percentual_estimado":total,"simulacoes":2000000,"ocorrencias":int(total*20000)}},"decomposicao_chances":{"libertadores":{"vias":{"via_titulo_libertadores":{"percentual_estimado":route,"possivel_estruturalmente":bool(route)}}}}}
s={"libertadores":{"eventos":[{"fase_ordem":900,"concluido":True,"estado":"post","vencedor":"Palmeiras"}]}}
t=[{"fase_ordem":900,"competicao":"libertadores","br_classificados":["Palmeiras"],"brasileiros":["Palmeiras"]}]
p={"integracao_continental":{"hash_snapshots":"verified"},"clubes":[row("Palmeiras",100,0)]}
e.validate_probability_alignment(s,t,p)
for mode in ("wrong_total","wrong_champion","old_hash","unfinished"):
    a,b=deepcopy(s),deepcopy(p)
    if mode=="wrong_total":b["clubes"][0]=row("Palmeiras",99,0)
    elif mode=="wrong_champion":a["libertadores"]["eventos"][0]["vencedor"]="Estudiantes"
    elif mode=="old_hash":b["integracao_continental"]["hash_snapshots"]="old"
    else:a["libertadores"]["eventos"][0]["concluido"]=False
    try:e.validate_probability_alignment(a,t,b)
    except e.ContinentalEditorialError:pass
    else:raise AssertionError(mode)
print("CF-R2 final editorial: exclusive route overlap accepted, wrong facts rejected")
