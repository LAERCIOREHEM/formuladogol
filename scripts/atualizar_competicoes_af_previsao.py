#!/usr/bin/env python3
"""Atualiza as competições que influenciam as vagas continentais do AF-Previsão.

Fontes ESPN consultadas:
  * Copa do Brasil:          bra.copa_do_brazil
  * CONMEBOL Libertadores:   conmebol.libertadores
  * CONMEBOL Sudamericana:   conmebol.sudamericana

O script normaliza eventos, fases, placares e participantes em snapshots próprios.
Ele não calcula probabilidades; apenas fornece a camada factual usada pelo motor
integrado da Execução 2.5.

Uso:
    python scripts/atualizar_competicoes_af_previsao.py
    python scripts/atualizar_competicoes_af_previsao.py --force
    python scripts/atualizar_competicoes_af_previsao.py --strict --force
    python scripts/atualizar_competicoes_af_previsao.py --self-test
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from atualizar_espn import ALIASES, CANONICOS, normalizar  # type: ignore
except Exception:  # pragma: no cover - fallback isolado
    ALIASES = {}
    CANONICOS = []
    normalizar = None

try:
    from scripts.af_previsao_continental import (
        ContinentalDataNotReady,
        validate_competition_snapshot_structure,
    )
except ModuleNotFoundError:  # execução direta: python scripts/arquivo.py
    from af_previsao_continental import (
        ContinentalDataNotReady,
        validate_competition_snapshot_structure,
    )

BRT = ZoneInfo("America/Sao_Paulo")
SEASON = int(os.environ.get("AF_PREVISAO_TEMPORADA", "2026"))
DATA_DIR = ROOT / "dados-br" / "competicoes-af-previsao"
AUDIT_PATH = ROOT / "dados-br" / "auditoria-competicoes-af-previsao.json"
OVERRIDES_PATH = ROOT / "dados-br" / "ajustes-competicoes.json"
SNAPSHOT_SCHEMA_VERSION = 2
# HOTFIX 8: a API pública da ESPN passou a rejeitar janelas amplas (HTTP 400).
# A coleta continental usa lotes curtos e, se um lote ainda falhar, divide-o
# progressivamente até um único dia antes de desistir. Isso impede que uma
# consulta de 42 dias apague semanas inteiras de agenda futura.
# ESPN CONMEBOL rejeita intervalos com HTTP 400; o endpoint de dia único
# YYYYMMDD respondeu HTTP 200 em teste real de 20/10/2026. Um dia por
# requisição é mais barato do que subdividir repetidamente intervalos inválidos.
SCOREBOARD_WINDOW_DAYS = max(1, min(14, int(os.environ.get("AF_CONTINENTAL_ESPN_WINDOW_DAYS", "1"))))
BASE_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/scoreboard"
SUMMARY_URL = "https://site.api.espn.com/apis/site/v2/sports/soccer/{league}/summary"
API_FOOTBALL_ROOT = "https://v3.football.api-sports.io"
API_FOOTBALL_RESERVE = int(os.environ.get("API_FOOTBALL_CONTINENTAL_RESERVE", "12"))
_API_FOOTBALL_DATE_CACHE: dict[str, list[dict[str, Any]]] = {}
_API_FOOTBALL_REQUESTS = 0
_API_FOOTBALL_REMAINING: int | None = None
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json,text/plain,*/*",
    "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8",
    "Cache-Control": "no-cache",
}


@dataclass(frozen=True)
class CompetitionSpec:
    key: str
    league: str
    name: str
    filename: str
    pairing_after_current_round: str
    final_single_match: bool


COMPETITIONS = (
    CompetitionSpec(
        "copa_do_brasil",
        "bra.copa_do_brazil",
        "Copa do Brasil",
        "copa-do-brasil.json",
        "sorteio",
        True,
    ),
    CompetitionSpec(
        "libertadores",
        "conmebol.libertadores",
        "CONMEBOL Libertadores",
        "libertadores.json",
        "chave",
        True,
    ),
    CompetitionSpec(
        "sul_americana",
        "conmebol.sudamericana",
        "CONMEBOL Sudamericana",
        "sul-americana.json",
        "chave",
        True,
    ),
)


def normalize_text(value: Any) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Mn")
    text = re.sub(r"[^a-zA-Z0-9]+", " ", text).lower()
    return re.sub(r"\s+", " ", text).strip()


def parse_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(BRT)
    except ValueError:
        return None


def now_brt() -> datetime:
    return datetime.now(BRT).replace(microsecond=0)


def write_json_atomic(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    os.replace(tmp, path)


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: raiz JSON precisa ser objeto")
    return data


def apply_confirmed_event_overrides(
    spec: CompetitionSpec, events: list[dict[str, Any]]
) -> int:
    """Aplica correções públicas por event_id sobre horários ESPN provisórios."""
    if not OVERRIDES_PATH.exists():
        return 0
    payload = load_json(OVERRIDES_PATH)
    overrides = payload.get("eventos") or {}
    if not isinstance(overrides, dict):
        raise ValueError(f"{OVERRIDES_PATH}: 'eventos' precisa ser objeto")
    changed = 0
    for event in events:
        override = overrides.get(str(event.get("event_id") or ""))
        if not isinstance(override, dict):
            continue
        if str(override.get("competicao_chave") or "") != spec.key:
            continue
        for field in ("data_iso", "estadio", "mandante", "visitante"):
            if field in override and event.get(field) != override[field]:
                event[field] = copy.deepcopy(override[field])
                changed += 1
        # CF-R1: a documented final is keyed by event and both participants.
        # Never overwrite a conflicting structured final or fabricate a penalty result.
        final = override.get("resultado_final")
        if final is not None:
            sources = payload.get("fontes") or {}
            primary = str(sources.get(override.get("fonte")) or "")
            secondary = str(sources.get(final.get("fonte_confirmacao")) or "")
            home, away = event["mandante"], event["visitante"]
            h, v = final["placar_mandante"], final["placar_visitante"]
            if not (primary.startswith("https://www.cbf.com.br/") and
                    secondary.startswith("https://www.reuters.com/") and
                    event.get("fase_ordem") == final["fase_ordem"] == 900 and
                    str(home.get("espn_id")) == final["mandante_id"] and
                    str(away.get("espn_id")) == final["visitante_id"] and
                    type(h) is int and type(v) is int and min(h, v) >= 0 and h != v and
                    final["vencedor"] == (home if h > v else away).get("nome")):
                raise ValueError("CF-R1: identidade ou fonte do FINAL documental incompatível")
            if event.get("concluido") and (home.get("placar"), away.get("placar"), event.get("vencedor")) != (h, v, final["vencedor"]):
                raise ValueError("CF-R1: FINAL estruturado diverge do registro documental")
            if not event.get("concluido"):
                home.update(placar=h, vencedor=h > v)
                away.update(placar=v, vencedor=v > h)
                event.update(estado="post", concluido=True, status="Finalizado",
                             vencedor=final["vencedor"], penaltis=False, vencedor_penaltis=None)
                changed += 1
            event["fonte_final_documental"] = {"primaria": primary, "confirmacao": secondary}
        source_key = str(override.get("fonte") or "")
        event["ajuste_editorial"] = {
            "fonte": source_key,
            "url": str((payload.get("fontes") or {}).get(source_key) or ""),
        }
    return changed


def fetch_json(url: str, timeout: int = 30, attempts: int = 3) -> dict[str, Any]:
    """Busca JSON via curl-cffi/Chrome e urllib, preservando fallback duplo."""
    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        separator = "&" if "?" in url else "?"
        cache_url = f"{url}{separator}_={int(time.time())}"
        errors: list[str] = []
        try:
            from curl_cffi import requests as curl_requests  # type: ignore

            response = curl_requests.get(
                cache_url,
                impersonate="chrome",
                timeout=timeout + 5 * (attempt - 1),
                headers={
                    "Accept": HEADERS["Accept"],
                    "Accept-Language": HEADERS["Accept-Language"],
                    "Cache-Control": HEADERS["Cache-Control"],
                },
            )
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict):
                raise ValueError("resposta ESPN sem objeto JSON na raiz")
            return data
        except ImportError:
            pass
        except Exception as exc:  # noqa: BLE001
            errors.append(f"curl_cffi={type(exc).__name__}: {exc}")
            last_error = exc

        try:
            request = urllib.request.Request(cache_url, headers=HEADERS)
            with urllib.request.urlopen(request, timeout=timeout + 5 * (attempt - 1)) as response:
                charset = response.headers.get_content_charset() or "utf-8"
                data = json.loads(response.read().decode(charset, errors="replace"))
            if not isinstance(data, dict):
                raise ValueError("resposta ESPN sem objeto JSON na raiz")
            return data
        except Exception as exc:  # noqa: BLE001
            errors.append(f"urllib={type(exc).__name__}: {exc}")
            last_error = RuntimeError(" | ".join(errors))
            if attempt < attempts:
                time.sleep(2 * attempt)
    raise RuntimeError(f"falha ao buscar {url}: {last_error}")



def _api_football_team_token(value: Any) -> str:
    """Normaliza nomes ESPN/API-Football para pareamento conservador."""
    token = normalize_text(value)
    aliases = {
        "liga de quito": "ldu quito",
        "ldu de quito": "ldu quito",
        "ldu quito": "ldu quito",
        "estudiantes de la plata": "estudiantes",
        "estudiantes la plata": "estudiantes",
        "estudiantes l p": "estudiantes",
        "atletico mg": "atletico mineiro",
        "atletico mineiro": "atletico mineiro",
        "cienciano del cusco": "cienciano",
        "cienciano": "cienciano",
        "independiente del valle": "independiente del valle",
        "montevideo city torque": "montevideo city torque",
        "city torque": "montevideo city torque",
    }
    return aliases.get(token, token)


def _api_football_name_similarity(left: Any, right: Any) -> float:
    a = _api_football_team_token(left)
    b = _api_football_team_token(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    ac = a.replace(" ", "")
    bc = b.replace(" ", "")
    if ac == bc:
        return 1.0
    if min(len(ac), len(bc)) >= 5 and (ac in bc or bc in ac):
        return 0.94
    aa = {item for item in a.split() if len(item) >= 2}
    bb = {item for item in b.split() if len(item) >= 2}
    union = aa | bb
    return (len(aa & bb) / len(union)) if union else 0.0


def _api_football_pair_score(row: dict[str, Any], event: dict[str, Any]) -> tuple[float, float]:
    teams = row.get("teams") or {}
    api_home = ((teams.get("home") or {}).get("name"))
    api_away = ((teams.get("away") or {}).get("name"))
    home = (event.get("mandante") or {}).get("nome")
    away = (event.get("visitante") or {}).get("nome")
    direct = _api_football_name_similarity(api_home, home) + _api_football_name_similarity(api_away, away)
    swapped = _api_football_name_similarity(api_home, away) + _api_football_name_similarity(api_away, home)
    return direct, swapped


def _api_football_select_fixture(rows: list[dict[str, Any]], event: dict[str, Any]) -> dict[str, Any] | None:
    candidates: list[tuple[float, float, dict[str, Any]]] = []
    for row in rows:
        fixture_id = ((row.get("fixture") or {}).get("id"))
        if fixture_id is None:
            continue
        direct, swapped = _api_football_pair_score(row, event)
        candidates.append((direct, swapped, row))
    candidates.sort(key=lambda item: item[0], reverse=True)
    if not candidates:
        return None
    direct, swapped, best = candidates[0]
    if direct < 1.55 or direct <= swapped:
        return None
    if len(candidates) > 1 and abs(direct - candidates[1][0]) < 0.08:
        return None
    return best


def _api_football_fetch_date(date_key: str, *, timeout: int = 25) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Busca fixtures de um dia uma única vez por processo, respeitando a cota Free."""
    global _API_FOOTBALL_REQUESTS, _API_FOOTBALL_REMAINING
    if date_key in _API_FOOTBALL_DATE_CACHE:
        return _API_FOOTBALL_DATE_CACHE[date_key], {
            "cached": True,
            "requests": _API_FOOTBALL_REQUESTS,
            "remaining": _API_FOOTBALL_REMAINING,
        }
    key = str(os.environ.get("API_FOOTBALL_KEY") or "").strip()
    if not key:
        raise RuntimeError("API_FOOTBALL_KEY ausente")
    if _API_FOOTBALL_REMAINING is not None and _API_FOOTBALL_REMAINING <= API_FOOTBALL_RESERVE:
        raise RuntimeError(
            f"API-Football preservada: remaining={_API_FOOTBALL_REMAINING} <= reserva={API_FOOTBALL_RESERVE}"
        )
    query = urllib.parse.urlencode({"date": date_key, "timezone": "America/Sao_Paulo"})
    url = f"{API_FOOTBALL_ROOT}/fixtures?{query}"
    request = urllib.request.Request(
        url,
        headers={
            "Accept": "application/json",
            "x-apisports-key": key,
            "User-Agent": HEADERS["User-Agent"],
        },
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        raw = response.read().decode(response.headers.get_content_charset() or "utf-8", errors="replace")
        payload = json.loads(raw)
        remaining_raw = response.headers.get("x-ratelimit-requests-remaining")
        if remaining_raw not in (None, ""):
            try:
                _API_FOOTBALL_REMAINING = int(float(remaining_raw))
            except ValueError:
                pass
    _API_FOOTBALL_REQUESTS += 1
    errors = payload.get("errors") if isinstance(payload, dict) else None
    if errors:
        raise RuntimeError(f"API-Football retornou errors={errors}")
    rows = payload.get("response") if isinstance(payload, dict) else None
    if not isinstance(rows, list):
        raise RuntimeError("API-Football sem lista response")
    normalized_rows = [item for item in rows if isinstance(item, dict)]
    _API_FOOTBALL_DATE_CACHE[date_key] = normalized_rows
    return normalized_rows, {
        "cached": False,
        "requests": _API_FOOTBALL_REQUESTS,
        "remaining": _API_FOOTBALL_REMAINING,
    }


def _api_football_final_status(row: dict[str, Any]) -> bool:
    short = str((((row.get("fixture") or {}).get("status") or {}).get("short")) or "").strip().upper()
    return short in {"FT", "AET", "PEN", "AWD", "WO"}


def _api_football_apply_final(event: dict[str, Any], row: dict[str, Any]) -> dict[str, Any] | None:
    """Converte somente um resultado FINAL da API-Football para o snapshot ESPN existente."""
    if not _api_football_final_status(row):
        return None
    goals = row.get("goals") or {}
    home_goals = goals.get("home")
    away_goals = goals.get("away")
    if home_goals is None or away_goals is None:
        fulltime = ((row.get("score") or {}).get("fulltime") or {})
        home_goals = fulltime.get("home")
        away_goals = fulltime.get("away")
    if home_goals is None or away_goals is None:
        return None
    updated = copy.deepcopy(event)
    updated.setdefault("mandante", {})["placar"] = int(home_goals)
    updated.setdefault("visitante", {})["placar"] = int(away_goals)
    updated["estado"] = "post"
    updated["status"] = "Final"
    updated["concluido"] = True
    score = row.get("score") or {}
    penalty = score.get("penalty") or {}
    ph = penalty.get("home")
    pa = penalty.get("away")
    home_name = (updated.get("mandante") or {}).get("nome")
    away_name = (updated.get("visitante") or {}).get("nome")
    if ph is not None and pa is not None:
        ph_i, pa_i = int(ph), int(pa)
        updated["penaltis"] = {"mandante": ph_i, "visitante": pa_i}
        if ph_i > pa_i:
            updated["vencedor_penaltis"] = home_name
        elif pa_i > ph_i:
            updated["vencedor_penaltis"] = away_name
        else:
            updated["vencedor_penaltis"] = None
    else:
        updated["penaltis"] = False
        updated["vencedor_penaltis"] = None

    # Não usar teams.*.winner aqui: em fixtures encerrados em PEN alguns
    # provedores usam esse booleano para o vencedor da CHAVE, enquanto o campo
    # ``vencedor`` do snapshot significa vencedor da PARTIDA. A separação evita
    # reproduzir LDU x Palmeiras/2026 como se a LDU tivesse vencido os pênaltis.
    if int(home_goals) > int(away_goals):
        updated["vencedor"] = home_name
    elif int(away_goals) > int(home_goals):
        updated["vencedor"] = away_name
    else:
        updated["vencedor"] = None
    for side_key, is_winner in (("mandante", updated["vencedor"] == home_name), ("visitante", updated["vencedor"] == away_name)):
        if isinstance(updated.get(side_key), dict):
            updated[side_key]["vencedor"] = bool(updated["vencedor"] and is_winner)
    updated["fonte_resultado_fallback"] = {
        "fonte": "API-Football",
        "fixture_id": ((row.get("fixture") or {}).get("id")),
        "capturado_em": now_brt().isoformat(),
    }
    return updated


def refresh_started_pending_with_api_football(
    spec: CompetitionSpec,
    snapshot: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Resgata FINAL de partidas iniciadas quando scoreboard/summary ESPN falham.

    A API-Football é contingência factual de baixo consumo: uma única chamada
    por data, compartilhada entre Libertadores/Sul-Americana neste processo.
    Nunca inventa placar e nunca promove jogo LIVE para FINAL.
    """
    cutoff = now_brt() - timedelta(minutes=125)
    targets = [
        event for event in started_pending_events(snapshot)
        if (parse_datetime(event.get("data_iso")) or now_brt()) <= cutoff
    ]
    if not targets:
        return snapshot, {"consultados": 0, "finalizados": [], "requisicoes": 0, "erros": []}
    if not str(os.environ.get("API_FOOTBALL_KEY") or "").strip():
        return snapshot, {
            "consultados": 0,
            "finalizados": [],
            "requisicoes": 0,
            "erros": ["API_FOOTBALL_KEY ausente; fallback não executado"],
        }

    by_id = {
        str(item.get("event_id")): copy.deepcopy(item)
        for item in (snapshot.get("eventos") or [])
        if item.get("event_id")
    }
    consulted = 0
    final_ids: list[str] = []
    errors: list[str] = []
    dates: dict[str, tuple[list[dict[str, Any]], dict[str, Any]]] = {}
    for original in targets:
        event_id = str(original.get("event_id") or "").strip()
        kickoff = parse_datetime(original.get("data_iso"))
        if not event_id or kickoff is None:
            continue
        consulted += 1
        date_key = kickoff.strftime("%Y-%m-%d")
        try:
            if date_key not in dates:
                dates[date_key] = _api_football_fetch_date(date_key)
            rows, _meta = dates[date_key]
            fixture = _api_football_select_fixture(rows, original)
            if fixture is None:
                errors.append(f"{event_id}: fixture não encontrado em {date_key}")
                continue
            parsed = _api_football_apply_final(original, fixture)
            if parsed is None:
                status = (((fixture.get("fixture") or {}).get("status") or {}).get("short"))
                errors.append(f"{event_id}: API-Football ainda não confirmou FINAL ({status or 'sem status'})")
                continue
            by_id[event_id] = parsed
            final_ids.append(event_id)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{event_id}: {type(exc).__name__}: {exc}")

    collection = dict(snapshot.get("coleta") or {})
    collection["api_football_resgate_resultados"] = {
        "consultados": consulted,
        "finalizados": final_ids,
        "datas_consultadas": sorted(dates),
        "requisicoes": _API_FOOTBALL_REQUESTS,
        "remaining": _API_FOOTBALL_REMAINING,
        "reserva": API_FOOTBALL_RESERVE,
        "erros": errors,
    }
    refreshed = build_snapshot_from_normalized(spec, list(by_id.values()), collection=collection)
    if final_ids:
        refreshed["fonte"] = "ESPN + API-Football"
    return refreshed, collection["api_football_resgate_resultados"]


def refresh_completed_penalty_events_with_api_football(
    spec: CompetitionSpec,
    snapshot: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Completa vencedor/placar de pênaltis quando a ESPN não os separa do jogo.

    Só consulta partidas já concluídas e explicitamente marcadas como decididas
    nos pênaltis, sem ``vencedor_penaltis`` confiável. É uma auditoria barata e
    fail-closed: se a API-Football não confirmar a disputa, o snapshot permanece
    sem vencedor dos pênaltis e o AF recusa zerar/classificar qualquer clube.
    """
    targets = [
        event for event in (snapshot.get("eventos") or [])
        if event.get("concluido")
        and bool(event.get("penaltis"))
        and not str(event.get("vencedor_penaltis") or "").strip()
    ]
    if not targets or not str(os.environ.get("API_FOOTBALL_KEY") or "").strip():
        return snapshot, {
            "consultados": 0, "corrigidos": [], "requisicoes": 0,
            "erros": ([] if not targets else ["API_FOOTBALL_KEY ausente; auditoria de pênaltis não executada"]),
        }
    by_id = {str(item.get("event_id") or ""): copy.deepcopy(item) for item in (snapshot.get("eventos") or [])}
    dates: dict[str, tuple[list[dict[str, Any]], dict[str, Any]]] = {}
    corrected: list[str] = []
    errors: list[str] = []
    for original in targets:
        event_id = str(original.get("event_id") or "").strip()
        kickoff = parse_datetime(original.get("data_iso"))
        if not event_id or kickoff is None:
            continue
        date_key = kickoff.strftime("%Y-%m-%d")
        try:
            if date_key not in dates:
                dates[date_key] = _api_football_fetch_date(date_key)
            rows, _meta = dates[date_key]
            fixture = _api_football_select_fixture(rows, original)
            if fixture is None:
                errors.append(f"{event_id}: fixture não encontrado em {date_key}")
                continue
            parsed = _api_football_apply_final(original, fixture)
            if parsed is None or not str(parsed.get("vencedor_penaltis") or "").strip():
                errors.append(f"{event_id}: API-Football não confirmou vencedor dos pênaltis")
                continue
            by_id[event_id] = parsed
            corrected.append(event_id)
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{event_id}: {type(exc).__name__}: {exc}")
    collection = dict(snapshot.get("coleta") or {})
    collection["api_football_auditoria_penaltis"] = {
        "consultados": len(targets), "corrigidos": corrected,
        "datas_consultadas": sorted(dates), "requisicoes": _API_FOOTBALL_REQUESTS,
        "remaining": _API_FOOTBALL_REMAINING, "reserva": API_FOOTBALL_RESERVE,
        "erros": errors,
    }
    refreshed = build_snapshot_from_normalized(spec, list(by_id.values()), collection=collection) if corrected else copy.deepcopy(snapshot)
    if corrected:
        refreshed["fonte"] = "ESPN + API-Football"
    return refreshed, collection["api_football_auditoria_penaltis"]


def date_windows_between(
    start: datetime, end: datetime, days: int = 42
) -> Iterable[tuple[datetime, datetime]]:
    cursor = start
    while cursor <= end:
        upper = min(end, cursor + timedelta(days=days - 1))
        yield cursor, upper
        cursor = upper + timedelta(days=1)


def date_windows(year: int, days: int = 42) -> Iterable[tuple[datetime, datetime]]:
    start = datetime(year, 1, 1, tzinfo=BRT)
    end = datetime(year, 12, 31, 23, 59, tzinfo=BRT)
    yield from date_windows_between(start, end, days)


def _scoreboard_payload_resilient(
    spec: CompetitionSpec,
    lower: datetime,
    upper: datetime,
    *,
    fetcher=None,
) -> tuple[list[dict[str, Any]], int]:
    """Busca um intervalo ESPN e subdivide apenas quando a própria janela falha.

    O endpoint ``scoreboard`` aceita intervalos de tamanhos variáveis e pode
    responder HTTP 400 para uma faixa que antes funcionava. O fallback é
    determinístico: 7 dias -> metades -> ... -> 1 dia. Um erro diário continua
    sendo erro real e sobe para o chamador; nunca é mascarado por JSON vazio.
    """
    fetcher = fetcher or fetch_json
    date_range = f"{lower:%Y%m%d}-{upper:%Y%m%d}"
    url = BASE_URL.format(league=spec.league)
    total_days = (upper.date() - lower.date()).days + 1
    if total_days <= 1:
        # O endpoint CONMEBOL responde 200 a YYYYMMDD, mas 400 a
        # YYYYMMDD-YYYYMMDD. Preferir data simples, evitando 6 tentativas
        # inúteis (curl-cffi + urllib + retry) por dia.
        single_day = f"{lower:%Y%m%d}"
        try:
            payload = fetcher(f"{url}?dates={single_day}&limit=250&lang=pt&region=br")
            return [event for event in (payload.get("events") or []) if isinstance(event, dict)], 1
        except Exception as day_exc:  # noqa: BLE001
            try:
                payload = fetcher(f"{url}?dates={date_range}&limit=250&lang=pt&region=br")
                return [event for event in (payload.get("events") or []) if isinstance(event, dict)], 2
            except Exception as range_exc:  # noqa: BLE001
                raise RuntimeError(
                    f"{spec.key}: ESPN rejeitou data simples {single_day} e "
                    f"faixa diária {date_range}: day={day_exc}; range={range_exc}"
                ) from range_exc
    try:
        payload = fetcher(f"{url}?dates={date_range}&limit=250&lang=pt&region=br")
        return [event for event in (payload.get("events") or []) if isinstance(event, dict)], 1
    except Exception as exc:  # noqa: BLE001
        left_days = max(1, total_days // 2)
        left_end_date = lower.date() + timedelta(days=left_days - 1)
        right_start_date = left_end_date + timedelta(days=1)
        left_end = datetime.combine(left_end_date, datetime.max.time(), tzinfo=BRT)
        right_start = datetime.combine(right_start_date, datetime.min.time(), tzinfo=BRT)
        left, left_requests = _scoreboard_payload_resilient(spec, lower, min(left_end, upper), fetcher=fetcher)
        right, right_requests = _scoreboard_payload_resilient(spec, max(right_start, lower), upper, fetcher=fetcher)
        # Conta também a tentativa ampla que falhou: observabilidade real do custo.
        return left + right, 1 + left_requests + right_requests


def fetch_events_between(
    spec: CompetitionSpec, start: datetime, end: datetime, *, fetcher=None
) -> tuple[list[dict[str, Any]], int]:
    events: dict[str, dict[str, Any]] = {}
    requests = 0
    season_start = datetime(SEASON, 1, 1, tzinfo=BRT)
    season_end = datetime(SEASON, 12, 31, 23, 59, tzinfo=BRT)
    start = max(start, season_start)
    end = min(end, season_end)
    if start > end:
        return [], 0
    # R10R26: ESPN CONMEBOL aceita dates=YYYYMM (HTTP 200 com os quatro
    # jogos das semifinais de outubro), mas rejeita YYYYMMDD-YYYYMMDD.
    # Buscar meses reduz ~400 consultas diárias para ~18 mensais nas três
    # competições. Só recorrer aos dias se o mês falhar; não usar IA.
    fetcher = fetcher or fetch_json
    month = datetime(start.year, start.month, 1, tzinfo=BRT)
    while month <= end:
        next_month = datetime(month.year + (month.month == 12), month.month % 12 + 1, 1, tzinfo=BRT)
        lower = max(start, month)
        upper = min(end, next_month - timedelta(seconds=1))
        url = BASE_URL.format(league=spec.league)
        try:
            payload = fetcher(f"{url}?dates={month:%Y%m}&limit=250&lang=pt&region=br")
            rows = [row for row in (payload.get("events") or []) if isinstance(row, dict)]
            used = 1
        except Exception:  # noqa: BLE001
            rows = []
            used = 1  # contabiliza tentativa mensal rejeitada
            for day_start, day_end in date_windows_between(lower, upper, days=1):
                daily, calls = _scoreboard_payload_resilient(spec, day_start, day_end, fetcher=fetcher)
                rows.extend(daily)
                used += calls
        requests += used
        for event in rows:
            date = parse_datetime(event.get("date"))
            if date and lower.date() <= date.astimezone(BRT).date() <= upper.date() and event.get("id"):
                events[str(event["id"])] = event
        month = next_month
    return sorted(
        events.values(), key=lambda item: (str(item.get("date") or ""), str(item.get("id") or ""))
    ), requests


def fetch_season_events(spec: CompetitionSpec) -> tuple[list[dict[str, Any]], int]:
    return fetch_events_between(
        spec,
        datetime(SEASON, 1, 1, tzinfo=BRT),
        datetime(SEASON, 12, 31, 23, 59, tzinfo=BRT),
    )


def score_value(value: Any) -> int | None:
    if isinstance(value, dict):
        value = value.get("value", value.get("displayValue"))
    text = str(value or "").strip().replace(",", ".")
    if not text:
        return None
    try:
        return int(round(float(text)))
    except ValueError:
        return None


def round_rank(label: str, week_number: int | None = None) -> int:
    text = normalize_text(label)
    mappings = (
        (("semi final", "semifinal"), 800),
        (("quarter final", "quartas", "cuartos"), 700),
        (("round of 16", "oitavas", "octavos"), 600),
        (("playoff", "play off", "repescagem"), 550),
        (("round of 32", "5 fase", "quinta fase", "32 avos"), 500),
        (("4 fase", "quarta fase"), 450),
        (("3 fase", "terceira fase"), 400),
        (("2 fase", "segunda fase"), 350),
        (("group", "grupo", "fase de grupos"), 300),
        (("1 fase", "primeira fase", "qualifying", "preliminar"), 200),
        (("final", "decision", "decisao"), 900),
    )
    for needles, rank in mappings:
        if any(needle in text for needle in needles):
            return rank
    return 100 + int(week_number or 0)


def round_label(event: dict[str, Any], competition: dict[str, Any]) -> str:
    candidates = [
        (competition.get("type") or {}).get("text"),
        (competition.get("type") or {}).get("abbreviation"),
        (event.get("seasonType") or {}).get("name"),
        (event.get("season") or {}).get("name"),
        (event.get("week") or {}).get("text"),
        (competition.get("notes") or [{}])[0].get("headline")
        if isinstance(competition.get("notes"), list) and competition.get("notes")
        else None,
    ]
    for candidate in candidates:
        if candidate and normalize_text(candidate) not in {"2026", "2026 27"}:
            return str(candidate).strip()
    return "Fase não identificada"


def country_code(team: dict[str, Any], spec: CompetitionSpec) -> str | None:
    if spec.key == "copa_do_brasil":
        return "BRA"
    for key in ("countryCode", "country", "countryId"):
        value = team.get(key)
        if isinstance(value, dict):
            value = value.get("abbreviation") or value.get("code") or value.get("id")
        text = str(value or "").strip().upper()
        if text:
            return text
    return None


def serie_a_canonical_exact(*candidates: Any) -> str | None:
    """Reconhece somente os 20 clubes por nomes/aliases exatos.

    O normalizador geral do Brasileirão também possui uma busca aproximada por
    palavras. Ela é útil dentro da competição, mas não é segura no universo de
    copas: "América Mineiro", "Botafogo-PB" e "Vitória-ES", por exemplo, não
    podem herdar a identidade de clubes da Série A apenas por compartilharem
    uma palavra. O coletor continental, portanto, usa somente aliases exatos.
    """
    if not callable(normalizar):
        return None
    canonical_by_normalized = {normalizar(name): name for name in CANONICOS}
    for candidate in candidates:
        key = normalizar(candidate)
        if not key:
            continue
        if key in ALIASES:
            return str(ALIASES[key])
        if key in canonical_by_normalized:
            return canonical_by_normalized[key]
    return None


def team_payload(competitor: dict[str, Any], spec: CompetitionSpec) -> dict[str, Any]:
    team = competitor.get("team") or {}
    names = [
        team.get("displayName"),
        team.get("shortDisplayName"),
        team.get("name"),
        team.get("location"),
        competitor.get("displayName"),
    ]
    canonical = serie_a_canonical_exact(*names)
    display = canonical or next((str(value).strip() for value in names if value), "Equipe não identificada")
    return {
        "espn_id": str(team.get("id") or competitor.get("id") or ""),
        "nome": display,
        "nome_espn": next((str(value).strip() for value in names if value), display),
        "sigla": str(team.get("abbreviation") or "").strip(),
        "pais": country_code(team, spec),
        "serie_a_2026": bool(canonical),
        "mandante": competitor.get("homeAway") == "home",
        "vencedor": bool(competitor.get("winner")),
        "placar": score_value(competitor.get("score")),
    }


def shootout_score_value(competitor: Mapping[str, Any]) -> int | None:
    """Extrai a pontuação da disputa de pênaltis sem confundir com o placar do jogo."""
    for key in ("shootoutScore", "penaltyScore", "shootout", "penalties"):
        if key not in competitor:
            continue
        value = score_value(competitor.get(key))
        if value is not None:
            return int(value)
    return None


def extract_event(event: dict[str, Any], spec: CompetitionSpec) -> dict[str, Any] | None:
    competitions = event.get("competitions") or []
    if not competitions or not isinstance(competitions[0], dict):
        return None
    competition = competitions[0]
    competitors = competition.get("competitors") or []
    if len(competitors) != 2:
        return None
    raw_competitors = [item for item in competitors if isinstance(item, dict)]
    teams = [team_payload(item, spec) for item in raw_competitors]
    if len(teams) != 2:
        return None
    home = next((item for item in teams if item["mandante"]), teams[0])
    away = next((item for item in teams if not item["mandante"]), teams[1])
    raw_home = next((item for item in raw_competitors if item.get("homeAway") == "home"), raw_competitors[0])
    raw_away = next((item for item in raw_competitors if item.get("homeAway") == "away"), raw_competitors[1])
    status_type = (event.get("status") or {}).get("type") or {}
    completed = bool(status_type.get("completed"))
    state = str(status_type.get("state") or ("post" if completed else "pre")).lower()
    label = round_label(event, competition)
    week = (event.get("week") or {}).get("number")
    try:
        week_number = int(week) if week is not None else None
    except (TypeError, ValueError):
        week_number = None
    event_date = parse_datetime(event.get("date"))
    venue = ((competition.get("venue") or {}).get("fullName") or "").strip()
    leg = competition.get("leg") or {}
    if not isinstance(leg, dict):
        leg = {}
    status_detail = str(status_type.get("detail") or status_type.get("shortDetail") or "").strip()
    winner = next((item["nome"] for item in teams if item["vencedor"]), None)
    penalty_home = shootout_score_value(raw_home)
    penalty_away = shootout_score_value(raw_away)
    penalty_scores = None
    penalty_winner = None
    if penalty_home is not None and penalty_away is not None:
        penalty_scores = {"mandante": int(penalty_home), "visitante": int(penalty_away)}
        if penalty_home > penalty_away:
            penalty_winner = home["nome"]
        elif penalty_away > penalty_home:
            penalty_winner = away["nome"]
    status_penalties = bool("pen" in normalize_text(status_detail) or "penal" in normalize_text(status_detail))
    return {
        "event_id": str(event.get("id") or ""),
        "data_iso": event_date.isoformat() if event_date else str(event.get("date") or ""),
        "estado": state,
        "concluido": completed,
        "status": status_detail,
        "fase": label,
        "fase_ordem": round_rank(label, week_number),
        "semana": week_number,
        "perna": leg.get("value") or leg.get("displayValue"),
        "estadio": venue,
        "mandante": home,
        "visitante": away,
        # ``vencedor`` representa somente o vencedor do jogo/tempo regulamentar.
        # Em mata-mata, a decisão nos pênaltis é um fato diferente e precisa ser
        # carregada explicitamente; nunca pode ser inferida deste campo.
        "vencedor": winner,
        "penaltis": penalty_scores if penalty_scores is not None else status_penalties,
        "vencedor_penaltis": penalty_winner,
    }



def _raw_event_from_summary(payload: dict[str, Any], event_id: str) -> dict[str, Any] | None:
    """Converte o header do summary ESPN no formato bruto aceito por extract_event."""
    header = payload.get("header") or {}
    competitions = header.get("competitions") or []
    competition = competitions[0] if competitions else None
    if not isinstance(competition, dict):
        return None
    return {
        "id": str(header.get("id") or event_id),
        "date": competition.get("date") or header.get("date"),
        "status": competition.get("status") or header.get("status"),
        "season": header.get("season"),
        "seasonType": header.get("seasonType"),
        "week": header.get("week"),
        "competitions": [competition],
    }


def _evento_adiado_ou_cancelado(event: dict[str, Any]) -> bool:
    texto = normalize_text(event.get("status"))
    return any(termo in texto for termo in ("adiado", "postponed", "cancelado", "canceled", "cancelled"))


def overdue_pending_events(
    snapshot: dict[str, Any], *, grace_hours: int
) -> list[dict[str, Any]]:
    """Pendências cujo horário já passou além da janela normal de duração do jogo."""
    limite = now_brt() - timedelta(hours=max(3, int(grace_hours)))
    vencidos: list[dict[str, Any]] = []
    for event in snapshot.get("eventos") or []:
        if event.get("concluido") or _evento_adiado_ou_cancelado(event):
            continue
        data = parse_datetime(event.get("data_iso"))
        if data and data < limite:
            vencidos.append(event)
    return vencidos


def started_pending_events(snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    """Jogos pendentes cujo horário de início já chegou.

    A lista inclui tanto partidas provavelmente ao vivo quanto partidas vencidas.
    Ela é usada para acionar o ``summary`` individual antes de decidir se o
    snapshot anterior pode ser preservado. Jogos futuros não geram requisição
    adicional.
    """
    now = now_brt()
    started: list[dict[str, Any]] = []
    for event in snapshot.get("eventos") or []:
        if event.get("concluido") or _evento_adiado_ou_cancelado(event):
            continue
        data = parse_datetime(event.get("data_iso"))
        if data and data <= now:
            started.append(event)
    return started


def stabilize_unfinished_events_for_af(
    snapshot: dict[str, Any],
    previous: dict[str, Any] | None,
) -> dict[str, Any]:
    """Evita que placar/status AO VIVO disparem Monte Carlo continental.

    Os snapshots continentais alimentam o AF, não o placar ao vivo do site. Para
    um evento que continua não concluído, alterações transitórias como ``pre`` →
    ``in`` e 0x0 → 1x0 não mudam o universo probabilístico: o resultado ainda é
    desconhecido. Preservamos esses campos efêmeros do snapshot anterior e só
    deixamos o estado esportivo mudar quando a ESPN confirmar ``completed``.

    Data, fase, estádio e identidade das equipes continuam vindo da coleta nova,
    pois podem conter correções factuais úteis mesmo antes do apito final.
    """
    if not previous:
        return snapshot
    previous_by_id = {
        str(item.get("event_id")): item
        for item in (previous.get("eventos") or [])
        if item.get("event_id")
    }
    for event in snapshot.get("eventos") or []:
        event_id = str(event.get("event_id") or "")
        old = previous_by_id.get(event_id)
        if not old or event.get("concluido") or old.get("concluido"):
            continue
        for field in ("estado", "status", "vencedor", "penaltis", "vencedor_penaltis"):
            if field in old:
                event[field] = copy.deepcopy(old.get(field))
        for side in ("mandante", "visitante"):
            fresh_team = event.get(side) or {}
            old_team = old.get(side) or {}
            for field in ("placar", "vencedor"):
                if field in old_team:
                    fresh_team[field] = copy.deepcopy(old_team.get(field))
            event[side] = fresh_team
    return snapshot


def refresh_started_pending_with_summaries(
    spec: CompetitionSpec,
    snapshot: dict[str, Any],
    *,
    grace_hours: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Reconsulta individualmente toda partida iniciada ainda não concluída.

    O scoreboard amplo da ESPN pode falhar ou ficar em cache justamente durante
    uma partida. O ``summary`` por ``event_id`` é consultado tanto na janela ao
    vivo quanto depois dela. Se confirmar FINAL, o resultado entra imediatamente;
    se confirmar LIVE, o AF continua usando o último estado pré-jogo até o apito
    final.
    """
    targets = started_pending_events(snapshot)
    if not targets:
        return snapshot, {
            "consultados": 0, "confirmados": 0, "atualizados": 0,
            "ao_vivo": [], "finalizados": [], "pendentes": [], "pendentes_vencidos": [], "erros": [],
        }

    normalized_by_id = {
        str(item.get("event_id")): copy.deepcopy(item)
        for item in (snapshot.get("eventos") or [])
        if item.get("event_id")
    }
    consulted = 0
    confirmed = 0
    updated = 0
    live_ids: list[str] = []
    final_ids: list[str] = []
    errors: list[str] = []
    for original in targets:
        event_id = str(original.get("event_id") or "").strip()
        if not event_id:
            continue
        consulted += 1
        try:
            url = SUMMARY_URL.format(league=spec.league) + f"?event={event_id}"
            payload = fetch_json(url, timeout=25, attempts=2)
            raw = _raw_event_from_summary(payload, event_id)
            parsed = extract_event(raw, spec) if raw else None
            if not parsed:
                errors.append(f"{event_id}: summary sem evento normalizável")
                continue
            # O summary pós-jogo frequentemente troca "Oitavas de final" por
            # "Volta - X avança...". Preserva a fase conhecida do próprio
            # evento antes de substituir placar/estado/vencedor.
            preserve_known_phase_metadata([parsed], [original])
            # Não aceitar resposta de outro confronto em caso de ID ESPN reciclado.
            if event_pair_key(parsed) != event_pair_key(original):
                errors.append(f"{event_id}: summary retornou confronto divergente")
                continue
            # Campos editoriais/auditoria já anexados ao evento não existem no
            # header do summary. Preserva-os sem deixar que sobrescrevam os
            # campos esportivos recém-confirmados.
            merged = copy.deepcopy(original)
            merged.update(parsed)
            parsed = merged
            confirmed += 1
            before = normalized_by_id.get(event_id)
            normalized_by_id[event_id] = parsed
            if parsed.get("concluido"):
                final_ids.append(event_id)
            else:
                live_ids.append(event_id)
            if before != parsed:
                updated += 1
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{event_id}: {type(exc).__name__}: {exc}")

    collection = dict(snapshot.get("coleta") or {})
    collection["summary_partidas_iniciadas"] = {
        "consultados": consulted,
        "confirmados": confirmed,
        "atualizados": updated,
        "ao_vivo": live_ids,
        "finalizados": final_ids,
        "erros": errors,
    }
    refreshed = build_snapshot_from_normalized(
        spec, list(normalized_by_id.values()), collection=collection
    )
    still_overdue = [
        str(item.get("event_id"))
        for item in overdue_pending_events(refreshed, grace_hours=grace_hours)
    ]
    return refreshed, {
        "consultados": consulted,
        "confirmados": confirmed,
        "atualizados": updated,
        "ao_vivo": live_ids,
        "finalizados": final_ids,
        "pendentes": still_overdue,
        "pendentes_vencidos": still_overdue,
        "erros": errors,
    }


def refresh_overdue_pending_with_summaries(
    spec: CompetitionSpec,
    snapshot: dict[str, Any],
    *,
    grace_hours: int,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Compatibilidade: agora o resgate cobre toda partida já iniciada."""
    return refresh_started_pending_with_summaries(
        spec, snapshot, grace_hours=grace_hours
    )


def assert_no_overdue_pending(snapshot: dict[str, Any], spec: CompetitionSpec, *, grace_hours: int) -> None:
    overdue = overdue_pending_events(snapshot, grace_hours=grace_hours)
    if overdue:
        ids = ", ".join(str(item.get("event_id") or "?") for item in overdue[:6])
        raise ValueError(
            f"{spec.key}: há jogo(s) com horário vencido sem resultado confirmado pela ESPN: {ids}"
        )


def knockout_stage_from_team_count(team_count: int) -> tuple[int, str] | None:
    stages = {
        2: (900, "Final"),
        4: (800, "Semifinal"),
        8: (700, "Quartas de final"),
        16: (600, "Oitavas de final"),
        32: (500, "Fase de 32"),
        64: (400, "Fase de 64"),
    }
    return stages.get(team_count)


def event_pair_key(event: dict[str, Any]) -> tuple[str, str]:
    return tuple(sorted((
        normalize_text((event.get("mandante") or {}).get("nome")),
        normalize_text((event.get("visitante") or {}).get("nome")),
    )))


def phase_metadata_is_specific(event: dict[str, Any]) -> bool:
    """Indica se a fase veio com informação eliminatória útil.

    A ESPN frequentemente substitui ``Oitavas de final`` por textos de status
    como ``Volta - X avança ...`` depois do apito final. Nesses casos
    ``round_rank`` cai para a faixa 100 e perderíamos a identidade da fase.
    """
    return int(event.get("fase_ordem") or 0) >= 200


def _phase_label_from_rank(rank: int) -> str:
    return {
        600: "Oitavas de final",
        700: "Quartas de final",
        800: "Semifinal",
        900: "Final",
    }.get(int(rank or 0), "Fase eliminatória")


def normalize_two_leg_pair_phase_consistency(events: list[dict[str, Any]]) -> int:
    """Reconcilia a fase de uma volta usando a identidade do confronto.

    A ESPN pode devolver a ida como ``Quartas de final`` (700) e, após o
    término da volta, trocar apenas essa segunda partida para um rótulo que
    ``round_rank`` interpreta como ``Final`` (900). Em Libertadores e
    Sul-Americana isso é estruturalmente impossível quando o mesmo confronto
    possui pernas 1 e 2: a final é partida única.

    Para cada par de equipes com duas partidas em até 35 dias, a perna 1
    específica em oitavas/quartas/semifinal funciona como âncora. A perna 2
    recebe a mesma fase, inclusive quando veio com um rank específico porém
    contraditório. A função nunca rebaixa uma final verdadeira de jogo único.
    """
    groups: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for event in events:
        pair = event_pair_key(event)
        if not all(pair):
            continue
        groups.setdefault(pair, []).append(event)

    changed = 0
    for pair_events in groups.values():
        ordered = sorted(
            pair_events,
            key=lambda item: (
                parse_datetime(item.get("data_iso")) or datetime.min.replace(tzinfo=BRT),
                str(item.get("event_id") or ""),
            ),
        )
        for second in ordered:
            if int(second.get("perna") or 0) != 2:
                continue
            second_date = parse_datetime(second.get("data_iso"))
            if second_date is None:
                continue
            candidates: list[dict[str, Any]] = []
            for first in ordered:
                if first is second or int(first.get("perna") or 0) != 1:
                    continue
                first_date = parse_datetime(first.get("data_iso"))
                if first_date is None or first_date >= second_date:
                    continue
                if second_date - first_date > timedelta(days=35):
                    continue
                first_rank = int(first.get("fase_ordem") or 0)
                if first_rank not in {600, 700, 800}:
                    continue
                candidates.append(first)
            if not candidates:
                continue
            first = max(candidates, key=lambda item: parse_datetime(item.get("data_iso")) or datetime.min.replace(tzinfo=BRT))
            anchor_rank = int(first.get("fase_ordem") or 0)
            if int(second.get("fase_ordem") or 0) == anchor_rank and str(second.get("fase") or "") == _phase_label_from_rank(anchor_rank):
                continue
            second["fase_ordem"] = anchor_rank
            second["fase"] = _phase_label_from_rank(anchor_rank)
            changed += 1
    return changed


def preserve_known_phase_metadata(
    fresh_events: list[dict[str, Any]],
    previous_events: list[dict[str, Any]],
) -> int:
    """Preserva a fase já conhecida quando a ESPN degrada o rótulo do evento.

    A identidade do evento é o ``event_id`` ESPN. Só copiamos fase/ordem do
    snapshot anterior quando o dado novo é genérico e o anterior é específico;
    placar, vencedor, estado e data continuam sempre vindo da coleta nova.
    """
    previous_by_id = {
        str(item.get("event_id")): item
        for item in previous_events
        if item.get("event_id")
    }
    preserved = 0
    for event in fresh_events:
        old = previous_by_id.get(str(event.get("event_id") or ""))
        if not old or phase_metadata_is_specific(event) or not phase_metadata_is_specific(old):
            continue
        event["fase"] = old.get("fase") or event.get("fase")
        event["fase_ordem"] = int(old.get("fase_ordem") or event.get("fase_ordem") or 0)
        if not event.get("semana") and old.get("semana") is not None:
            event["semana"] = old.get("semana")
        if not event.get("perna") and old.get("perna") is not None:
            event["perna"] = old.get("perna")
        preserved += 1
    return preserved


def infer_latest_completed_knockout_stage(events: list[dict[str, Any]]) -> tuple[int, str, set[str]] | None:
    """Infere a última fase encerrada quando todos os rótulos ESPN viram genéricos.

    Usa exclusivamente a coorte cronológica mais recente e confrontos repetidos
    (ida/volta). É um fallback para primeira coleta sem snapshot anterior; a via
    principal é preservar a fase pelo ``event_id``.
    """
    completed = [
        event for event in events
        if event.get("concluido") and parse_datetime(event.get("data_iso")) is not None
    ]
    if not completed:
        return None
    latest = max(parse_datetime(event.get("data_iso")) for event in completed)
    # Uma eliminatória de ida/volta da Copa normalmente se conclui numa janela
    # curta. 12 dias cobrem ida + volta sem misturar a fase anterior.
    lower = latest - timedelta(days=12)
    recent = [
        event for event in completed
        if (dt := parse_datetime(event.get("data_iso"))) is not None and lower <= dt <= latest
    ]
    pair_events: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for event in recent:
        pair_events.setdefault(event_pair_key(event), []).append(event)
    # Mantém apenas confrontos com duas partidas recentes; isso elimina jogos
    # isolados de fases anteriores que por acaso caiam na mesma janela.
    two_leg_pairs = {pair: items for pair, items in pair_events.items() if len(items) >= 2}
    participants = {team for pair in two_leg_pairs for team in pair if team}
    inferred = knockout_stage_from_team_count(len(participants))
    if not inferred or len(participants) != 2 * len(two_leg_pairs):
        return None
    rank, label = inferred
    ids = {str(item.get("event_id")) for items in two_leg_pairs.values() for item in items if item.get("event_id")}
    return rank, label, ids


def normalize_completed_knockout_stage(events: list[dict[str, Any]]) -> None:
    """Garante fase eliminatória explícita depois que não restam pendências.

    Não usa o maior ``fase_ordem`` do torneio inteiro: uma fase anterior pode
    continuar rotulada corretamente enquanto a fase recém-encerrada chega da
    ESPN apenas como "Volta - X avança". A inferência cronológica é, portanto,
    aplicada mesmo quando há metadados específicos em partidas antigas.
    """
    if any(not event.get("concluido") for event in events):
        return
    inferred = infer_latest_completed_knockout_stage(events)
    if not inferred:
        return
    rank, label, ids = inferred
    for event in events:
        if str(event.get("event_id") or "") in ids and not phase_metadata_is_specific(event):
            event["fase_ordem"] = rank
            event["fase"] = label


def _next_knockout_stage(rank: int) -> tuple[int, str] | None:
    ladder = {
        400: (500, "Fase de 32"),
        500: (600, "Oitavas de final"),
        550: (600, "Oitavas de final"),
        600: (700, "Quartas de final"),
        700: (800, "Semifinal"),
        800: (900, "Final"),
    }
    return ladder.get(int(rank or 0))


def normalize_generic_pending_knockout_cohorts(events: list[dict[str, Any]]) -> int:
    """Separa fases futuras genéricas sem exigir que a ESPN publique a fase inteira.

    A ESPN pode começar a expor as quartas como simples ``Ida``/``Volta``
    enquanto uma oitava atrasada ainda está pendente. O feed também pode
    materializar somente parte das quartas. A versão anterior só normalizava
    a coorte quando TODAS as equipes esperadas já apareciam; uma publicação
    parcial deixava ``fase_ordem=100`` e fazia todo o histórico genérico virar
    a suposta fase atual.

    Aqui a fase explícita mais recente funciona como âncora. Eventos genéricos
    pendentes posteriores são separados em coortes cronológicas e recebem os
    ranks seguintes (quartas, semi, final), mesmo quando a coorte ainda é
    parcial. Isso não promove a fase parcial para o AF enquanto existe uma fase
    anterior pendente; apenas impede que o rank 100 contamine a detecção.
    """
    specific_ranks = sorted(
        {
            int(event.get("fase_ordem") or 0)
            for event in events
            if phase_metadata_is_specific(event) and int(event.get("fase_ordem") or 0) < 900
        },
        reverse=True,
    )
    if not specific_ranks:
        return 0

    # Prefere a fase explícita que ainda tem jogo pendente; se ela acabou nesta
    # mesma coleta, ancora na fase explícita mais avançada já conhecida.
    pending_specific = [
        int(event.get("fase_ordem") or 0)
        for event in events
        if not event.get("concluido") and phase_metadata_is_specific(event)
        # R10R26: a ESPN já cadastra FINAL TBD x TBD em novembro. Esse
        # placeholder (rank 900) NÃO é âncora para as semifinais de outubro.
        and 0 < int(event.get("fase_ordem") or 0) < 900
        and all(team and not str(team.get("nome") or "").lower().startswith("tbd")
                for team in (event.get("mandante") or {}, event.get("visitante") or {}))
    ]
    anchor_rank = min(pending_specific) if pending_specific else specific_ranks[0]
    anchor_events = [
        event for event in events if int(event.get("fase_ordem") or 0) == anchor_rank
    ]
    anchor_pairs = {event_pair_key(event) for event in anchor_events}
    anchor_dates = [
        when for event in anchor_events
        if (when := parse_datetime(event.get("data_iso"))) is not None
    ]
    if not anchor_pairs or not anchor_dates:
        return 0

    changed = 0
    # Se um evento da própria fase âncora veio genérico, recupera o rank pelo
    # confronto conhecido antes de tratar as fases futuras.
    for event in events:
        if event.get("concluido") or phase_metadata_is_specific(event):
            continue
        if event_pair_key(event) in anchor_pairs:
            event["fase_ordem"] = anchor_rank
            event["fase"] = anchor_events[0].get("fase") or "Fase eliminatória"
            changed += 1

    generic_pending: list[tuple[datetime, dict[str, Any]]] = []
    anchor_last = max(anchor_dates)
    for event in events:
        if event.get("concluido") or phase_metadata_is_specific(event):
            continue
        if event_pair_key(event) in anchor_pairs:
            continue
        when = parse_datetime(event.get("data_iso"))
        if when is None:
            continue
        # Eventos realmente futuros em relação à fase âncora. Uma tolerância de
        # 12h absorve horários deslocados sem confundir jogos da mesma rodada.
        if when >= anchor_last - timedelta(hours=12):
            generic_pending.append((when, event))
    if not generic_pending:
        return changed

    generic_pending.sort(key=lambda item: (item[0], str(item[1].get("event_id") or "")))
    max_gap = timedelta(days=14)
    cohorts: list[list[tuple[datetime, dict[str, Any]]]] = []
    current: list[tuple[datetime, dict[str, Any]]] = []
    last_when: datetime | None = None
    for item in generic_pending:
        when = item[0]
        if current and last_when is not None and when - last_when > max_gap:
            cohorts.append(current)
            current = []
        current.append(item)
        last_when = when
    if current:
        cohorts.append(current)

    rank_cursor = anchor_rank
    for cohort in cohorts:
        next_stage = _next_knockout_stage(rank_cursor)
        if next_stage is None:
            break
        rank_cursor, label = next_stage
        for _when, event in cohort:
            pair = event_pair_key(event)
            if not all(pair):
                continue
            event["fase_ordem"] = rank_cursor
            event["fase"] = label
            changed += 1
            # R10R26: ESPN rotula AMBAS as pernas da semifinal apenas
            # como Ida/Volta (rank 100). A normalização anterior promovia
            # somente a volta pendente; a ida já FINAL ficava no rank 100,
            # fazendo o AF rejeitar a chave como 'sem ida e volta'.
            # Promover a ida por identidade EXATA de confronto, perna e
            # proximidade temporal, nunca por nomes isolados ou heurística IA.
            if int(event.get("perna") or 0) == 2:
                for first in events:
                    if (not first.get("concluido")
                        or int(first.get("perna") or 0) != 1
                        or phase_metadata_is_specific(first)
                        or event_pair_key(first) != pair):
                        continue
                    first_date = parse_datetime(first.get("data_iso"))
                    if first_date is None or not (_when - timedelta(days=21) <= first_date <= _when):
                        continue
                    first["fase_ordem"] = rank_cursor
                    first["fase"] = label
                    changed += 1
    return changed

def normalize_active_knockout_stage(events: list[dict[str, Any]]) -> None:
    """Corrige fases que a ESPN devolve apenas como Ida/Volta/status agregado."""
    # Primeiro separa fases futuras genéricas já publicadas pela ESPN. Isso é
    # essencial quando uma fase anterior ainda possui uma partida adiada: sem
    # essa normalização, ``fase_ordem=100`` vira a menor ordem pendente e todo
    # o histórico genérico do torneio é interpretado como uma única fase.
    normalize_generic_pending_knockout_cohorts(events)
    pending = [event for event in events if not event.get("concluido")]
    if not pending:
        return
    current_rank = min(int(event.get("fase_ordem") or 0) for event in pending)
    current_rank_events = [event for event in events if int(event.get("fase_ordem") or 0) == current_rank]
    current_pairs = {event_pair_key(event) for event in current_rank_events}
    current_teams = {team for pair in current_pairs for team in pair if team}
    if current_pairs and len(current_teams) == 2 * len(current_pairs) and len(current_teams) & (len(current_teams) - 1) == 0:
        return

    pending_pairs = {event_pair_key(event) for event in pending}

    # Uma fase não deixa de ser a fase atual quando algumas chaves terminam
    # antes das demais. Se a ESPN chamou as partidas apenas de "Ida/Volta",
    # incorpora também as chaves concluídas na mesma janela de jogos. Sem isso,
    # 6 voltas pendentes de uma fase com 8 chaves parecem formar 12 equipes e a
    # reconstrução é rejeitada como não sendo potência de dois.
    pending_dates = [
        parsed for event in pending
        if (parsed := parse_datetime(event.get("data_iso"))) is not None
    ]
    if pending_dates:
        lower = min(pending_dates) - timedelta(days=3)
        upper = max(pending_dates) + timedelta(days=3)
        cohort_pairs = {
            event_pair_key(event)
            for event in events
            if int(event.get("fase_ordem") or 0) == current_rank
            and (parsed := parse_datetime(event.get("data_iso"))) is not None
            and lower <= parsed <= upper
        }
        cohort_teams = {team for pair in cohort_pairs for team in pair if team}
        if (
            len(cohort_pairs) >= len(pending_pairs)
            and len(cohort_teams) == 2 * len(cohort_pairs)
            and len(cohort_teams) & (len(cohort_teams) - 1) == 0
        ):
            pending_pairs = cohort_pairs

    active_events: list[dict[str, Any]] = []
    for pair in pending_pairs:
        pair_current = sorted(
            (
                event for event in events
                if event_pair_key(event) == pair
                and int(event.get("fase_ordem") or 0) == current_rank
            ),
            key=lambda item: (item.get("data_iso") or "", item.get("event_id") or ""),
        )
        if not pair_current:
            continue
        latest_event = pair_current[-1]
        active_events.append(latest_event)
        if len(pair_current) == 1 or event_pair_key(pair_current[-2]) != pair:
            pending_date = parse_datetime(latest_event.get("data_iso"))
            before = []
            if pending_date:
                before = sorted(
                    (
                        event for event in events
                        if event.get("concluido")
                        and event_pair_key(event) == pair
                        and event is not latest_event
                        and (event_date := parse_datetime(event.get("data_iso"))) is not None
                        and event_date < pending_date
                        and (pending_date - event_date).days <= 35
                    ),
                    key=lambda item: (item.get("data_iso") or "", item.get("event_id") or ""),
                )
            if before:
                active_events.append(before[-1])
        else:
            active_events.append(pair_current[-2])
    active_teams = {team for pair in pending_pairs for team in pair if team}
    inferred = knockout_stage_from_team_count(len(active_teams))
    if not inferred or len(active_teams) != 2 * len(pending_pairs):
        return
    inferred_rank, inferred_label = inferred
    for event in active_events:
        event["fase_ordem"] = inferred_rank
        event["fase"] = inferred_label

def _placeholder_team_name(value: Any) -> bool:
    token = normalize_text(value)
    if not token:
        return True
    return (
        token.startswith("tbd ")
        or token in {"tbd", "a definir", "por definir", "to be determined", "winner", "vencedor"}
        or token.startswith("winner of ")
        or token.startswith("vencedor de ")
    )


def _materialized_event(event: dict[str, Any]) -> bool:
    return not (
        _placeholder_team_name((event.get("mandante") or {}).get("nome"))
        or _placeholder_team_name((event.get("visitante") or {}).get("nome"))
    )


def detect_current_stage(events: list[dict[str, Any]]) -> dict[str, Any]:
    # Semifinais/final publicadas como TBD são apenas agenda. Até os clubes
    # reais existirem, a fase esportiva corrente continua sendo a última fase
    # materializada (ex.: Quartas recém-encerradas).
    materialized = [event for event in events if _materialized_event(event)]
    if materialized:
        events = materialized
    not_completed = [event for event in events if not event.get("concluido")]
    if not_completed:
        rank = min(int(event.get("fase_ordem") or 0) for event in not_completed)
        current = [event for event in events if int(event.get("fase_ordem") or 0) == rank]
        labels = sorted({str(event.get("fase") or "") for event in current if event.get("fase")})
        return {
            "status": "em_andamento",
            "ordem": rank,
            "nome": labels[0] if len(labels) == 1 else " / ".join(labels),
            "eventos": len(current),
            "eventos_pendentes": sum(not item.get("concluido") for item in current),
        }
    if events:
        rank = max(int(event.get("fase_ordem") or 0) for event in events)
        current = [event for event in events if int(event.get("fase_ordem") or 0) == rank]
        labels = sorted({str(event.get("fase") or "") for event in current if event.get("fase")})
        return {
            "status": "encerrada",
            "ordem": rank,
            "nome": labels[0] if labels else "Final",
            "eventos": len(current),
            "eventos_pendentes": 0,
        }
    return {"status": "sem_eventos", "ordem": 0, "nome": None, "eventos": 0, "eventos_pendentes": 0}


def build_snapshot_from_normalized(
    spec: CompetitionSpec,
    normalized_events: list[dict[str, Any]],
    *,
    collection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    events = copy.deepcopy(normalized_events)
    overrides_applied = apply_confirmed_event_overrides(spec, events)
    pair_phase_reconciliations = normalize_two_leg_pair_phase_consistency(events)
    events.sort(key=lambda item: (item.get("data_iso") or "", item.get("event_id") or ""))
    normalize_active_knockout_stage(events)
    normalize_completed_knockout_stage(events)
    team_map: dict[str, dict[str, Any]] = {}
    for event in events:
        for side in ("mandante", "visitante"):
            team = event[side]
            key = str(team.get("espn_id") or normalize_text(team.get("nome")))
            current = team_map.setdefault(
                key,
                {
                    "espn_id": team.get("espn_id"),
                    "nome": team.get("nome"),
                    "nome_espn": team.get("nome_espn"),
                    "sigla": team.get("sigla"),
                    "pais": team.get("pais"),
                    "serie_a_2026": team.get("serie_a_2026"),
                    "jogos": 0,
                },
            )
            current["jogos"] += 1
            current["serie_a_2026"] = bool(current["serie_a_2026"] or team.get("serie_a_2026"))
    generated = now_brt().isoformat()
    current_stage = detect_current_stage(events)
    collection_payload = dict(collection or {})
    if pair_phase_reconciliations:
        collection_payload["reconciliacoes_fase_por_confronto"] = pair_phase_reconciliations
    return {
        "schema_version": SNAPSHOT_SCHEMA_VERSION,
        "projeto": "AF-Previsão Continental",
        "temporada": SEASON,
        "competicao": {
            "chave": spec.key,
            "nome": spec.name,
            "espn_league": spec.league,
            "pareamento_apos_fase_atual": spec.pairing_after_current_round,
            "final_partida_unica": spec.final_single_match,
        },
        "gerado_em": generated,
        "fonte": "ESPN",
        "status": "ok" if events else "sem_eventos",
        "fase_atual": current_stage,
        "resumo": {
            "eventos": len(events),
            "finalizados": sum(bool(event.get("concluido")) for event in events),
            "pendentes": sum(not bool(event.get("concluido")) for event in events),
            "equipes": len(team_map),
            "equipes_serie_a_2026": sum(bool(team.get("serie_a_2026")) for team in team_map.values()),
        },
        "coleta": {
            **(collection or {"modo": "completa", "requisicoes": None, "ultima_completa_em": generated}),
            "ajustes_editoriais_aplicados": overrides_applied,
        },
        "equipes": sorted(team_map.values(), key=lambda item: normalize_text(item.get("nome"))),
        "eventos": events,
    }


def build_snapshot(
    spec: CompetitionSpec,
    raw_events: list[dict[str, Any]],
    *,
    collection: dict[str, Any] | None = None,
) -> dict[str, Any]:
    events = [parsed for event in raw_events if (parsed := extract_event(event, spec))]
    return build_snapshot_from_normalized(spec, events, collection=collection)


def snapshot_state_payload(snapshot: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": snapshot.get("status"),
        "temporada": snapshot.get("temporada"),
        "competicao": snapshot.get("competicao"),
        "fase_atual": snapshot.get("fase_atual"),
        "eventos": snapshot.get("eventos") or [],
    }


def snapshots_state_hash(snapshots: dict[str, dict[str, Any]]) -> str:
    stable = {
        key: snapshot_state_payload(snapshot)
        for key, snapshot in sorted(snapshots.items())
    }
    raw = json.dumps(stable, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def load_existing_snapshots() -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for spec in COMPETITIONS:
        path = DATA_DIR / spec.filename
        if path.exists():
            try:
                result[spec.key] = load_json(path)
            except Exception:  # noqa: BLE001
                pass
    return result


def write_github_outputs(values: dict[str, Any]) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    with open(output_path, "a", encoding="utf-8") as handle:
        for key, value in values.items():
            safe = str(value).replace("\n", " ").replace("\r", " ")
            handle.write(f"{key}={safe}\n")


def effective_cache_minutes(
    snapshot: dict[str, Any] | None,
    default_minutes: int,
    live_minutes: int,
    live_window_hours: int,
) -> int:
    if not snapshot or live_minutes >= default_minutes:
        return default_minutes
    # Resultado vencido nunca pode ser considerado cache válido. Isso cobre o
    # intervalo após o fim da janela "ao vivo", quando um scoreboard stale em
    # ``pre`` antes voltava ao cache padrão de 45 minutos.
    if overdue_pending_events(snapshot, grace_hours=max(4, live_window_hours)):
        return 0
    now = now_brt()
    before = timedelta(hours=2)
    after = timedelta(hours=max(3, live_window_hours))
    for event in snapshot.get("eventos") or []:
        event_time = parse_datetime(event.get("data_iso"))
        if event_time and event_time - before <= now <= event_time + after:
            return live_minutes
    return default_minutes


def full_refresh_due(snapshot: dict[str, Any] | None, hours: int) -> bool:
    if not snapshot or hours <= 0:
        return not snapshot
    collection = snapshot.get("coleta") or {}
    last_full = parse_datetime(collection.get("ultima_completa_em") or snapshot.get("gerado_em"))
    return not last_full or now_brt() - last_full >= timedelta(hours=hours)


def incremental_snapshot(
    spec: CompetitionSpec,
    previous: dict[str, Any],
    past_days: int,
    future_days: int,
) -> dict[str, Any]:
    now = now_brt()
    start = (now - timedelta(days=past_days)).replace(hour=0, minute=0, second=0, microsecond=0)
    end = (now + timedelta(days=future_days)).replace(hour=23, minute=59, second=59, microsecond=0)
    raw, requests = fetch_events_between(spec, start, end)
    parsed = [item for event in raw if (item := extract_event(event, spec))]
    if not parsed:
        previous_in_window = [
            item for item in (previous.get("eventos") or [])
            if (event_time := parse_datetime(item.get("data_iso"))) is not None
            and start <= event_time <= end
        ]
        if previous_in_window:
            raise RuntimeError(
                "janela incremental ESPN voltou vazia apesar de conter "
                f"{len(previous_in_window)} evento(s) no snapshot anterior"
            )
        previous_collection = previous.get("coleta") or {}
        return build_snapshot_from_normalized(
            spec,
            previous.get("eventos") or [],
            collection={
                "modo": "incremental_sem_eventos_na_janela",
                "janela_inicio": start.isoformat(),
                "janela_fim": end.isoformat(),
                "requisicoes": requests,
                "ultima_completa_em": previous_collection.get("ultima_completa_em") or previous.get("gerado_em"),
            },
        )
    merged = {
        str(item.get("event_id")): copy.deepcopy(item)
        for item in (previous.get("eventos") or [])
        if item.get("event_id")
    }
    preserve_known_phase_metadata(parsed, previous.get("eventos") or [])
    for item in parsed:
        merged[str(item["event_id"])] = item
    previous_collection = previous.get("coleta") or {}
    collection = {
        "modo": "incremental",
        "janela_inicio": start.isoformat(),
        "janela_fim": end.isoformat(),
        "requisicoes": requests,
        "ultima_completa_em": previous_collection.get("ultima_completa_em") or previous.get("gerado_em"),
    }
    return build_snapshot_from_normalized(spec, list(merged.values()), collection=collection)


def refreshed_snapshot(
    spec: CompetitionSpec,
    previous: dict[str, Any] | None,
    *,
    force_full: bool,
    full_refresh_hours: int,
    past_days: int,
    future_days: int,
) -> dict[str, Any]:
    def complete_snapshot() -> dict[str, Any]:
        raw, requests = fetch_season_events(spec)
        parsed = [item for event in raw if (item := extract_event(event, spec))]
        phase_metadata_preserved = 0
        if previous:
            phase_metadata_preserved = preserve_known_phase_metadata(
                parsed, previous.get("eventos") or []
            )
        candidate = build_snapshot_from_normalized(
            spec,
            parsed,
            collection={
                "modo": "completa",
                "requisicoes": requests,
                "ultima_completa_em": now_brt().isoformat(),
                "fases_preservadas_por_event_id": phase_metadata_preserved,
            },
        )
        if previous:
            previous_completed = {
                str(item.get("event_id")) for item in (previous.get("eventos") or [])
                if item.get("concluido") and item.get("event_id")
            }
            candidate_completed = {
                str(item.get("event_id")) for item in (candidate.get("eventos") or [])
                if item.get("concluido") and item.get("event_id")
            }
            missing = sorted(previous_completed - candidate_completed)
            if missing:
                raise RuntimeError(
                    "reconstrução completa omitiu resultados históricos já confirmados: "
                    + ", ".join(missing[:5])
                )
        return candidate

    if not previous:
        return complete_snapshot()

    # Uma reconstrução manual não deve depender primeiro da janela incremental:
    # tenta a temporada completa; se a ESPN bloquear essa consulta, ainda salva
    # a execução usando a janela recente mesclada ao último snapshot íntegro.
    if force_full:
        try:
            return complete_snapshot()
        except Exception as full_error:  # noqa: BLE001
            incremental = incremental_snapshot(spec, previous, past_days, future_days)
            collection = dict(incremental.get("coleta") or {})
            collection["reconstrucao_completa_preservada_apos_falha"] = str(full_error)
            incremental["coleta"] = collection
            return incremental

    incremental = incremental_snapshot(spec, previous, past_days, future_days)
    if not full_refresh_due(previous, full_refresh_hours):
        return incremental
    try:
        return complete_snapshot()
    except Exception as exc:  # noqa: BLE001
        collection = dict(incremental.get("coleta") or {})
        collection["reconstrucao_completa_preservada_apos_falha"] = str(exc)
        incremental["coleta"] = collection
        return incremental


def snapshot_is_fresh(path: Path, max_age_minutes: int) -> bool:
    if max_age_minutes <= 0 or not path.exists():
        return False
    try:
        data = load_json(path)
        if data.get("status") != "ok":
            return False
        if int(data.get("schema_version") or 0) != SNAPSHOT_SCHEMA_VERSION:
            return False
        generated = parse_datetime(data.get("gerado_em"))
        return bool(generated and now_brt() - generated <= timedelta(minutes=max_age_minutes))
    except Exception:  # noqa: BLE001
        return False


def validate_snapshot(snapshot: dict[str, Any], spec: CompetitionSpec) -> None:
    if int(snapshot.get("schema_version") or 0) != SNAPSHOT_SCHEMA_VERSION:
        raise ValueError(f"{spec.key}: schema de snapshot desatualizado")
    if snapshot.get("status") not in {"ok", "sem_eventos"}:
        raise ValueError(f"{spec.key}: status inválido")
    if (snapshot.get("competicao") or {}).get("espn_league") != spec.league:
        raise ValueError(f"{spec.key}: league divergente")
    events = snapshot.get("eventos") or []
    if not isinstance(events, list):
        raise ValueError(f"{spec.key}: eventos não é lista")
    ids: set[str] = set()
    for event in events:
        event_id = str(event.get("event_id") or "")
        if not event_id or event_id in ids:
            raise ValueError(f"{spec.key}: event_id ausente/duplicado")
        ids.add(event_id)
        if not event.get("mandante") or not event.get("visitante"):
            raise ValueError(f"{spec.key}: evento sem equipes")
        if event.get("concluido"):
            for side in ("mandante", "visitante"):
                if event[side].get("placar") is None:
                    raise ValueError(f"{spec.key}: finalizado sem placar")


def migrate_legacy_snapshot(snapshot: dict[str, Any], spec: CompetitionSpec) -> dict[str, Any] | None:
    """Migra com segurança um snapshot v1 para a normalização exata da v2.

    A primeira execução após a troca de schema não pode depender de a ESPN
    responder naquele instante. Todos os clubes são reclassificados a partir
    dos nomes já preservados no JSON usando somente aliases exatos; em seguida,
    equipes e contagens são reconstruídas dos eventos. Schemas desconhecidos
    continuam sendo rejeitados, sem receber apenas uma troca cosmética de número.
    """
    version = int(snapshot.get("schema_version") or 0)
    if version == SNAPSHOT_SCHEMA_VERSION:
        return None
    if version != 1 or (snapshot.get("competicao") or {}).get("chave") != spec.key:
        raise ValueError(f"{spec.key}: snapshot legado incompatível com migração segura")

    migrated = copy.deepcopy(snapshot)
    events = migrated.get("eventos") or []
    if not isinstance(events, list) or not events:
        raise ValueError(f"{spec.key}: snapshot legado sem eventos para migrar")

    team_map: dict[str, dict[str, Any]] = {}
    for event in events:
        for side in ("mandante", "visitante"):
            team = event.get(side) or {}
            # nome_espn é a evidência bruta preservada. O campo nome do schema
            # antigo pode já ter sido canonizado por aproximação; só o usamos
            # quando o nome original realmente não existe.
            source_name = team.get("nome_espn") or team.get("nome")
            canonical = serie_a_canonical_exact(source_name)
            if canonical:
                team["nome"] = canonical
            elif team.get("nome_espn"):
                team["nome"] = str(team["nome_espn"]).strip()
            team["serie_a_2026"] = bool(canonical)
            key = str(team.get("espn_id") or normalize_text(team.get("nome")))
            current = team_map.setdefault(
                key,
                {
                    "espn_id": team.get("espn_id"),
                    "nome": team.get("nome"),
                    "nome_espn": team.get("nome_espn"),
                    "sigla": team.get("sigla"),
                    "pais": team.get("pais"),
                    "serie_a_2026": bool(canonical),
                    "jogos": 0,
                },
            )
            current["jogos"] += 1
            current["serie_a_2026"] = bool(current["serie_a_2026"] or canonical)

    migrated["schema_version"] = SNAPSHOT_SCHEMA_VERSION
    migrated["equipes"] = sorted(
        team_map.values(), key=lambda item: normalize_text(item.get("nome"))
    )
    summary = dict(migrated.get("resumo") or {})
    summary.update(
        {
            "eventos": len(events),
            "finalizados": sum(bool(event.get("concluido")) for event in events),
            "pendentes": sum(not bool(event.get("concluido")) for event in events),
            "equipes": len(team_map),
            "equipes_serie_a_2026": sum(
                bool(team.get("serie_a_2026")) for team in team_map.values()
            ),
        }
    )
    migrated["resumo"] = summary
    migrated["migracao_schema"] = {
        "origem": 1,
        "destino": SNAPSHOT_SCHEMA_VERSION,
        "regra": "reclassificação por aliases exatos preservando eventos ESPN",
    }
    validate_snapshot(migrated, spec)
    return migrated


def preserved_snapshot_age_warnings(
    snapshot: dict[str, Any] | None,
    *,
    max_snapshot_age_hours: int = 24,
) -> list[str]:
    """Idade do fallback é observabilidade, não evidência factual de erro.

    Um snapshot com 46h pode continuar perfeitamente válido quando o próximo
    jogo conhecido ainda está no futuro. O que invalida o AF é existir partida
    na janela crítica ou vencida sem confirmação, e não a passagem arbitrária
    de 24 horas.
    """
    if not snapshot:
        return []
    generated = parse_datetime(snapshot.get("gerado_em"))
    if not generated:
        return ["snapshot anterior sem horário válido"]
    age = now_brt() - generated
    if age > timedelta(hours=max_snapshot_age_hours):
        return [
            f"snapshot anterior tem {age.total_seconds() / 3600:.1f}h; "
            f"limite de observabilidade={max_snapshot_age_hours}h (não bloqueante sem fato esportivo novo)"
        ]
    return []


def preserved_snapshot_live_warnings(
    snapshot: dict[str, Any] | None,
    *,
    live_window_hours: int,
) -> list[str]:
    """Registra partidas em curso sem transformá-las em falha do AF.

    Um placar parcial não é um novo fato para o modelo continental: enquanto a
    partida não estiver concluída, o cenário probabilístico continua sendo o
    mesmo do pré-jogo. O warning existe apenas para observabilidade.
    """
    if not snapshot:
        return []
    now = now_brt()
    after = timedelta(hours=max(4, live_window_hours))
    warnings: list[str] = []
    for event in snapshot.get("eventos") or []:
        if event.get("concluido") or _evento_adiado_ou_cancelado(event):
            continue
        event_time = parse_datetime(event.get("data_iso"))
        if event_time and event_time <= now <= event_time + after:
            warnings.append(
                "jogo iniciado ainda sem FINAL confirmado; AF pré-jogo preservado: "
                f"{event.get('event_id')}"
            )
    return warnings


def preserved_snapshot_safe_for_af(
    snapshot: dict[str, Any] | None,
    *,
    live_window_hours: int,
    max_snapshot_age_hours: int = 24,
) -> tuple[bool, list[str]]:
    """Aceita fallback enquanto não existir resultado provavelmente vencido.

    A idade isolada do arquivo não torna uma fotografia factual insegura. Uma
    partida AO VIVO também não invalida o AF: placar parcial não entra no modelo
    continental. O fallback só é bloqueado quando a estrutura não pode alimentar
    o AF ou quando uma partida já passou da janela máxima de duração e continua
    sem resultado confirmado mesmo após a tentativa individual pelo ``summary``.
    """
    reasons: list[str] = []
    if not snapshot or snapshot.get("status") != "ok":
        return False, ["snapshot anterior ausente ou inválido"]
    try:
        validate_competition_snapshot_structure(snapshot)
    except ContinentalDataNotReady as exc:
        return False, [f"snapshot anterior não simulável: {exc}"]

    # Mantém o argumento por compatibilidade e para que o chamador possa gerar
    # preserved_snapshot_age_warnings com o mesmo limite. Não adiciona idade a
    # `reasons`: sem fato esportivo novo, idade é alerta e não bloqueio.
    _ = max_snapshot_age_hours

    now = now_brt()
    after = timedelta(hours=max(4, live_window_hours))
    for event in snapshot.get("eventos") or []:
        if event.get("concluido") or _evento_adiado_ou_cancelado(event):
            continue
        event_time = parse_datetime(event.get("data_iso"))
        if not event_time:
            continue
        if event_time < now - after:
            reasons.append(
                f"há jogo vencido sem resultado confirmado: {event.get('event_id')}"
            )
            break
    return not reasons, reasons

def run_update(
    force: bool,
    strict: bool,
    max_age_minutes: int,
    *,
    live_cache_minutes: int = 5,
    live_window_hours: int = 4,
    full_refresh_hours: int = 168,
    force_full: bool = False,
    past_days: int = 21,
    future_days: int = 120,
    documental_only: bool = False,
) -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    before_snapshots = load_existing_snapshots()
    before_hash = snapshots_state_hash(before_snapshots)
    audit_rows: list[dict[str, Any]] = []
    failures: list[str] = []
    blocking_failures: list[str] = []
    for spec in COMPETITIONS:
        path = DATA_DIR / spec.filename
        previous: dict[str, Any] | None = None
        if path.exists():
            previous = load_json(path)
            migrated = migrate_legacy_snapshot(previous, spec)
            if migrated is not None:
                write_json_atomic(path, migrated)
                previous = migrated
        cache_minutes = effective_cache_minutes(
            previous, max_age_minutes, live_cache_minutes, live_window_hours
        )
        # Apply a verified FINAL even when ESPN is unavailable or a cache is fresh.
        # Rebuild the normal snapshot and run the existing validation pipeline.
        if previous:
            corrected = copy.deepcopy(previous.get("eventos") or [])
            apply_confirmed_event_overrides(spec, corrected)
            new_final = any(e.get("concluido") and not old.get("concluido")
                            for old, e in zip(previous.get("eventos") or [], corrected))
            if new_final:
                snapshot = build_snapshot_from_normalized(spec, corrected,
                    collection={**(previous.get("coleta") or {}), "modo": "reconciliacao_documental_cf_r1"})
                validate_snapshot(snapshot, spec)
                structural = validate_competition_snapshot_structure(snapshot)
                snapshot["validacao_af"] = {"status": "pronto", "fase": structural.get("fase"),
                    "fase_ordem": structural.get("fase_ordem"), "chaves": structural.get("chaves"),
                    "equipes_ativas": structural.get("equipes_ativas")}
                write_json_atomic(path, snapshot)
                previous = snapshot
        if documental_only:
            if previous is None:
                raise ValueError(f"{spec.key}: snapshot ausente para reconciliação documental")
            validate_snapshot(previous, spec)
            validate_competition_snapshot_structure(previous)
            assert_no_overdue_pending(previous, spec, grace_hours=max(4, live_window_hours))
            audit_rows.append({"competicao": spec.key, "status": "preservado_apos_falha_seguro",
                "arquivo": str(path.relative_to(ROOT)), "gerado_em": previous.get("gerado_em"),
                "eventos": (previous.get("resumo") or {}).get("eventos", 0),
                "coleta": previous.get("coleta") or {},
                "motivo": "reconciliação documental local; sem coleta de provedor"})
            continue
        if not force and snapshot_is_fresh(path, cache_minutes):
            previous = load_json(path)
            audit_rows.append(
                {
                    "competicao": spec.key,
                    "status": "cache_valido",
                    "arquivo": str(path.relative_to(ROOT)),
                    "gerado_em": previous.get("gerado_em"),
                    "cache_efetivo_minutos": cache_minutes,
                    "eventos": (previous.get("resumo") or {}).get("eventos", 0),
                    "coleta": previous.get("coleta") or {},
                }
            )
            continue
        try:
            snapshot = refreshed_snapshot(
                spec,
                previous,
                force_full=force_full,
                full_refresh_hours=full_refresh_hours,
                past_days=past_days,
                future_days=future_days,
            )
            snapshot, summary_refresh = refresh_started_pending_with_summaries(
                spec, snapshot, grace_hours=max(4, live_window_hours)
            )
            snapshot, api_football_refresh = refresh_started_pending_with_api_football(
                spec, snapshot
            )
            snapshot, api_football_penalties = refresh_completed_penalty_events_with_api_football(
                spec, snapshot
            )
            snapshot = stabilize_unfinished_events_for_af(snapshot, previous)
            assert_no_overdue_pending(
                snapshot, spec, grace_hours=max(4, live_window_hours)
            )
            validate_snapshot(snapshot, spec)
            if snapshot.get("status") == "ok":
                try:
                    structural = validate_competition_snapshot_structure(snapshot)
                except ContinentalDataNotReady as exc:
                    raise ValueError(f"snapshot não está pronto para o AF: {exc}") from exc
                snapshot["validacao_af"] = {
                    "status": "pronto",
                    "fase": structural.get("fase"),
                    "fase_ordem": structural.get("fase_ordem"),
                    "chaves": structural.get("chaves"),
                    "equipes_ativas": structural.get("equipes_ativas"),
                }
            if snapshot.get("status") != "ok":
                raise ValueError("ESPN não retornou eventos normalizáveis")
            write_json_atomic(path, snapshot)
            audit_rows.append(
                {
                    "competicao": spec.key,
                    "status": "atualizado",
                    "arquivo": str(path.relative_to(ROOT)),
                    "gerado_em": snapshot.get("gerado_em"),
                    "cache_efetivo_minutos": cache_minutes,
                    "eventos": snapshot["resumo"]["eventos"],
                    "finalizados": snapshot["resumo"]["finalizados"],
                    "pendentes": snapshot["resumo"]["pendentes"],
                    "fase_atual": snapshot.get("fase_atual"),
                    "summary_partidas_iniciadas": summary_refresh,
                    "api_football_resgate_resultados": api_football_refresh,
                    "api_football_auditoria_penaltis": api_football_penalties,
                    "coleta": snapshot.get("coleta") or {},
                }
            )
        except Exception as exc:  # noqa: BLE001
            message = f"{spec.key}: {type(exc).__name__}: {exc}"
            failures.append(message)
            previous = load_json(path) if path.exists() else None
            previous_compatible = bool(
                previous and int(previous.get("schema_version") or 0) == SNAPSHOT_SCHEMA_VERSION
            )
            if strict or not previous_compatible:
                raise RuntimeError(message) from exc

            # Se o scoreboard amplo falhar justamente durante/depois do jogo,
            # tenta o summary individual antes de decidir preservar o snapshot.
            # Um FINAL confirmado aqui é suficiente para atualizar a fotografia
            # continental e liberar o recálculo do AF sem esperar o próximo run.
            summary_rescue: dict[str, Any] = {
                "consultados": 0, "confirmados": 0, "atualizados": 0,
                "ao_vivo": [], "finalizados": [], "pendentes": [], "pendentes_vencidos": [], "erros": [],
            }
            api_football_rescue: dict[str, Any] = {
                "consultados": 0, "finalizados": [], "requisicoes": 0, "erros": [],
            }
            api_football_penalty_rescue: dict[str, Any] = {
                "consultados": 0, "corrigidos": [], "requisicoes": 0, "erros": [],
            }
            rescued = previous
            try:
                rescued, summary_rescue = refresh_started_pending_with_summaries(
                    spec, previous, grace_hours=max(4, live_window_hours)
                )
                rescued, api_football_rescue = refresh_started_pending_with_api_football(
                    spec, rescued
                )
                rescued, api_football_penalty_rescue = refresh_completed_penalty_events_with_api_football(
                    spec, rescued
                )
                rescued = stabilize_unfinished_events_for_af(rescued, previous)
                assert_no_overdue_pending(
                    rescued, spec, grace_hours=max(4, live_window_hours)
                )
                validate_snapshot(rescued, spec)
                if rescued.get("status") == "ok":
                    structural = validate_competition_snapshot_structure(rescued)
                    rescued["validacao_af"] = {
                        "status": "pronto",
                        "fase": structural.get("fase"),
                        "fase_ordem": structural.get("fase_ordem"),
                        "chaves": structural.get("chaves"),
                        "equipes_ativas": structural.get("equipes_ativas"),
                    }
            except Exception as rescue_exc:  # noqa: BLE001
                summary_rescue = dict(summary_rescue)
                summary_rescue.setdefault("erros", []).append(
                    f"resgate: {type(rescue_exc).__name__}: {rescue_exc}"
                )
                rescued = previous

            if snapshots_state_hash({spec.key: rescued}) != snapshots_state_hash({spec.key: previous}):
                # A única mudança relevante permitida aqui é factual (por exemplo,
                # LIVE -> FINAL). Publica o snapshot recuperado e deixa o gate do AF
                # perceber a mudança esportiva normalmente.
                write_json_atomic(path, rescued)
                audit_rows.append(
                    {
                        "competicao": spec.key,
                        "status": "atualizado",
                        "arquivo": str(path.relative_to(ROOT)),
                        "gerado_em": rescued.get("gerado_em"),
                        "cache_efetivo_minutos": cache_minutes,
                        "eventos": (rescued.get("resumo") or {}).get("eventos", 0),
                        "finalizados": (rescued.get("resumo") or {}).get("finalizados", 0),
                        "pendentes": (rescued.get("resumo") or {}).get("pendentes", 0),
                        "fase_atual": rescued.get("fase_atual"),
                        "recuperacao": "summary_individual_apos_falha_scoreboard",
                        "erro_scoreboard": message,
                        "summary_partidas_iniciadas": summary_rescue,
                        "api_football_resgate_resultados": api_football_rescue,
                        "api_football_auditoria_penaltis": api_football_penalty_rescue,
                        "coleta": rescued.get("coleta") or {},
                    }
                )
                continue

            safe_preserved, safe_reasons = preserved_snapshot_safe_for_af(
                previous, live_window_hours=live_window_hours
            )
            age_warnings = preserved_snapshot_age_warnings(previous)
            live_warnings = preserved_snapshot_live_warnings(
                previous, live_window_hours=live_window_hours
            )
            if not safe_preserved:
                blocking_failures.append(
                    f"{spec.key}: snapshot preservado não é seguro para o AF: "
                    + "; ".join(safe_reasons)
                )
            audit_rows.append(
                {
                    "competicao": spec.key,
                    "status": (
                        "preservado_apos_falha_seguro" if safe_preserved
                        else "preservado_apos_falha"
                    ),
                    "arquivo": str(path.relative_to(ROOT)),
                    "gerado_em": previous.get("gerado_em"),
                    "cache_efetivo_minutos": cache_minutes,
                    "erro": message,
                    "fallback_seguro_para_af": safe_preserved,
                    "motivos_fallback": safe_reasons,
                    "alertas_fallback": age_warnings + live_warnings,
                    "summary_partidas_iniciadas": summary_rescue,
                    "api_football_resgate_resultados": api_football_rescue,
                }
            )
    after_snapshots = load_existing_snapshots()
    after_hash = snapshots_state_hash(after_snapshots)
    # R10R26: um snapshot de setembro pode ser estruturalmente válido, mas
    # omitir toda a semifinal de outubro. Não permitir Monte Carlo com essa
    # fotografia só porque o último scoreboard falhou sem partidas pendentes.
    from verificar_cobertura_continental import load_coverage
    try:
        official_gaps = load_coverage()
    except (OSError, ValueError, KeyError) as coverage_exc:
        official_gaps = [{"motivo": "agenda_indisponivel", "erro": str(coverage_exc)}]
    if official_gaps:
        blocking_failures.append(
            "agenda CONMEBOL não reconciliada com os snapshots: "
            + "; ".join(
                f"{gap.get('competicao', '')} {gap.get('jogo', '')} {gap.get('motivo', '')}"
                for gap in official_gaps[:8]
            )
        )
    accepted_rows = {"atualizado", "cache_valido", "preservado_apos_falha_seguro"}
    ready = (
        not blocking_failures
        and len(after_snapshots) == len(COMPETITIONS)
        and all(snapshot.get("status") == "ok" for snapshot in after_snapshots.values())
        and all(row.get("status") in accepted_rows for row in audit_rows)
    )
    preserved_count = sum(
        1 for row in audit_rows
        if str(row.get("status") or "").startswith("preservado_apos_falha")
    )
    audit = {
        "schema_version": 2,
        "projeto": "AF-Previsão Continental",
        "etapa": "Execução 2.5 — coleta independente e incremental das competições que alteram vagas",
        "gerado_em": now_brt().isoformat(),
        "status": "ok" if ready else "parcial_com_snapshot_preservado",
        # Compatibilidade: este campo histórico significa "seguro para o AF".
        # HOTFIX 8 separa explicitamente isso de frescor da agenda operacional.
        "coleta_confiavel": ready,
        "af_snapshot_seguro": ready,
        "agenda_operacional_fresca": bool(ready and preserved_count == 0),
        "snapshots_preservados": preserved_count,
        "mudanca_esportiva": before_hash != after_hash,
        "hash_estado_antes": before_hash,
        "hash_estado_depois": after_hash,
        "fonte": "Snapshots existentes + fontes documentais certificadas; sem nova coleta" if documental_only else "ESPN + API-Football contingencial",
        "temporada": SEASON,
        "competicoes": audit_rows,
        "falhas": failures,
        "falhas_bloqueantes": blocking_failures,
        "cobertura_agenda_oficial": {"ok": not official_gaps, "pendencias": official_gaps},
        "fontes_totalmente_atualizadas": not failures and not documental_only,
        "snapshots_prontos_para_af": ready,
        "regras_operacionais": {
            "cache_padrao_minutos": max_age_minutes,
            "cache_janela_de_jogo_minutos": live_cache_minutes,
            "janela_de_jogo_horas_apos_inicio": live_window_hours,
            "janela_incremental_dias_passado": past_days,
            "janela_incremental_dias_futuro": future_days,
            "janela_scoreboard_dias": SCOREBOARD_WINDOW_DAYS,
            "fallback_janela_scoreboard": "subdivisão progressiva até 1 dia em erro HTTP/transporte",
            "reconstrucao_completa_horas": full_refresh_hours,
            "falha_de_rede": "preserva o último snapshot íntegro; --strict transforma a falha em erro",
            "nenhum_json_vazio": True,
        },
    }
    write_json_atomic(AUDIT_PATH, audit)
    write_github_outputs(
        {
            "continental_ready": str(ready).lower(),
            "continental_changed": str(before_hash != after_hash).lower(),
            "continental_status": audit["status"],
            "continental_hash_before": before_hash,
            "continental_hash_after": after_hash,
            "continental_failures": " | ".join(failures),
        }
    )
    return audit


def self_test() -> None:
    spec = COMPETITIONS[1]
    synthetic = {
        "id": "123",
        "date": "2026-07-10T00:30:00Z",
        "week": {"number": 7},
        "season": {"name": "2026"},
        "status": {"type": {"state": "post", "completed": True, "detail": "Final"}},
        "competitions": [
            {
                "type": {"text": "Quartas de final"},
                "venue": {"fullName": "Estádio Teste"},
                "competitors": [
                    {
                        "homeAway": "home",
                        "winner": True,
                        "score": "2",
                        "team": {"id": "1", "displayName": "Palmeiras", "abbreviation": "PAL"},
                    },
                    {
                        "homeAway": "away",
                        "winner": False,
                        "score": "1",
                        "team": {"id": "2", "displayName": "River Plate", "abbreviation": "RIV", "countryCode": "ARG"},
                    },
                ],
            }
        ],
    }
    # R10R26: reproduz HTTP 400 em intervalo, inclusive de um dia, sem rede.
    # Data simples é a via alternativa documentada do scoreboard ESPN.
    attempts = []
    def mock_espn_day(url):
        attempts.append(url)
        if "dates=20260929-20260929" in url or "dates=20260929-20261001" in url:
            raise RuntimeError("HTTP 400 Bad Request")
        if "dates=20260929&" in url:
            return {"events": [{"id": "fixture-2026-09-29"}]}
        if "dates=20260930-20261001" in url:
            return {"events": [{"id": "fixture-2026-09-30"}]}
        raise AssertionError(f"requisição inesperada: {url}")
    day_events, day_calls = _scoreboard_payload_resilient(
        spec, datetime(2026, 9, 29, tzinfo=BRT),
        datetime(2026, 9, 29, 23, 59, tzinfo=BRT), fetcher=mock_espn_day,
    )
    assert day_calls == 1 and day_events[0]["id"] == "fixture-2026-09-29"
    assert any("dates=20260929&" in url for url in attempts)
    # Se nem a data simples responder, não declarar sucesso nem zerar a fase.
    def mock_espn_failure(url):
        raise RuntimeError("HTTP 400")
    try:
        _scoreboard_payload_resilient(
            spec, datetime(2026, 9, 29, tzinfo=BRT),
            datetime(2026, 9, 29, tzinfo=BRT), fetcher=mock_espn_failure,
        )
    except RuntimeError as exc:
        assert "data simples 20260929" in str(exc)
    else:
        raise AssertionError("falha dupla ESPN não pode ser ignorada")
    parsed = extract_event(synthetic, spec)
    assert parsed is not None
    assert parsed["fase_ordem"] == 700
    assert parsed["mandante"]["nome"] == "Palmeiras"
    assert parsed["mandante"]["serie_a_2026"] is True
    assert parsed["visitante"]["pais"] == "ARG"
    assert parsed["vencedor"] == "Palmeiras"
    assert serie_a_canonical_exact("América Mineiro", "América-MG", "AMG") is None
    assert serie_a_canonical_exact("Botafogo-PB") is None
    assert serie_a_canonical_exact("Vitória-ES") is None
    assert serie_a_canonical_exact("Atlético-MG", "Atlético Mineiro") == "Atlético-MG"
    snapshot = build_snapshot(spec, [synthetic])
    validate_snapshot(snapshot, spec)
    assert snapshot["resumo"]["eventos"] == 1
    assert snapshot["fase_atual"]["status"] == "encerrada"

    legacy = json.loads(json.dumps(snapshot))
    legacy["schema_version"] = 1
    legacy["eventos"][0]["visitante"].update(
        {"nome": "Botafogo", "nome_espn": "Botafogo-PB", "sigla": "BOT", "serie_a_2026": True}
    )
    migrated = migrate_legacy_snapshot(legacy, spec)
    assert migrated is not None and migrated["schema_version"] == SNAPSHOT_SCHEMA_VERSION
    assert migrated["eventos"][0]["mandante"]["serie_a_2026"] is True
    assert migrated["eventos"][0]["visitante"]["nome"] == "Botafogo-PB"
    assert migrated["eventos"][0]["visitante"]["serie_a_2026"] is False

    pending = json.loads(json.dumps(synthetic))
    pending["id"] = "124"
    pending["status"]["type"] = {"state": "pre", "completed": False, "detail": "Agendado"}
    pending["competitions"][0]["type"]["text"] = "Semifinal"
    pending["competitions"][0]["competitors"][0]["score"] = None
    pending["competitions"][0]["competitors"][1]["score"] = None
    current = build_snapshot(spec, [synthetic, pending])
    assert current["fase_atual"]["ordem"] == 800
    assert current["fase_atual"]["eventos_pendentes"] == 1

    # Regressão: duas das oito voltas terminaram antes das outras seis. A fase
    # completa continua tendo 16 equipes e não pode ser reduzida às pendentes.
    mixed_stage: list[dict[str, Any]] = []
    for tie in range(8):
        first = f"Equipe {2 * tie:02d}"
        second = f"Equipe {2 * tie + 1:02d}"
        for leg, (home, away, when) in enumerate((
            (first, second, "2026-07-21T20:00:00-03:00"),
            (second, first, "2026-07-28T20:00:00-03:00"),
        ), start=1):
            completed = leg == 1 or tie < 2
            mixed_stage.append({
                "event_id": f"mixed-{tie}-{leg}",
                "data_iso": when,
                "concluido": completed,
                "fase": "Ida" if leg == 1 else "Volta",
                "fase_ordem": 100,
                "mandante": {"nome": home},
                "visitante": {"nome": away},
            })
    mixed_stage.append({
        "event_id": "mixed-fase-antiga",
        "data_iso": "2026-04-02T20:00:00-03:00",
        "concluido": True,
        "fase": "Fase não identificada",
        "fase_ordem": 100,
        "mandante": {"nome": "Equipe antiga A"},
        "visitante": {"nome": "Equipe antiga B"},
    })
    normalize_active_knockout_stage(mixed_stage)
    rebuilt = detect_current_stage(mixed_stage)
    assert rebuilt["ordem"] == 600
    assert rebuilt["eventos"] == 16
    assert rebuilt["eventos_pendentes"] == 6

    # Regressão 2026-08-22: uma oitava atrasada continua pendente enquanto a
    # ESPN já publica as quartas como simples "Ida/Volta". Antes, as quartas
    # ficavam com fase_ordem=100 e eram misturadas a TODO o histórico genérico,
    # produzindo erros como "49 equipes, 68 chaves". A fase atrasada deve
    # permanecer corrente (600) e a coorte futura deve ser normalizada para 700.
    overlapping: list[dict[str, Any]] = []

    def normalized_test_event(
        event_id: str,
        when: str,
        home: str,
        away: str,
        *,
        rank: int,
        label: str,
        completed: bool,
        home_goals: int | None = None,
        away_goals: int | None = None,
    ) -> dict[str, Any]:
        winner = None
        if completed and home_goals is not None and away_goals is not None:
            if home_goals > away_goals:
                winner = home
            elif away_goals > home_goals:
                winner = away
        return {
            "event_id": event_id,
            "data_iso": when,
            "estado": "post" if completed else "pre",
            "concluido": completed,
            "status": "Finalizado" if completed else "Agendado",
            "fase": label,
            "fase_ordem": rank,
            "semana": None,
            "perna": None,
            "estadio": "Arena",
            "mandante": {
                "espn_id": f"{event_id}-h",
                "nome": home,
                "nome_espn": home,
                "sigla": "H",
                "pais": "ARG",
                "serie_a_2026": False,
                "mandante": True,
                "vencedor": winner == home,
                "placar": home_goals,
            },
            "visitante": {
                "espn_id": f"{event_id}-a",
                "nome": away,
                "nome_espn": away,
                "sigla": "A",
                "pais": "ARG",
                "serie_a_2026": False,
                "mandante": False,
                "vencedor": winner == away,
                "placar": away_goals,
            },
            "vencedor": winner,
            "penaltis": False,
        }

    # Oitavas: sete chaves encerradas e uma volta adiada ainda pendente.
    for tie in range(8):
        a = f"R16 {2 * tie:02d}"
        b = f"R16 {2 * tie + 1:02d}"
        overlapping.append(normalized_test_event(
            f"r16-{tie}-1", "2026-08-12T20:00:00-03:00", a, b,
            rank=600, label="Oitavas de final", completed=True, home_goals=2, away_goals=0,
        ))
        second_completed = tie < 7
        overlapping.append(normalized_test_event(
            f"r16-{tie}-2",
            "2026-08-19T20:00:00-03:00" if second_completed else "2026-08-25T21:30:00-03:00",
            b, a, rank=600, label="Oitavas de final", completed=second_completed,
            home_goals=0 if second_completed else None,
            away_goals=1 if second_completed else None,
        ))

    # Quartas futuras já expostas, mas degradadas para fase genérica=100.
    quarterfinalists = [f"R16 {2 * tie:02d}" for tie in range(8)]
    for tie in range(4):
        a = quarterfinalists[2 * tie]
        b = quarterfinalists[2 * tie + 1]
        overlapping.append(normalized_test_event(
            f"qf-{tie}-1", "2026-09-16T20:00:00-03:00", a, b,
            rank=100, label="Ida", completed=False,
        ))
        overlapping.append(normalized_test_event(
            f"qf-{tie}-2", "2026-09-23T20:00:00-03:00", b, a,
            rank=100, label="Volta", completed=False,
        ))

    # Ruído histórico genérico que não pode contaminar as quartas futuras.
    for old in range(20):
        overlapping.append(normalized_test_event(
            f"old-{old}", "2026-03-01T20:00:00-03:00",
            f"Hist {old:02d}A", f"Hist {old:02d}B",
            rank=100, label="Fase não identificada", completed=True, home_goals=1, away_goals=0,
        ))

    normalized_count = normalize_generic_pending_knockout_cohorts(overlapping)
    assert normalized_count == 8
    assert all(
        event["fase_ordem"] == 700 and event["fase"] == "Quartas de final"
        for event in overlapping if str(event.get("event_id", "")).startswith("qf-")
    )
    normalize_active_knockout_stage(overlapping)
    overlap_snapshot = build_snapshot_from_normalized(spec, overlapping)
    assert overlap_snapshot["fase_atual"]["ordem"] == 600
    assert overlap_snapshot["fase_atual"]["eventos"] == 16
    assert overlap_snapshot["fase_atual"]["eventos_pendentes"] == 1
    overlap_structure = validate_competition_snapshot_structure(overlap_snapshot)
    assert overlap_structure["fase_ordem"] == 600
    assert overlap_structure["chaves"] == 8

    # Regressão 2026-08-23: a ESPN pode publicar só PARTE das quartas. A fase
    # futura parcial também precisa sair do rank 100; caso contrário o mesmo
    # histórico genérico volta a contaminar a fase corrente.
    partial_overlap = [
        copy.deepcopy(event) for event in overlapping
        if not str(event.get("event_id", "")).startswith("qf-")
        or str(event.get("event_id", "")).startswith(("qf-0-", "qf-1-", "qf-2-"))
    ]
    for event in partial_overlap:
        if str(event.get("event_id", "")).startswith("qf-"):
            event["fase_ordem"] = 100
            event["fase"] = "Ida" if str(event.get("event_id", "")).endswith("-1") else "Volta"
    partial_changed = normalize_generic_pending_knockout_cohorts(partial_overlap)
    assert partial_changed == 6
    assert all(
        event["fase_ordem"] == 700
        for event in partial_overlap if str(event.get("event_id", "")).startswith("qf-")
    )
    normalize_active_knockout_stage(partial_overlap)
    partial_snapshot = build_snapshot_from_normalized(spec, partial_overlap)
    assert partial_snapshot["fase_atual"]["ordem"] == 600
    partial_structure = validate_competition_snapshot_structure(partial_snapshot)
    assert partial_structure["fase_ordem"] == 600
    assert partial_structure["chaves"] == 8

    # Idade isolada não pode derrubar o Brasileirão quando não há fato
    # continental novo: reproduz exatamente o fallback de ~46,3h observado.
    stale_but_factually_safe = copy.deepcopy(overlap_snapshot)
    stale_but_factually_safe["gerado_em"] = (now_brt() - timedelta(hours=46.3)).isoformat()
    # O autoteste precisa continuar determinístico depois das datas sintéticas
    # de 2026: posiciona apenas suas pendências fora da janela crítica atual.
    for index, event in enumerate(
        item for item in stale_but_factually_safe["eventos"] if not item.get("concluido")
    ):
        event["data_iso"] = (now_brt() + timedelta(days=7, minutes=index)).isoformat()
    safe, reasons = preserved_snapshot_safe_for_af(
        stale_but_factually_safe, live_window_hours=4
    )
    assert safe and reasons == []
    age_alerts = preserved_snapshot_age_warnings(stale_but_factually_safe)
    assert age_alerts and "não bloqueante" in age_alerts[0]

    # Regressão 2026-09-15: partida AO VIVO sem resposta do scoreboard não pode
    # derrubar Atualizar Brasileirão nem forçar Monte Carlo por placar parcial.
    live_preserved = copy.deepcopy(stale_but_factually_safe)
    live_event = next(event for event in live_preserved["eventos"] if not event.get("concluido"))
    live_event["data_iso"] = (now_brt() - timedelta(hours=1)).isoformat()
    live_event["estado"] = "pre"
    live_event["status"] = "Agendado"
    safe, reasons = preserved_snapshot_safe_for_af(live_preserved, live_window_hours=4)
    assert safe and reasons == []
    live_alerts = preserved_snapshot_live_warnings(live_preserved, live_window_hours=4)
    assert live_alerts and str(live_event.get("event_id")) in live_alerts[0]

    live_scoreboard = copy.deepcopy(live_preserved)
    live_score_event = next(
        event for event in live_scoreboard["eventos"]
        if event.get("event_id") == live_event.get("event_id")
    )
    live_score_event["estado"] = "in"
    live_score_event["status"] = "67'"
    live_score_event["mandante"]["placar"] = 1
    live_score_event["visitante"]["placar"] = 0
    stabilize_unfinished_events_for_af(live_scoreboard, live_preserved)
    assert snapshots_state_hash({spec.key: live_scoreboard}) == snapshots_state_hash({spec.key: live_preserved})

    final_scoreboard = copy.deepcopy(live_preserved)
    final_event = next(
        event for event in final_scoreboard["eventos"]
        if event.get("event_id") == live_event.get("event_id")
    )
    final_event["estado"] = "post"
    final_event["status"] = "Finalizado"
    final_event["concluido"] = True
    final_event["mandante"]["placar"] = 2
    final_event["visitante"]["placar"] = 1
    final_event["mandante"]["vencedor"] = True
    final_event["visitante"]["vencedor"] = False
    final_event["vencedor"] = final_event["mandante"]["nome"]
    stabilize_unfinished_events_for_af(final_scoreboard, live_preserved)
    assert snapshots_state_hash({spec.key: final_scoreboard}) != snapshots_state_hash({spec.key: live_preserved})

    # Continua fail-closed quando existe jogo vencido sem confirmação.
    overdue_preserved = copy.deepcopy(stale_but_factually_safe)
    pending_event = next(event for event in overdue_preserved["eventos"] if not event.get("concluido"))
    pending_event["data_iso"] = (now_brt() - timedelta(hours=8)).isoformat()
    safe, reasons = preserved_snapshot_safe_for_af(overdue_preserved, live_window_hours=4)
    assert not safe and any("vencido" in reason for reason in reasons)

    # Regressão pós-apito da Copa do Brasil: quando a última pendência vira
    # finalizada, a ESPN pode substituir TODOS os rótulos da fase por textos
    # operacionais. O snapshot anterior é a fonte autoritativa da fase pelo
    # mesmo event_id; placares e vencedores continuam vindo da coleta fresca.
    previous_round: list[dict[str, Any]] = []
    fresh_round: list[dict[str, Any]] = []
    for tie in range(8):
        first = f"Oitavas {2 * tie:02d}"
        second = f"Oitavas {2 * tie + 1:02d}"
        for leg, (home, away, when) in enumerate((
            (first, second, "2026-07-30T20:00:00-03:00"),
            (second, first, "2026-08-06T20:00:00-03:00"),
        ), start=1):
            event_id = f"closed-{tie}-{leg}"
            base = {
                "event_id": event_id,
                "data_iso": when,
                "estado": "post",
                "concluido": True,
                "status": "Finalizado",
                "fase": "Oitavas de final",
                "fase_ordem": 600,
                "semana": None,
                "perna": leg,
                "estadio": "Arena",
                "mandante": {"espn_id": f"h-{tie}-{leg}", "nome": home, "nome_espn": home, "sigla": "H", "pais": "BRA", "serie_a_2026": False, "mandante": True, "vencedor": leg == 1, "placar": 1 if leg == 1 else 0},
                "visitante": {"espn_id": f"a-{tie}-{leg}", "nome": away, "nome_espn": away, "sigla": "A", "pais": "BRA", "serie_a_2026": False, "mandante": False, "vencedor": False, "placar": 0},
                "vencedor": home if leg == 1 else None,
                "penaltis": False,
            }
            previous_round.append(copy.deepcopy(base))
            degraded = copy.deepcopy(base)
            degraded["fase"] = f"Volta - {first} avança no agregado" if leg == 2 else "Ida"
            degraded["fase_ordem"] = 100
            fresh_round.append(degraded)
    assert preserve_known_phase_metadata(fresh_round, previous_round) == 16
    rebuilt_closed = build_snapshot_from_normalized(spec, fresh_round)
    assert rebuilt_closed["fase_atual"]["ordem"] == 600
    assert rebuilt_closed["fase_atual"]["eventos"] == 16
    assert rebuilt_closed["fase_atual"]["eventos_pendentes"] == 0

    # E sem snapshot anterior o fallback cronológico ainda precisa reconstruir
    # a última eliminatória, evitando 125 equipes / 118 chaves.
    generic_closed = copy.deepcopy(fresh_round)
    for event in generic_closed:
        event["fase"] = "Fase não identificada"
        event["fase_ordem"] = 100
    normalize_completed_knockout_stage(generic_closed)
    inferred_closed = detect_current_stage(generic_closed)
    assert inferred_closed["ordem"] == 600
    assert inferred_closed["eventos"] == 16

    now = now_brt()
    live_snapshot = build_snapshot_from_normalized(
        spec,
        [{
            **parsed,
            "event_id": "live-cache",
            "data_iso": (now - timedelta(hours=1)).isoformat(),
            "concluido": False,
            "estado": "in",
        }],
    )
    assert effective_cache_minutes(live_snapshot, 45, 5, 4) == 5
    old_snapshot = copy.deepcopy(live_snapshot)
    old_snapshot["eventos"][0]["data_iso"] = (now - timedelta(days=2)).isoformat()
    assert effective_cache_minutes(old_snapshot, 45, 5, 4) == 0

    # Regressão: scoreboard amplo pode ficar em ``pre`` após o término. O
    # summary individual deve fechar a partida antes de o snapshot ser aceito.
    pending_overdue = build_snapshot_from_normalized(
        spec,
        [{
            "event_id": "summary-overdue",
            "data_iso": (now - timedelta(hours=8)).isoformat(),
            "estado": "pre",
            "concluido": False,
            "status": "Agendado",
            "fase": "Oitavas de final",
            "fase_ordem": 600,
            "semana": None,
            "perna": 2,
            "estadio": "Arena",
            "mandante": {"espn_id": "1", "nome": "Flamengo", "nome_espn": "Flamengo", "sigla": "FLA", "pais": "BRA", "serie_a_2026": True, "mandante": True, "vencedor": False, "placar": 0},
            "visitante": {"espn_id": "2", "nome": "Palmeiras", "nome_espn": "Palmeiras", "sigla": "PAL", "pais": "BRA", "serie_a_2026": True, "mandante": False, "vencedor": False, "placar": 0},
            "vencedor": None,
            "penaltis": False,
        }],
    )
    original_fetch = globals()["fetch_json"]
    try:
        def fake_summary(url: str, timeout: int = 30, attempts: int = 3) -> dict[str, Any]:
            del url, timeout, attempts
            return {
                "header": {
                    "id": "summary-overdue",
                    "status": {"type": {"state": "post", "completed": True, "detail": "Finalizado"}},
                    "competitions": [{
                        "date": (now - timedelta(hours=8)).isoformat(),
                        "status": {"type": {"state": "post", "completed": True, "detail": "Finalizado"}},
                        "type": {"text": "Volta - Flamengo avança no agregado"},
                        "leg": {"value": 2},
                        "venue": {"fullName": "Arena"},
                        "competitors": [
                            {"homeAway": "home", "winner": True, "score": 2, "team": {"id": "1", "displayName": "Flamengo", "abbreviation": "FLA"}},
                            {"homeAway": "away", "winner": False, "score": 1, "team": {"id": "2", "displayName": "Palmeiras", "abbreviation": "PAL"}},
                        ],
                    }],
                }
            }
        globals()["fetch_json"] = fake_summary
        refreshed, diag = refresh_overdue_pending_with_summaries(
            spec, pending_overdue, grace_hours=4
        )
    finally:
        globals()["fetch_json"] = original_fetch
    assert diag["consultados"] == 1 and diag["atualizados"] == 1 and not diag["pendentes"]
    assert refreshed["resumo"]["finalizados"] == 1 and refreshed["resumo"]["pendentes"] == 0
    assert refreshed["eventos"][0]["fase_ordem"] == 600
    assert refreshed["eventos"][0]["fase"] == "Oitavas de final"
    assert_no_overdue_pending(refreshed, spec, grace_hours=4)
    merged_snapshot = build_snapshot_from_normalized(
        spec, [parsed], collection={"modo": "incremental", "ultima_completa_em": now.isoformat()}
    )
    assert merged_snapshot["coleta"]["modo"] == "incremental"
    stable_a = snapshots_state_hash({spec.key: merged_snapshot})
    changed_timestamp = copy.deepcopy(merged_snapshot)
    changed_timestamp["gerado_em"] = (now + timedelta(minutes=1)).isoformat()
    stable_b = snapshots_state_hash({spec.key: changed_timestamp})
    assert stable_a == stable_b

    # Regressão 2026-09-17: a ESPN pode rotular SOMENTE a volta de uma
    # eliminatória como Final/900. A identidade ida+volta do confronto é
    # autoritativa e deve reconciliar a segunda perna para a fase da primeira.
    pair_phase = [
        normalized_test_event(
            "pair-qf-1", "2026-09-10T21:30:00-03:00", "Independiente del Valle", "Flamengo",
            rank=700, label="Quartas de final", completed=True, home_goals=0, away_goals=2,
        ),
        normalized_test_event(
            "pair-qf-2", "2026-09-17T21:30:00-03:00", "Flamengo", "Independiente del Valle",
            rank=900, label="Final", completed=True, home_goals=1, away_goals=0,
        ),
    ]
    pair_phase[0]["perna"] = 1
    pair_phase[1]["perna"] = 2
    assert normalize_two_leg_pair_phase_consistency(pair_phase) == 1
    assert pair_phase[1]["fase_ordem"] == 700 and pair_phase[1]["fase"] == "Quartas de final"
    true_final = [normalized_test_event(
        "true-final", "2026-11-28T17:00:00-03:00", "Finalista A", "Finalista B",
        rank=900, label="Final", completed=True, home_goals=1, away_goals=0,
    )]
    true_final[0]["perna"] = 1
    assert normalize_two_leg_pair_phase_consistency(true_final) == 0
    assert true_final[0]["fase_ordem"] == 900

    placeholder_stage_events = pair_phase + [
        normalized_test_event(
            "semi-tbd", "2026-10-14T19:00:00-03:00", "TBD Home", "TBD Away",
            rank=800, label="Semifinal", completed=False, home_goals=0, away_goals=0,
        )
    ]
    stage = detect_current_stage(placeholder_stage_events)
    assert stage["ordem"] == 700 and stage["status"] == "encerrada"

    # Regressão 2026-09-18: quando ESPN scoreboard/summary estão bloqueados,
    # a API-Football pode confirmar um FINAL sem alterar a identidade/fase.
    api_event = {
        "event_id": "api-final",
        "data_iso": (now_brt() - timedelta(hours=3)).isoformat(),
        "fase_ordem": 700,
        "fase": "Quartas de final",
        "perna": 2,
        "estado": "pre",
        "concluido": False,
        "mandante": {"nome": "Flamengo", "serie_a_2026": True, "placar": 0},
        "visitante": {"nome": "Independiente del Valle", "serie_a_2026": False, "placar": 0},
    }
    api_row = {
        "fixture": {"id": 999, "status": {"short": "FT"}},
        "teams": {
            "home": {"name": "Flamengo", "winner": None},
            "away": {"name": "Independiente del Valle", "winner": None},
        },
        "goals": {"home": 1, "away": 1},
        "score": {"fulltime": {"home": 1, "away": 1}, "penalty": {"home": None, "away": None}},
    }
    assert _api_football_select_fixture([api_row], api_event) is api_row
    api_final = _api_football_apply_final(api_event, api_row)
    assert api_final and api_final["concluido"] is True
    assert api_final["mandante"]["placar"] == 1 and api_final["visitante"]["placar"] == 1
    assert api_final["fase_ordem"] == 700 and api_final["perna"] == 2
    assert _api_football_name_similarity("LDU de Quito", "Liga de Quito") >= 0.9
    assert _api_football_name_similarity("Atlético Mineiro", "Atlético-MG") >= 0.9

    # Regressão 2026-09-18: LDU venceu o jogo por 3x2, mas Palmeiras venceu
    # a disputa por pênaltis por 4x3. Os dois fatos não podem compartilhar
    # o mesmo campo ``vencedor``.
    pen_event = {
        "event_id": "401912525",
        "data_iso": (now_brt() - timedelta(hours=3)).isoformat(),
        "fase_ordem": 700, "fase": "Quartas de final", "perna": 2,
        "estado": "pre", "concluido": False,
        "mandante": {"nome": "Liga de Quito", "serie_a_2026": False, "placar": 0},
        "visitante": {"nome": "Palmeiras", "serie_a_2026": True, "placar": 0},
    }
    pen_row = {
        "fixture": {"id": 1001, "status": {"short": "PEN"}},
        "teams": {
            "home": {"name": "LDU Quito", "winner": False},
            "away": {"name": "Palmeiras", "winner": True},
        },
        "goals": {"home": 3, "away": 2},
        "score": {"fulltime": {"home": 3, "away": 2}, "penalty": {"home": 3, "away": 4}},
    }
    pen_final = _api_football_apply_final(pen_event, pen_row)
    assert pen_final and pen_final["vencedor"] == "Liga de Quito"
    assert pen_final["vencedor_penaltis"] == "Palmeiras"
    assert pen_final["penaltis"] == {"mandante": 3, "visitante": 4}

    # R10R26: a API responde a mês (YYYYMM); fallback diário só após falha.
    fake_spec = COMPETITIONS[1]
    calls: list[str] = []
    def fake_scoreboard(url: str) -> dict[str, Any]:
        calls.append(url)
        if "dates=202610&" in url:
            return {"events": [
                {"id": "20261013", "date": "2026-10-13T22:30:00Z"},
                {"id": "20261014", "date": "2026-10-14T22:30:00Z"},
                {"id": "20261025", "date": "2026-10-25T22:30:00Z"},
            ]}
        raise RuntimeError("não deve pesquisar dia se o mês respondeu")
    rows, used = fetch_events_between(
        fake_spec,
        datetime(2026, 10, 13, tzinfo=BRT),
        datetime(2026, 10, 14, 23, 59, tzinfo=BRT),
        fetcher=fake_scoreboard,
    )
    assert {row["id"] for row in rows} == {"20261013", "20261014"}
    assert used == 1 and len(calls) == 1, (used, calls)
    calls.clear()
    def fake_month_fails(url: str) -> dict[str, Any]:
        calls.append(url)
        if "dates=202610&" in url:
            raise RuntimeError("HTTP 400 mensal simulado")
        m = re.search(r"dates=(\d{8})&", url)
        assert m, url
        return {"events": [{"id": m.group(1), "date": f"{m.group(1)[:4]}-{m.group(1)[4:6]}-{m.group(1)[6:]}T22:30:00Z"}]}
    rows, used = fetch_events_between(
        fake_spec,
        datetime(2026, 10, 13, tzinfo=BRT),
        datetime(2026, 10, 14, 23, 59, tzinfo=BRT),
        fetcher=fake_month_fails,
    )
    assert {row["id"] for row in rows} == {"20261013", "20261014"}
    assert used == 3 and len(calls) == 3, (used, calls)

    # Regressão real de 20/10: ESPN dá rank 100 à ida FINAL e à
    # volta pendente de Boca x Vasco e Atlético-MG x Torque.
    def fixture(event_id, date, home, away, leg, done, rank=100, stage="Ida"):
        return {
            "event_id": event_id, "data_iso": date, "fase_ordem": rank,
            "fase": stage, "perna": leg, "concluido": done,
            "mandante": {"nome": home}, "visitante": {"nome": away},
        }
    semifinal = [
        fixture("qf-anchor", "2026-09-16T21:30:00-03:00", "São Paulo", "Boca Juniors", 2, True, 700, "Quartas de final"),
        fixture("sf-a1", "2026-10-13T21:30:00-03:00", "Boca Juniors", "Vasco da Gama", 1, True),
        fixture("sf-b1", "2026-10-14T19:00:00-03:00", "Atlético-MG", "Montevideo City Torque", 1, True),
        fixture("sf-a2", "2026-10-20T21:30:00-03:00", "Vasco da Gama", "Boca Juniors", 2, False, 100, "Volta"),
        fixture("sf-b2", "2026-10-21T19:00:00-03:00", "Montevideo City Torque", "Atlético-MG", 2, False, 100, "Volta"),
        fixture("final-placeholder", "2026-11-28T17:00:00-03:00", "TBD Home", "TBD Away", 0, False, 900, "Final"),
    ]
    count = normalize_generic_pending_knockout_cohorts(semifinal)
    assert count == 4, (count, semifinal)
    assert all(row["fase_ordem"] == 800 for row in semifinal if row["event_id"].startswith("sf-"))
    assert semifinal[0]["fase_ordem"] == 700
    assert semifinal[-1]["fase_ordem"] == 900

    print("Self-test coleta AF-Previsão Continental incremental: OK")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="ignora cache e consulta a ESPN")
    parser.add_argument("--full", action="store_true", help="força reconstrução completa da temporada após a janela incremental")
    parser.add_argument("--strict", action="store_true", help="falha se qualquer competição não atualizar")
    parser.add_argument("--max-age-minutes", type=int, default=45)
    parser.add_argument("--live-cache-minutes", type=int, default=5)
    parser.add_argument("--live-window-hours", type=int, default=4)
    parser.add_argument("--full-refresh-hours", type=int, default=168)
    parser.add_argument("--past-days", type=int, default=21)
    parser.add_argument("--future-days", type=int, default=120)
    parser.add_argument("--documental-only", action="store_true", help="reconciliar fatos certificados sobre snapshots existentes sem consultar provedores")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    audit = run_update(
        args.force,
        args.strict,
        args.max_age_minutes,
        live_cache_minutes=args.live_cache_minutes,
        live_window_hours=args.live_window_hours,
        full_refresh_hours=args.full_refresh_hours,
        force_full=args.full,
        past_days=args.past_days,
        future_days=args.future_days,
        documental_only=args.documental_only,
    )
    print(
        "Competições AF-Previsão atualizadas: "
        + ", ".join(f"{row['competicao']}={row['status']}" for row in audit["competicoes"])
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
