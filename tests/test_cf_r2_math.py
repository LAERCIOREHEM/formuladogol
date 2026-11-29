
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from af_matematica_libertadores import apply_g7_continental_certainty
from copy import deepcopy
def detail(n): return {"ocorrencias":n,"simulacoes":10}
def club(name, n):
    p={"libertadores":n*10,"sul_americana":100-n*10,"sem_competicao_continental":0}
    d={k:detail(v//10) for k,v in p.items()}
    return {"clube":name,"probabilidades_pct":p,"probabilidades_detalhes":d,"decomposicao_chances":{k:{"total":deepcopy(v),"vias":{"via_brasileirao":detail(v["ocorrencias"])}} for k,v in d.items()}}
cup={"eventos":[{"fase_ordem":900,"mandante":{"nome":"Palmeiras"},"visitante":{"nome":"Grêmio"}}]}
lib={"status":"ok","eventos":[{"fase_ordem":900,"concluido":True,"estado":"post","vencedor":"Palmeiras"}]}
proof={"Palmeiras":{"g4":{"certo":True}},"Bahia":{"rebaixamento":{"pior_posicao_possivel":7}},"Outro":{"rebaixamento":{"pior_posicao_possivel":8}}}
cert=lambda d,c,r:d.update(certeza_estrutural=c,exibicao="100%" if c else "0%")
teams=[club("Bahia",10),club("Outro",10)]
assert apply_g7_continental_certainty(teams,proof,cup,lib,cert)==["Bahia"]
assert teams[0]["probabilidades_detalhes"]["libertadores"]["exibicao"]=="100%"
assert "certeza_estrutural" not in teams[1]["probabilidades_detalhes"]["libertadores"]
assert apply_g7_continental_certainty([club("Bahia",9)],proof,cup,{"status":"ok","eventos":[]},cert)==[]
try: apply_g7_continental_certainty([club("Bahia",9)],proof,cup,lib,cert)
except ValueError: pass
else: raise AssertionError("Contradiction accepted")
print("CF-R2: G7 proof and fail-closed Monte Carlo PASS")
