"""CF-R1: verified final is reproduced without a provider call; conflicts fail closed."""
import copy
import json
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts.atualizar_competicoes_af_previsao import COMPETITIONS, apply_confirmed_event_overrides, build_snapshot_from_normalized, validate_snapshot
from scripts.af_previsao_continental import validate_competition_snapshot_structure
def test_documental_final():
    spec=next(x for x in COMPETITIONS if x.key=="libertadores")
    data=json.loads((ROOT/"dados-br/competicoes-af-previsao/libertadores.json").read_text())
    events=copy.deepcopy(data["eventos"])
    final=next(e for e in events if e["event_id"]=="401912519")
    final.update(concluido=False,estado="pre",vencedor=None)
    final["mandante"].update(placar=0,vencedor=False)
    final["visitante"].update(placar=0,vencedor=False)
    assert apply_confirmed_event_overrides(spec,events)>=1
    assert final["concluido"] and final["estado"]=="post" and final["vencedor"]=="Palmeiras"
    assert (final["mandante"]["placar"],final["visitante"]["placar"])==(1,0)
    assert len(final["fonte_final_documental"])==2
    snapshot=build_snapshot_from_normalized(spec,events)
    validate_snapshot(snapshot,spec)
    validate_competition_snapshot_structure(snapshot)
    assert snapshot["fase_atual"]["status"]=="encerrada"
    assert snapshot["resumo"]["pendentes"]==0
    final["visitante"]["placar"]=2
    try:apply_confirmed_event_overrides(spec,events)
    except ValueError:pass
    else:raise AssertionError("conflicting result accepted")
if __name__=="__main__":
    test_documental_final()
    print("CF-R1 documentary final PASS")
