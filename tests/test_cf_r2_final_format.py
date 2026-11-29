"""Final-format contract with positive and negative fixtures."""
import sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from validar_artefatos_analises import validate_continental_match_format
from copy import deepcopy

def card(comp, final=True):
    legs = '<div class="analysis-cup-leg"><span>Partida única</span></div>' if final else '<div class="analysis-cup-leg"><span>Partida 1 de 2</span></div><div class="analysis-cup-leg"><span>Partida 2 de 2</span></div>'
    return '<article class="analysis-cup-tie"><header>'+comp+'</header><span>'+('PLACAR FINAL' if final else 'AGREGADO')+'</span>'+legs+'<footer><strong>Campeão: A</strong><span>Vice-campeão: B</span></footer></article>'
meta={"slug":"continentais-2026-final-brasileiros.html","fase_encerrada":"Final","fase_seguinte":"Encerramento","confrontos":2,"jogos_concluidos":2,"jogos_pendentes":0}
final=card("Libertadores")+card("Sul-Americana")
validate_continental_match_format(meta,final)
old={**meta,"fase_encerrada":"Semifinais","jogos_concluidos":4}
validate_continental_match_format(old,card("Libertadores",False)+card("Sul-Americana",False))
for m,s in [(meta,card("Libertadores",False)+card("Sul-Americana")), (meta,final.replace("Campeão: A","Classificado: A")), (meta,card("Libertadores")*2),(meta,final.replace("Partida única","Partida")),({**meta,"jogos_concluidos":4},final),(old,final)]:
    try:validate_continental_match_format(m,s)
    except AssertionError:pass
    else:raise AssertionError("Malformed continental format accepted")
print("Continental format PASS: two single-game finals, historic two-leg contract preserved")
