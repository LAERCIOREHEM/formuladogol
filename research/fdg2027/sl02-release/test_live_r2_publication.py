"""Regression: ordinary data pushes must never re-enter structural safe-window preflight."""
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from visual_guard import is_visual,MODE,PREFIX
from public_browser import guard
from datetime import datetime
from zoneinfo import ZoneInfo
root=Path(__file__).resolve().parents[3]
wf=(root/".github/workflows/deploy.yml").read_text()
assert '[ "$visual_change" = true ] && [ "$visual_only" = false ] && git merge-base' in wf
assert '\"sl02-cf-r2-1\" not in html' not in wf
assert 'data-fdg-editorial-id="continentais-2026-final-brasileiros"' in wf
assert "FDG Data Pulse E" in wf and "Validar LiveState ESPN compartilhado" in wf
mode={"schema":1,"mode":"sl02","season":2026}
assert not is_visual({"resultados.json","dados-br/lideres-jogadores.json"},mode,mode)
assert is_visual({PREFIX+"app.js",PREFIX+"test_live_r2_browser.py",PREFIX+"test_live_r2_publication.py","docs/implementation-contracts/FDG-LIVE-R2.json",".github/workflows/deploy.yml"},mode,mode)
assert not is_visual({PREFIX+"app.js",MODE},mode,mode)
assert not is_visual({PREFIX+"app.js","resultados.json"},mode,mode)
now=datetime(2026,11,29,17,0,tzinfo=ZoneInfo("America/Sao_Paulo"))
agenda={"periodo":{"inicio":"2026-11-29T00:00:00-03:00","fim":"2026-12-31T23:59:59-03:00"},"integridade_continental":{"status":"ok"},"jogos":[]}
try:guard(agenda,{"jogos":[{"event_id":"fixture","estado":"in","data_iso":"2026-11-29T16:00"}]},{"concluidos":379,"restantes":1},now)
except AssertionError:pass
else:raise AssertionError("Structural window weakened")
print("LIVE-R2 publication contract PASS: structural guard remains; ordinary data excluded")
