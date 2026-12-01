#!/usr/bin/env python3
"""Gera as probabilidades do AF-Previsão para o Brasileirão 2026.

Execução 5 do projeto:
  * mantém a arquitetura Poisson log-linear MAP selecionada no backtesting;
  * aplica um ajuste conservador de forma recente por EWMA, sem sazonalidade artificial;
  * prevê placares e resultados das partidas restantes do Brasileirão;
  * simula Copa do Brasil, Libertadores e Sul-Americana;
  * aloca, em cada universo Monte Carlo, vagas e repasses regulamentares;
  * publica chances continentais consolidadas e decompostas por via exclusiva;
  * publica uma classificação projetada única de 1º a 20º e pontos em inteiros,
    preservando as médias brutas e a distribuição marginal para auditoria;
  * registra ocorrências brutas, limites de resolução e histórico encadeado por rodada;
  * preserva a distribuição completa necessária à avaliação científica pós-campeonato.

O modelo publicado usa a arquitetura vencedora da Execução 1. A correção
Dixon–Coles permanece implementada e auditada como análise de sensibilidade;
ela só entra na produção quando melhorar as regras de pontuação fora da amostra.
O AF-Score também é auditado, mas não altera a previsão enquanto não existir
cobertura histórica homogênea para backtesting sem vazamento temporal.

Uso:
    python scripts/gerar_probabilidades_brasileirao.py
    python scripts/gerar_probabilidades_brasileirao.py --simulacoes 2000000
    python scripts/gerar_probabilidades_brasileirao.py --self-test
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import sys
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable, Sequence
from zoneinfo import ZoneInfo

try:
    import numpy as np
except ImportError as exc:  # pragma: no cover
    raise SystemExit(
        "AF-Previsão requer numpy. Instale com: python -m pip install -r requirements-af-previsao.txt"
    ) from exc

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from af_season_freeze import frozen as season_frozen, verify as verify_season_freeze, prohibit_generation

from af_previsao_backtest import (  # noqa: E402
    MapConfig,
    Match,
    fit_poisson_map,
    map_rates,
    modal_score,
    outcome_from_matrix,
    score_matrix,
)
from af_matematica_libertadores import (  # noqa: E402
    certify_top_k, apply_g6_continental_certainty, apply_g7_continental_certainty, certify_cup_finalist_exclusion,
)
from af_previsao_continental import (  # noqa: E402
    ContinentalDataNotReady,
    display_probability,
    integrate_continental_probabilities,
    load_snapshots as load_continental_snapshots,
)

CONFIG_PATH = ROOT / "dados-br" / "config-af-previsao.json"
AUDIT_MODELS_PATH = ROOT / "dados-br" / "auditoria-modelos-af-previsao.json"
HIST_DIR = ROOT / "dados-br" / "historico-af-previsao"
TABLE_PATH = ROOT / "tabela.json"
EVENTS_PATH = ROOT / "espn_eventos.json"
RESULTS_PATH = ROOT / "resultados.json"
CALENDAR_PATH = ROOT / "dados-br" / "calendario-completo.json"
AF_SCORE_PATH = ROOT / "dados-br" / "ranking-desempenho.json"
OUTPUT_PATH = ROOT / "dados-br" / "probabilidades-brasileirao.json"
AUDIT_PATH = ROOT / "dados-br" / "auditoria-probabilidades.json"
HISTORY_PATH = ROOT / "dados-br" / "historico-probabilidades.json"
BOLAO_PARTICIPANTS_PATH = ROOT / "dados-br" / "participantes-bolao-classificacao.json"
BOLAO_OUTPUT_PATH = ROOT / "dados-br" / "probabilidades-bolao.json"
POINT_THRESHOLDS_OUTPUT_PATH = ROOT / "dados-br" / "probabilidades-por-pontuacao.json"
CONTINENTAL_AUDIT_PATH = ROOT / "dados-br" / "auditoria-competicoes-af-previsao.json"
BRT = ZoneInfo("America/Sao_Paulo")
EPS = 1e-12
MAX_GOALS_OUTPUT = 7


@dataclass(frozen=True)
class Fixture:
    event_id: str
    round_no: int
    home: str
    away: str
    kickoff: str | None
    stadium: str


@dataclass(frozen=True)
class CurrentState:
    teams: tuple[str, ...]
    points: np.ndarray
    wins: np.ndarray
    draws: np.ndarray
    losses: np.ndarray
    goals_for: np.ndarray
    goals_against: np.ndarray
    played: np.ndarray


class CurrentDataNotSynchronized(ValueError):
    """Tabela e feeds de partidas ainda não foram atualizados pela ESPN no mesmo instante."""


@dataclass(frozen=True)
class MatchForecast:
    fixture: Fixture
    home_rate: float
    away_rate: float
    probabilities: tuple[float, float, float]
    modal: tuple[int, int]
    score_probabilities: tuple[tuple[int, int, float], ...]
    base_home_rate: float | None = None
    base_away_rate: float | None = None
    trend_home_pct: float = 0.0
    trend_away_pct: float = 0.0


@dataclass(frozen=True)
class RecentTrend:
    team: str
    matches_used: int
    attack_log_adjustment: float
    defence_log_adjustment: float
    attack_adjustment_pct: float
    defence_adjustment_pct: float
    strength_adjustment_pct: float
    label: str


def load_json(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: a raiz JSON precisa ser um objeto")
    return data


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")
    os.replace(temporary, path)


def canonical_hash_payload(payload: dict[str, Any]) -> str:
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parse_date(value: str | None) -> date | None:
    if not value:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        try:
            return datetime.strptime(text[:10], "%Y-%m-%d").date()
        except ValueError:
            return None


def sporting_fixture_key(round_no: int, home: str, away: str) -> tuple[str, str]:
    """Identidade esportiva estável de uma partida do Brasileirão.

    O Brasileirão tem exatamente um confronto por mando para cada par de
    clubes. A rodada é metadado editorial e pode ser alterada pela ESPN em
    adiamentos/reagendamentos; por isso ela não participa da identidade.
    ``round_no`` é mantido no contrato da função para não duplicar chamadas.
    """
    del round_no
    return (str(home).strip(), str(away).strip())


def canonical_fixture_event_id(
    round_no: int,
    home: str,
    away: str,
    raw_event_id: Any = None,
) -> str:
    """ID persistido no calendário ou fallback sintético determinístico."""
    event_id = str(raw_event_id or "").strip()
    if event_id:
        return event_id
    return f"AF-{int(round_no):02d}-{str(home).strip()}-{str(away).strip()}"


def parse_reference_datetime(table: dict[str, Any], events: dict[str, Any]) -> datetime:
    candidates = [table.get("atualizado_em"), table.get("atualizado_em_br"), events.get("atualizado_em")]
    for value in candidates:
        if not value:
            continue
        text = str(value).strip().replace("Z", "+00:00")
        try:
            parsed = datetime.fromisoformat(text)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=BRT)
            return parsed.astimezone(BRT)
        except ValueError:
            continue
    return datetime.now(BRT).replace(microsecond=0)


def latest_concluded_datetime(events: dict[str, Any], current: Sequence[Match]) -> datetime:
    instants: list[datetime] = []
    for item in events.get("eventos") or []:
        if item.get("concluido") is not True:
            continue
        value = str(item.get("finalizado_em") or "").strip()
        if not value:
            continue
        try:
            parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=BRT)
            instants.append(parsed.astimezone(BRT))
        except ValueError:
            continue
    if instants:
        return max(instants).replace(microsecond=0)
    if current:
        return datetime.combine(max(match.played_on for match in current), datetime.max.time(), tzinfo=BRT).replace(microsecond=0)
    return datetime(2026, 1, 1, tzinfo=BRT)


def build_model_state_hash(
    config: dict[str, Any],
    audit_models: dict[str, Any],
    state: CurrentState,
    current: Sequence[Match],
    fixtures: Sequence[Fixture],
) -> str:
    historical_hashes = {
        path.name: file_sha256(path) for path in sorted(HIST_DIR.glob("brasileirao-*.json"))
    }
    table_rows = []
    for index, team in enumerate(state.teams):
        table_rows.append({
            "clube": team,
            "pontos": int(state.points[index]),
            "jogos": int(state.played[index]),
            "vitorias": int(state.wins[index]),
            "empates": int(state.draws[index]),
            "derrotas": int(state.losses[index]),
            "gp": int(state.goals_for[index]),
            "gc": int(state.goals_against[index]),
        })
    current_rows = [
        {
            "chave_esportiva": sporting_fixture_key(
                match.round_no, match.home, match.away
            ),
            "rodada": match.round_no,
            "data": match.played_on.isoformat(),
            "mandante": match.home,
            "visitante": match.away,
            "gm": match.home_goals,
            "gv": match.away_goals,
        }
        for match in current
    ]
    fixture_structure = [
        {
            "event_id": fixture.event_id,
            "rodada": fixture.round_no,
            "data_iso": fixture.kickoff,
            "mandante": fixture.home,
            "visitante": fixture.away,
            "estadio": fixture.stadium,
        }
        for fixture in sorted(
            fixtures,
            key=lambda item: (item.round_no, item.home, item.away, item.event_id),
        )
    ]
    winner = (audit_models.get("selecao_modelo") or {}).get("vencedor") or {}
    payload = {
        "schema": 3,
        "certificacao_continental": "r37-finalistas-copa-v1",
        "versao_modelo": config.get("versao_modelo"),
        "execucao_2": config.get("execucao_2"),
        "execucao_2_5": config.get("execucao_2_5"),
        "execucao_4": config.get("execucao_4"),
        "historico": historical_hashes,
        "modelo_vencedor": winner,
        "participantes_bolao_sha256": (
            file_sha256(BOLAO_PARTICIPANTS_PATH)
            if BOLAO_PARTICIPANTS_PATH.exists()
            else None
        ),
        "tabela": table_rows,
        "resultados_2026": current_rows,
        "estrutura_restante": fixture_structure,
    }
    return canonical_hash_payload(payload)


def load_historical_matches() -> list[Match]:
    matches: list[Match] = []
    for path in sorted(HIST_DIR.glob("brasileirao-*.json")):
        data = load_json(path)
        season = int(data["temporada"])
        for item in data.get("partidas") or []:
            matches.append(
                Match(
                    season=season,
                    source_id=int(item["id_fonte"]),
                    round_no=int(item["rodada"]),
                    played_on=datetime.strptime(item["data"], "%Y-%m-%d").date(),
                    home=str(item["mandante"]),
                    away=str(item["visitante"]),
                    home_goals=int(item["gols_mandante"]),
                    away_goals=int(item["gols_visitante"]),
                )
            )
    matches.sort(key=lambda match: (match.played_on, match.source_id))
    if len(matches) != 1140:
        raise ValueError(f"base histórica incompleta: esperadas 1.140 partidas, encontradas {len(matches)}")
    return matches


def load_current_matches(
    events: dict[str, Any],
    allowed_teams: set[str],
    results: dict[str, Any] | None = None,
) -> list[Match]:
    """Une os concluídos de espn_eventos.json e resultados.json.

    Os endpoints da ESPN podem ficar alguns minutos fora de sincronia. O merge
    evita perder uma partida que já apareceu em um dos dois feeds, sem aceitar
    placares conflitantes silenciosamente.
    """
    merged: dict[str, Match] = {}

    def add_match(match: Match, origin: str) -> None:
        key = str(match.source_id)
        previous = merged.get(key)
        if previous is None:
            merged[key] = match
            return
        comparable_previous = (
            previous.round_no, previous.played_on, previous.home, previous.away,
            previous.home_goals, previous.away_goals,
        )
        comparable_new = (
            match.round_no, match.played_on, match.home, match.away,
            match.home_goals, match.away_goals,
        )
        if comparable_previous != comparable_new:
            raise ValueError(
                f"evento {key}: dados conflitantes entre feeds ao incorporar {origin}: "
                f"{previous.home} {previous.home_goals}x{previous.away_goals} {previous.away} / "
                f"{match.home} {match.home_goals}x{match.away_goals} {match.away}"
            )

    for item in events.get("eventos") or []:
        if item.get("concluido") is not True:
            continue
        event_id = str(item.get("event_id") or "").strip()
        if not event_id:
            raise ValueError("evento concluído sem event_id em espn_eventos.json")
        home = str(item.get("mandante") or "").strip()
        away = str(item.get("visitante") or "").strip()
        if home not in allowed_teams or away not in allowed_teams:
            raise ValueError(f"evento {event_id}: clube fora da tabela atual ({home} x {away})")
        played_on = parse_date(item.get("data_iso"))
        if played_on is None:
            raise ValueError(f"evento {event_id}: data inválida")
        add_match(
            Match(
                season=2026, source_id=int(event_id), round_no=int(item.get("rodada") or 0),
                played_on=played_on, home=home, away=away,
                home_goals=int(item.get("placar_mandante") or 0),
                away_goals=int(item.get("placar_visitante") or 0),
            ),
            "espn_eventos.json",
        )

    for item in (results or {}).get("resultados") or []:
        if str(item.get("estado") or "").lower() != "post":
            continue
        event_id = str(item.get("event_id") or "").strip()
        if not event_id:
            raise ValueError("resultado concluído sem event_id em resultados.json")
        raw_home = item.get("mandante")
        raw_away = item.get("visitante")
        home = str(raw_home.get("nome") if isinstance(raw_home, dict) else raw_home or "").strip()
        away = str(raw_away.get("nome") if isinstance(raw_away, dict) else raw_away or "").strip()
        if home not in allowed_teams or away not in allowed_teams:
            raise ValueError(f"resultado {event_id}: clube fora da tabela atual ({home} x {away})")
        played_on = parse_date(item.get("data_iso"))
        if played_on is None:
            raise ValueError(f"resultado {event_id}: data inválida")
        add_match(
            Match(
                season=2026, source_id=int(event_id), round_no=int(item.get("rodada") or 0),
                played_on=played_on, home=home, away=away,
                home_goals=int(item.get("placar_mandante") or 0),
                away_goals=int(item.get("placar_visitante") or 0),
            ),
            "resultados.json",
        )

    # A ESPN pode manter o evento original e o reagendado com IDs distintos.
    # A identidade da partida no campeonato é mandante + visitante; a rodada é metadado mutável.
    by_sporting_key: dict[tuple[str, str], Match] = {}
    for match in sorted(merged.values(), key=lambda item: (item.played_on, item.source_id)):
        key = sporting_fixture_key(match.round_no, match.home, match.away)
        previous = by_sporting_key.get(key)
        if previous is None:
            by_sporting_key[key] = match
            continue
        if (previous.home_goals, previous.away_goals) != (
            match.home_goals, match.away_goals
        ):
            raise ValueError(
                "partida duplicada com placares conflitantes: "
                f"R{match.round_no} {match.home} x {match.away}; "
                f"IDs {previous.source_id}/{match.source_id}"
            )
        # Para duplicatas equivalentes, mantém o evento efetivamente disputado.
        if (match.played_on, match.source_id) > (previous.played_on, previous.source_id):
            by_sporting_key[key] = match

    return sorted(
        by_sporting_key.values(), key=lambda match: (match.played_on, match.source_id)
    )


def load_current_state(table: dict[str, Any]) -> CurrentState:
    rows = table.get("tabela") or []
    if len(rows) != 20:
        raise ValueError(f"tabela atual precisa ter 20 clubes; encontrados {len(rows)}")
    teams = tuple(str(row["time"]) for row in rows)
    if len(set(teams)) != 20:
        raise ValueError("tabela atual contém clubes duplicados")

    def column(name: str) -> np.ndarray:
        return np.asarray([int(row.get(name) or 0) for row in rows], dtype=np.int16)

    state = CurrentState(
        teams=teams,
        points=column("pontos"),
        wins=column("vitorias"),
        draws=column("empates"),
        losses=column("derrotas"),
        goals_for=column("gp"),
        goals_against=column("gc"),
        played=column("jogos"),
    )
    if int(state.played.sum()) % 2 != 0:
        raise ValueError("soma de jogos da tabela não é par")
    if int(state.points.sum()) <= 0:
        raise ValueError("tabela atual sem pontuação válida")
    return state


def validate_current_results_against_table(matches: Sequence[Match], state: CurrentState) -> dict[str, Any]:
    index = {team: position for position, team in enumerate(state.teams)}
    played = np.zeros(20, dtype=np.int16)
    points = np.zeros(20, dtype=np.int16)
    wins = np.zeros(20, dtype=np.int16)
    draws = np.zeros(20, dtype=np.int16)
    losses = np.zeros(20, dtype=np.int16)
    goals_for = np.zeros(20, dtype=np.int16)
    goals_against = np.zeros(20, dtype=np.int16)
    for match in matches:
        home = index[match.home]
        away = index[match.away]
        played[[home, away]] += 1
        goals_for[home] += match.home_goals
        goals_against[home] += match.away_goals
        goals_for[away] += match.away_goals
        goals_against[away] += match.home_goals
        if match.home_goals > match.away_goals:
            points[home] += 3
            wins[home] += 1
            losses[away] += 1
        elif match.home_goals < match.away_goals:
            points[away] += 3
            wins[away] += 1
            losses[home] += 1
        else:
            points[[home, away]] += 1
            draws[[home, away]] += 1

    fields = {
        "jogos": (played, state.played),
        "pontos": (points, state.points),
        "vitorias": (wins, state.wins),
        "empates": (draws, state.draws),
        "derrotas": (losses, state.losses),
        "gols_pro": (goals_for, state.goals_for),
        "gols_contra": (goals_against, state.goals_against),
    }
    discrepancies: list[dict[str, Any]] = []
    for field, (calculated, official) in fields.items():
        for team_index, team in enumerate(state.teams):
            if int(calculated[team_index]) != int(official[team_index]):
                discrepancies.append(
                    {
                        "clube": team,
                        "campo": field,
                        "reconstruido": int(calculated[team_index]),
                        "oficial": int(official[team_index]),
                    }
                )
    if discrepancies:
        sample = "; ".join(
            f"{item['clube']} {item['campo']}={item['reconstruido']}/{item['oficial']}"
            for item in discrepancies[:5]
        )
        raise CurrentDataNotSynchronized(
            "feeds da ESPN temporariamente fora de sincronia; "
            f"resultados concluídos divergem da tabela oficial: {sample}"
        )
    return {
        "partidas_concluidas": len(matches),
        "soma_jogos_tabela": int(state.played.sum()),
        "resultado": "íntegro",
    }


def load_fixtures(
    calendar: dict[str, Any],
    concluded_ids: set[str],
    allowed_teams: set[str],
    concluded_keys: set[tuple[str, str]] | None = None,
) -> tuple[list[Fixture], int]:
    items = calendar.get("jogos") or []
    if int(calendar.get("total_partidas") or len(items)) != 380 or len(items) != 380:
        raise ValueError("calendário completo precisa conter exatamente 380 partidas")
    seen_ids: set[str] = set()
    fixtures: list[Fixture] = []
    concluded_in_calendar = 0
    recognized_concluded_keys: set[tuple[str, str]] = set()
    sporting_keys: set[tuple[str, str]] = set()
    for item in items:
        home = str(item.get("mandante") or "").strip()
        away = str(item.get("visitante") or "").strip()
        round_no = int(item.get("rodada") or 0)
        event_id = canonical_fixture_event_id(
            round_no, home, away, item.get("event_id")
        )
        if event_id in seen_ids:
            raise ValueError(f"calendário com event_id duplicado: {event_id!r}")
        seen_ids.add(event_id)
        if home not in allowed_teams or away not in allowed_teams or home == away:
            raise ValueError(f"calendário inválido no evento {event_id}: {home} x {away}")
        key = sporting_fixture_key(round_no, home, away)
        if key in sporting_keys:
            raise ValueError(f"calendário contém mais de uma partida com o mesmo mando: {home} x {away}")
        sporting_keys.add(key)
        if event_id in concluded_ids or (concluded_keys is not None and key in concluded_keys):
            concluded_in_calendar += 1
            recognized_concluded_keys.add(key)
            continue
        fixtures.append(
            Fixture(
                event_id=event_id,
                round_no=round_no,
                home=home,
                away=away,
                kickoff=str(item.get("data_iso") or "").strip() or None,
                stadium=str(item.get("estadio") or "").strip(),
            )
        )
    expected_concluded = len(concluded_keys) if concluded_keys is not None else len(concluded_ids)
    if concluded_in_calendar != expected_concluded:
        missing = []
        if concluded_keys is not None:
            missing = sorted(concluded_keys - recognized_concluded_keys)[:6]
        raise ValueError(
            "calendário não reconheceu todos os concluídos: "
            f"{concluded_in_calendar}/{expected_concluded}; faltam={missing}"
        )
    if len(fixtures) + concluded_in_calendar != 380:
        raise ValueError("partição entre jogos concluídos e restantes não totaliza 380")
    fixtures.sort(key=lambda item: (item.kickoff or "9999-12-31", item.round_no, item.event_id))
    return fixtures, concluded_in_calendar


def extract_map_config(audit: dict[str, Any]) -> MapConfig:
    winner = ((audit.get("selecao_modelo") or {}).get("vencedor") or {}).get("id")
    if winner != "poisson_map_bayesiano":
        raise ValueError(f"arquitetura vencedora inesperada na Execução 1: {winner!r}")
    candidates: list[tuple[int, dict[str, Any]]] = []
    for fold in audit.get("folds") or []:
        item = (((fold.get("hiperparametros") or {}).get("poisson_map_bayesiano") or {}).get("selecionado"))
        if isinstance(item, dict):
            candidates.append((int(fold.get("temporada_teste") or 0), item))
    if not candidates:
        raise ValueError("auditoria da Execução 1 não contém hiperparâmetros MAP")
    # Para produção, usa-se a calibração temporal mais recente disponível.
    # Isso evita criar por média um conjunto de hiperparâmetros que nunca foi
    # efetivamente testado em nenhum fold.
    _, selected = max(candidates, key=lambda pair: pair[0])
    half_life_value = selected.get("meia_vida_dias")
    return MapConfig(
        prior_sd=float(selected["desvio_prior"]),
        half_life_days=None if half_life_value is None else float(half_life_value),
        refit_days=int(selected["reajuste_a_cada_dias"]),
    )


def top_scores(matrix: Sequence[Sequence[float]], limit: int = 5) -> tuple[tuple[int, int, float], ...]:
    values: list[tuple[float, int, int]] = []
    for home_goals, row in enumerate(matrix):
        for away_goals, probability in enumerate(row):
            if home_goals <= MAX_GOALS_OUTPUT and away_goals <= MAX_GOALS_OUTPUT:
                values.append((float(probability), home_goals, away_goals))
    values.sort(reverse=True)
    return tuple((home, away, probability) for probability, home, away in values[:limit])


def _bounded_log_multiplier(value: float, limit_pct: float) -> float:
    limit = max(0.0, min(95.0, float(limit_pct))) / 100.0
    return min(math.log1p(limit), max(math.log1p(-limit), float(value)))


def _ewma_recent(values: Sequence[float], alpha: float) -> float:
    if not values:
        return 0.0
    alpha = min(1.0, max(0.01, float(alpha)))
    weights = np.asarray([(1.0 - alpha) ** lag for lag in range(len(values) - 1, -1, -1)], dtype=np.float64)
    observations = np.asarray(values, dtype=np.float64)
    return float(np.dot(weights, observations) / max(EPS, float(weights.sum())))


def _round_half_up(value: float) -> int:
    return int(math.floor(float(value) + 0.5))


def calculate_recent_trends(
    current_matches: Sequence[Match],
    model: dict[str, Any],
    teams: Sequence[str],
    settings: dict[str, Any],
) -> dict[str, RecentTrend]:
    """Calcula um ajuste leve de forma recente, sem componente sazonal.

    Cada observação mede o resíduo do placar em relação à taxa esperada pelo
    modelo MAP. Ataque e defesa são suavizados separadamente por EWMA. A
    contribuição final é reduzida por confiabilidade, multiplicada por um peso
    pequeno e limitada para impedir que uma sequência curta domine a projeção.
    """
    window = max(1, int(settings.get("janela_jogos") or 12))
    alpha = float(settings.get("alpha") or 0.18)
    model_weight = max(0.0, min(1.0, float(settings.get("peso_no_modelo") or 0.08)))
    minimum_matches = max(1, int(settings.get("minimo_jogos_ativacao") or 6))
    full_confidence_matches = max(minimum_matches, int(settings.get("jogos_para_confianca_total") or window))
    pseudo = max(0.05, float(settings.get("pseudo_contagem_gols") or 0.75))
    residual_limit = max(0.05, float(settings.get("limite_residuo_log") or 0.8))
    component_limit_pct = max(0.0, float(settings.get("limite_ajuste_componente_pct") or 6.0))
    observations: dict[str, dict[str, list[float]]] = {team: {"attack": [], "defence": []} for team in teams}

    for match in sorted(current_matches, key=lambda item: (item.played_on, item.source_id)):
        home_rate, away_rate = map_rates(model, match.home, match.away)
        home_attack = math.log((match.home_goals + pseudo) / (home_rate + pseudo))
        away_attack = math.log((match.away_goals + pseudo) / (away_rate + pseudo))
        home_defence = math.log((away_rate + pseudo) / (match.away_goals + pseudo))
        away_defence = math.log((home_rate + pseudo) / (match.home_goals + pseudo))
        observations[match.home]["attack"].append(max(-residual_limit, min(residual_limit, home_attack)))
        observations[match.home]["defence"].append(max(-residual_limit, min(residual_limit, home_defence)))
        observations[match.away]["attack"].append(max(-residual_limit, min(residual_limit, away_attack)))
        observations[match.away]["defence"].append(max(-residual_limit, min(residual_limit, away_defence)))

    output: dict[str, RecentTrend] = {}
    for team in teams:
        attack_values = observations[team]["attack"][-window:]
        defence_values = observations[team]["defence"][-window:]
        used = min(len(attack_values), len(defence_values))
        if used < minimum_matches:
            attack_adjustment = defence_adjustment = 0.0
        else:
            reliability = min(1.0, used / float(full_confidence_matches))
            attack_adjustment = _ewma_recent(attack_values, alpha) * model_weight * reliability
            defence_adjustment = _ewma_recent(defence_values, alpha) * model_weight * reliability
            attack_adjustment = _bounded_log_multiplier(attack_adjustment, component_limit_pct)
            defence_adjustment = _bounded_log_multiplier(defence_adjustment, component_limit_pct)
        attack_pct = 100.0 * math.expm1(attack_adjustment)
        defence_pct = 100.0 * math.expm1(defence_adjustment)
        strength_pct = 100.0 * math.expm1((attack_adjustment + defence_adjustment) / 2.0)
        if strength_pct >= 1.5:
            label = "leve melhora"
        elif strength_pct <= -1.5:
            label = "leve queda"
        else:
            label = "estável"
        output[team] = RecentTrend(
            team=team,
            matches_used=used,
            attack_log_adjustment=attack_adjustment,
            defence_log_adjustment=defence_adjustment,
            attack_adjustment_pct=round(attack_pct, 4),
            defence_adjustment_pct=round(defence_pct, 4),
            strength_adjustment_pct=round(strength_pct, 4),
            label=label,
        )
    return output


def build_forecasts(
    fixtures: Sequence[Fixture],
    model: dict[str, Any],
    rho_production: float,
    recent_trends: dict[str, RecentTrend] | None = None,
    max_fixture_adjustment_pct: float = 10.0,
) -> list[MatchForecast]:
    forecasts: list[MatchForecast] = []
    trends = recent_trends or {}
    for fixture in fixtures:
        base_home_rate, base_away_rate = map_rates(model, fixture.home, fixture.away)
        home_trend = trends.get(fixture.home)
        away_trend = trends.get(fixture.away)
        home_log_adjustment = (home_trend.attack_log_adjustment if home_trend else 0.0) - (away_trend.defence_log_adjustment if away_trend else 0.0)
        away_log_adjustment = (away_trend.attack_log_adjustment if away_trend else 0.0) - (home_trend.defence_log_adjustment if home_trend else 0.0)
        home_log_adjustment = _bounded_log_multiplier(home_log_adjustment, max_fixture_adjustment_pct)
        away_log_adjustment = _bounded_log_multiplier(away_log_adjustment, max_fixture_adjustment_pct)
        home_rate = min(5.5, max(0.08, base_home_rate * math.exp(home_log_adjustment)))
        away_rate = min(5.0, max(0.06, base_away_rate * math.exp(away_log_adjustment)))
        matrix = score_matrix(home_rate, away_rate, rho_production)
        probabilities = outcome_from_matrix(matrix)
        if abs(sum(probabilities) - 1.0) > 1e-9:
            raise ValueError(f"probabilidades não somam 1 em {fixture.event_id}")
        forecasts.append(
            MatchForecast(
                fixture=fixture,
                home_rate=home_rate,
                away_rate=away_rate,
                probabilities=probabilities,
                modal=modal_score(matrix),
                score_probabilities=top_scores(matrix),
                base_home_rate=base_home_rate,
                base_away_rate=base_away_rate,
                trend_home_pct=round(100.0 * math.expm1(home_log_adjustment), 4),
                trend_away_pct=round(100.0 * math.expm1(away_log_adjustment), 4),
            )
        )
    return forecasts


def sample_scores(
    rng: np.random.Generator,
    forecast: MatchForecast,
    simulations: int,
    rho: float,
) -> tuple[np.ndarray, np.ndarray]:
    if abs(rho) < 1e-15:
        home = rng.poisson(forecast.home_rate, simulations).astype(np.int16, copy=False)
        away = rng.poisson(forecast.away_rate, simulations).astype(np.int16, copy=False)
        return home, away
    matrix = np.asarray(score_matrix(forecast.home_rate, forecast.away_rate, rho), dtype=np.float64)
    flat = matrix.ravel()
    samples = rng.choice(flat.size, size=simulations, p=flat)
    width = matrix.shape[1]
    return (samples // width).astype(np.int16), (samples % width).astype(np.int16)



def load_bolao_participants(allowed_teams: set[str]) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    data = load_json(BOLAO_PARTICIPANTS_PATH)
    participants = data.get("participantes") or []
    if not isinstance(participants, list) or not participants:
        raise ValueError("participantes do bolão ausentes")
    names: set[str] = set()
    normalized: list[dict[str, Any]] = []
    for row in participants:
        name = str(row.get("nome") or "").strip()
        heart = row.get("coracao") or {}
        others = row.get("times") or []
        relegated = str(row.get("cai") or "").strip()
        if not name or name in names:
            raise ValueError(f"participante inválido ou duplicado: {name!r}")
        names.add(name)
        if len(others) != 5:
            raise ValueError(f"{name}: precisa ter exatamente cinco clubes adicionais")
        choices = [str(heart.get("time") or "").strip(), *(str(item.get("time") or "").strip() for item in others), relegated]
        missing = [team for team in choices if team not in allowed_teams]
        if missing:
            raise ValueError(f"{name}: clubes não reconhecidos: {missing}")
        normalized.append({
            "nome": name,
            "coracao": {"time": choices[0], "palpite": int(heart.get("palpite"))},
            "times": [{"time": str(item.get("time")), "palpite": int(item.get("palpite"))} for item in others],
            "cai": relegated,
        })
    return normalized, data.get("regra") or {}


def calculate_bolao_probabilities(
    participants: Sequence[dict[str, Any]],
    rules: dict[str, Any],
    state: CurrentState,
    points: np.ndarray,
    positions: np.ndarray,
    simulations: int,
    generated_at: str | None = None,
    model_version: str | None = None,
    input_hash: str | None = None,
    display_threshold_pct: float = 0.001,
) -> dict[str, Any]:
    team_index = {team: index for index, team in enumerate(state.teams)}
    participant_count = len(participants)
    scores = np.zeros((simulations, participant_count), dtype=np.int16)
    current_scores = np.zeros(participant_count, dtype=np.int16)
    bonus_heart = int(rules.get("bonus_posicao_coracao") or 12)
    bonus_other = int(rules.get("bonus_posicao_outros") or 9)
    bonus_relegated = int(rules.get("bonus_rebaixado") or 6)
    relegation_range = rules.get("zona_rebaixamento") or [17, 20]
    relegation_start, relegation_end = int(relegation_range[0]), int(relegation_range[1])

    for participant_index, participant in enumerate(participants):
        heart = participant["coracao"]
        heart_index = team_index[heart["time"]]
        scores[:, participant_index] += points[:, heart_index]
        scores[:, participant_index] += (positions[:, heart_index] == int(heart["palpite"])).astype(np.int16) * bonus_heart
        current_scores[participant_index] += int(state.points[heart_index])
        current_scores[participant_index] += bonus_heart if int(heart["palpite"]) == heart_index + 1 else 0
        for choice in participant["times"]:
            choice_index = team_index[choice["time"]]
            scores[:, participant_index] += points[:, choice_index]
            scores[:, participant_index] += (positions[:, choice_index] == int(choice["palpite"])).astype(np.int16) * bonus_other
            current_scores[participant_index] += int(state.points[choice_index])
            current_scores[participant_index] += bonus_other if int(choice["palpite"]) == choice_index + 1 else 0
        relegated_index = team_index[participant["cai"]]
        relegated_mask = (positions[:, relegated_index] >= relegation_start) & (positions[:, relegated_index] <= relegation_end)
        scores[:, participant_index] += relegated_mask.astype(np.int16) * bonus_relegated
        if relegation_start <= relegated_index + 1 <= relegation_end:
            current_scores[participant_index] += bonus_relegated

    maximum = np.max(scores, axis=1)
    title_divisor = np.sum(scores == maximum[:, None], axis=1, dtype=np.int16)
    cutoff_non_payers = participant_count // 2

    rows: list[dict[str, Any]] = []
    for index, participant in enumerate(participants):
        score_values = scores[:, index]
        title_share_values = (score_values == maximum) / title_divisor
        title_probability = float(np.mean(title_share_values))
        rank_values = 1 + np.sum(scores > score_values[:, None], axis=1, dtype=np.int16)
        title_pct = float(title_probability * 100.0)
        top3_pct = float(np.mean(rank_values <= 3) * 100.0)
        non_payer_pct = float(np.mean(rank_values <= cutoff_non_payers) * 100.0)
        top3_count = int(np.sum(rank_values <= 3))
        non_payer_count = int(np.sum(rank_values <= cutoff_non_payers))
        projected_rank_mean = float(np.mean(rank_values))
        rows.append({
            "nome": participant["nome"],
            "pontos_atuais": int(current_scores[index]),
            "chance_titulo_pct": round(title_pct, 6),
            "chance_titulo_exibicao": display_probability(int(round(title_probability * simulations)), simulations, display_threshold_pct)["exibicao"],
            "chance_top3_pct": round(top3_pct, 6),
            "chance_top3_exibicao": display_probability(top3_count, simulations, display_threshold_pct)["exibicao"],
            "chance_nao_pagar_pct": round(non_payer_pct, 6),
            "chance_nao_pagar_exibicao": display_probability(non_payer_count, simulations, display_threshold_pct)["exibicao"],
            "pontuacao_projetada": _round_half_up(float(np.mean(score_values))),
            "pontuacao_projetada_media": round(float(np.mean(score_values)), 4),
            "pontuacao_mediana": int(np.median(score_values)),
            "faixa_pontuacao_80": {
                "minimo": int(np.percentile(score_values, 10, method="nearest")),
                "maximo": int(np.percentile(score_values, 90, method="nearest")),
            },
            "posicao_projetada": _round_half_up(projected_rank_mean),
            "posicao_projetada_media": round(projected_rank_mean, 4),
            "ocorrencias_titulo_equivalentes": round(float(np.sum(title_share_values)), 6),
        })
    rows.sort(key=lambda item: (-float(item["chance_titulo_pct"]), -int(item["pontuacao_projetada"]), item["nome"]))
    title_total = sum(float(item["chance_titulo_pct"]) for item in rows)
    if abs(title_total - 100.0) > 0.02:
        raise ValueError(f"chances do título do bolão não fecham em 100%: {title_total:.6f}")
    return {
        "schema_version": 1,
        "projeto": "AF-Previsão — Bolão dos Clubes",
        "temporada": 2026,
        "status": "ok",
        "gerado_em": generated_at,
        "versao_modelo": model_version,
        "hash_entrada": input_hash,
        "simulacoes": simulations,
        "participantes": rows,
        "regra": {
            **rules,
            "corte_nao_pagantes": cutoff_non_payers,
            "titulo": "em empate na maior pontuação, o universo é dividido igualmente entre os líderes",
            "top3_e_nao_pagar": "posição compartilhada: 1 + quantidade de participantes com pontuação superior",
        },
        "auditoria": {
            "participantes": participant_count,
            "soma_chances_titulo_pct": round(title_total, 6),
            "pontuacao_minima_simulada": int(np.min(scores)),
            "pontuacao_maxima_simulada": int(np.max(scores)),
        },
    }

def champion_certified_by_points_wins(
    standings: Mapping[str, Mapping[str, int]],
    fixtures: Sequence[tuple[str, str]],
) -> str | None:
    """Proof of an unassailable champion by points and then wins.

    Assume each contender loses every remaining fixture and each opponent
    wins every remaining fixture. No simulated scores or residual tiebreakers
    are used. Caller must verify the complete 38-match-per-club schedule.
    """
    remaining = {name: 0 for name in standings}
    for home, away in fixtures:
        if home not in remaining or away not in remaining or home == away:
            return None
        remaining[home] += 1
        remaining[away] += 1
    certain = []
    for name, team in standings.items():
        points = int(team["pontos"])
        wins = int(team["vitorias"])
        if all(
            rival == name
            or int(other["pontos"]) + 3 * remaining[rival] < points
            or (
                int(other["pontos"]) + 3 * remaining[rival] == points
                and int(other["vitorias"]) + remaining[rival] < wins
            )
            for rival, other in standings.items()
        ):
            certain.append(name)
    return certain[0] if len(certain) == 1 else None


def structural_status(
    state: "CurrentState",
    forecasts: Sequence["MatchForecast"],
) -> dict[str, dict[str, dict[str, Any]]]:
    """Decide, por clube e critério, o que já está PROVADO pela aritmética.

    Só declara "impossível" ou "garantido" quando a conclusão vale para qualquer
    combinação de resultados restantes. O teste é conservador de propósito: pode
    deixar de detectar uma eliminação que exigiria raciocínio combinatório mais
    profundo, e nesse caso o rótulo continua sendo o empírico (~0%). O que ele
    nunca faz é o contrário — afirmar impossibilidade que não existe.

    Limites usados, com 3 pontos por vitória:
        mínimo final do clube i = pontos atuais (perde tudo)
        máximo final do clube i = pontos atuais + 3 x jogos restantes
    O clube j pode terminar acima de i se max_j >= min_i, porque empate em
    pontos ainda pode ser desempatado a favor de j. E j termina acima de i em
    qualquer cenário se min_j > max_i.
    """
    teams = list(state.teams)
    position_of = {team: position for position, team in enumerate(teams)}
    remaining = [0] * len(teams)
    for forecast in forecasts:
        remaining[position_of[forecast.fixture.home]] += 1
        remaining[position_of[forecast.fixture.away]] += 1

    minimo = [int(state.points[i]) for i in range(len(teams))]
    maximo = [int(state.points[i]) + 3 * remaining[i] for i in range(len(teams))]

    top_k = {"campeao": 1, "g4": 4, "libertadores_base": 5, "g6": 6}
    ACIMA_PARA_CAIR = 16  # posição >= 17 exige 16 clubes acima

    resultado: dict[str, dict[str, dict[str, Any]]] = {}
    for i, team in enumerate(teams):
        certos_acima = sum(1 for j in range(len(teams)) if j != i and minimo[j] > maximo[i])
        podem_acima = sum(1 for j in range(len(teams)) if j != i and maximo[j] >= minimo[i])
        criterios: dict[str, dict[str, Any]] = {}

        for chave, k in top_k.items():
            impossivel = certos_acima >= k
            criterios[chave] = {
                "possivel": not impossivel,
                "certo": bool(podem_acima < k and not impossivel),
                "motivo": (
                    f"{certos_acima} clube(s) terminam acima em qualquer cenário; "
                    f"o máximo possível deste clube é {maximo[i]} pontos"
                ) if impossivel else None,
            }

        impossivel_cair = podem_acima < ACIMA_PARA_CAIR
        rebaixado = certos_acima >= ACIMA_PARA_CAIR and not impossivel_cair
        criterios["rebaixamento"] = {
            "possivel": not impossivel_cair,
            "certo": bool(rebaixado),
            "clubes_certos_acima": certos_acima,
            "melhor_posicao_possivel": certos_acima + 1,
            "pior_posicao_possivel": podem_acima + 1,
            "maximo_pontos": maximo[i],
            "motivo": (
                f"apenas {podem_acima} clube(s) ainda podem terminar acima; "
                f"o rebaixamento exigiria {ACIMA_PARA_CAIR}"
            ) if impossivel_cair else None,
            "motivo_certeza": (
                f"{certos_acima} clubes já têm mais pontos que o máximo "
                f"alcançável de {maximo[i]} pontos; restam {remaining[i]} jogos"
            ) if rebaixado else None,
        }

        # A faixa-base da Sul-Americana equivale às posições 6º–11º.
        # Limites conservadores permitem provar exclusão ou garantia, sem
        # transformar ausência em Monte Carlo em uma impossibilidade.
        melhor_posicao = certos_acima + 1
        pior_posicao = podem_acima + 1
        sula_impossivel = melhor_posicao > 11 or pior_posicao < 6
        sula_certa = melhor_posicao >= 6 and pior_posicao <= 11
        criterios["sul_americana_base"] = {
            "possivel": not sula_impossivel,
            "certo": sula_certa,
            "motivo": (
                f"o clube só pode terminar entre {melhor_posicao}º e {pior_posicao}º "
                "pelos limites de pontuação, fora da faixa-base 6º–11º"
            ) if sula_impossivel else None,
            "motivo_certeza": (
                f"posição garantida entre {melhor_posicao}º e {pior_posicao}º, "
                "integralmente dentro da faixa-base 6º–11º"
            ) if sula_certa else None,
        }

        resultado[team] = criterios
    # R35-R1: prova adicional, válida para TODOS os clubes, com confronto
    # direto e vitórias. Nunca substitui dados nem altera 2M simulações.
    standings = {
        team: {"pontos": int(state.points[i]), "vitorias": int(state.wins[i])}
        for i, team in enumerate(teams)
    }
    fixtures = [(f.fixture.home, f.fixture.away) for f in forecasts]
    proven = certify_top_k(resultado, standings, fixtures)
    # Incomplete or omitted fixtures must never imply a mathematical title.
    complete = all(int(state.played[i]) + remaining[i] == 38 for i in range(len(teams)))
    champion = champion_certified_by_points_wins(standings, fixtures) if complete else None
    if champion:
        lead = standings[champion]
        proof = (
            f"Título matematicamente confirmado: {champion} tem "
            f"{lead['pontos']} pontos e {lead['vitorias']} vitórias. "
            "Nenhum rival alcança pontos superiores ou iguala os pontos com "
            "vitórias suficientes; cálculo considera os 38 jogos por clube "
            "e o primeiro critério de desempate do Brasileirão."
        )
        for name, criteria in proven.items():
            is_champion = name == champion
            criteria["campeao"].update({
                "possivel": is_champion,
                "certo": is_champion,
                "motivo": None if is_champion else f"Impossível: {proof}",
                "motivo_certeza": proof if is_champion else None,
            })
    return proven


def apply_continental_mathematical_certainty(
    teams: Sequence[dict[str, Any]],
    structural: Mapping[str, Mapping[str, Mapping[str, Any]]],
    continental_config: Mapping[str, Any],
) -> None:
    """Prova 0/0/100 nas vagas continentais, sem confundir rebaixamento com inelegibilidade.

    A alocação deste modelo usa G5 + no máximo quatro vagas de campeões/vice
    (Libertadores, Sul-Americana e os dois finalistas da Copa do Brasil) +
    seis vagas da Sul-Americana. Sobreposições/repasses não aumentam o TOTAL
    de clubes da Série A contemplados. Um clube abaixo desta fronteira e
    eliminado de todas as copas NÃO pode classificar-se por qualquer via.
    O critério é suficiente (conservador), não pretende detectar todos os casos.
    """
    def certify_base_destination(detail: dict[str, Any], certain: bool, reason: str) -> None:
        """Registra prova matemática sem alterar os percentuais Monte Carlo."""
        detail["exibicao"] = "100%" if certain else "0%"
        detail["possivel_estruturalmente"] = certain
        detail["impossivel_estruturalmente"] = not certain
        detail["certeza_estrutural"] = certain
        detail["motivo_certeza"] = reason if certain else None
        detail["motivo_impossibilidade"] = None if certain else reason
        detail["limite_superior_95_regra_dos_tres_pct"] = None

    base = int(continental_config.get("brasileirao_vagas_diretas", 4)) + int(
        continental_config.get("brasileirao_vagas_preliminares", 1)
    )
    sula = int(continental_config.get("sul_americana_vagas", 6))
    max_qualificados = base + sula + 4
    for item in teams:
        name = item["clube"]
        relegation = structural[name]["rebaixamento"]
        best_rank = int(relegation["melhor_posicao_possivel"])
        if best_rank <= max_qualificados:
            continue
        breakdown = item["decomposicao_chances"]
        lib_routes = breakdown["libertadores"]["vias"]
        cups = ("via_copa_do_brasil", "via_titulo_libertadores", "via_titulo_sul_americana")
        if not all(lib_routes[route]["impossivel_estruturalmente"] is True for route in cups):
            continue  # Rebaixado ainda pode obter vaga diretamente por título de copa.

        reason = (
            f"Mesmo no melhor cenário, o clube termina a partir do {best_rank}º lugar "
            f"({relegation['clubes_certos_acima']} adversários matematicamente acima). "
            f"No máximo {max_qualificados} clubes da Série A podem obter vagas "
            "continentais pelo Brasileirão e repasses; o clube não disputa mais "
            "nenhuma das copas que oferecem vaga direta."
        )
        p = item["probabilidades_pct"]
        details = item["probabilidades_detalhes"]
        if any(float(p[key]) != target for key, target in (
            ("libertadores", 0), ("sul_americana", 0),
            ("sem_competicao_continental", 100)
        )):
            raise ValueError(f"Contradição entre prova e Monte Carlo continental: {name}")

        def certify(detail: dict[str, Any], certain: bool) -> None:
            detail["exibicao"] = "100%" if certain else "0%"
            detail["possivel_estruturalmente"] = certain
            detail["impossivel_estruturalmente"] = not certain
            detail["certeza_estrutural"] = certain
            detail["motivo_certeza"] = reason if certain else None
            detail["motivo_impossibilidade"] = None if certain else reason
            detail["limite_superior_95_regra_dos_tres_pct"] = None

        for destination in ("libertadores", "sul_americana", "sem_competicao_continental"):
            certainty = destination == "sem_competicao_continental"
            certify(details[destination], certainty)
            certify(breakdown[destination]["total"], certainty)
        for destination in ("libertadores", "sul_americana"):
            for detail in breakdown[destination]["vias"].values():
                certify(detail, False)
        for detail in breakdown["libertadores"]["subvias_copa_do_brasil"].values():
            certify(detail, False)
        # É impossível ingressar na faixa-base 6º–11º quando a melhor
        # classificação já ultrapassa o total máximo de vagas continentais.
        certify(details["sul_americana_base"], False)
        item["situacao_matematica"] = {
            **item.get("situacao_matematica", {}),
            "destino_continental": "sem_competicao_confirmado",
            "limite_posicao_melhor": best_rank,
            "limite_total_classificados": max_qualificados,
            "fundamento_continental": reason,
        }


    # A classificação matemática no G5 é uma prova de vaga na Libertadores,
    # não uma estimativa de Monte Carlo. Propaga a prova ao destino continental
    # integrado e aos dois destinos mutuamente exclusivos, para todos os clubes.
    for item in teams:
        name = item["clube"]
        base_detail = item["probabilidades_detalhes"].get("libertadores_base") or {}
        base_proof = (structural.get(name) or {}).get("libertadores_base") or {}
        if base_detail.get("certeza_estrutural") is not True:
            continue
        # R35-R1: auditorias de replay podem verificar somente a prova de G11
        # sobre um snapshot previamente certificado de G5. Ausência do campo
        # G5 no conjunto de provas PARCIAL não invalida uma certificação
        # preexistente. Em produção, structural_status() sempre o fornece:
        # contradição explícita continua falhando fechada.
        if not base_proof:
            continue
        if base_proof.get("certo") is not True:
            raise ValueError(f"Certeza de G5 sem prova de pontuação: {name}")
        expected = {
            "libertadores": 100.0,
            "sul_americana": 0.0,
            "sem_competicao_continental": 0.0,
        }
        probabilities = item["probabilidades_pct"]
        if any(float(probabilities[field]) != value for field, value in expected.items()):
            raise ValueError(
                f"Destinos continentais contradizem vaga-base matematicamente garantida: {name}"
            )
        reason = (
            base_proof.get("motivo_certeza")
            or "A posição entre os cinco primeiros é garantida pelos limites "
               "de pontos que os adversários ainda podem alcançar."
        )
        details = item["probabilidades_detalhes"]
        breakdown = item["decomposicao_chances"]
        for field, value in expected.items():
            certain = value == 100.0
            certify_base_destination(details[field], certain, reason)
            certify_base_destination(breakdown[field]["total"], certain, reason)
        for route, detail in breakdown["libertadores"]["vias"].items():
            certify_base_destination(detail, route == "via_brasileirao", reason)
        for detail in breakdown["libertadores"]["subvias_copa_do_brasil"].values():
            certify_base_destination(detail, False, reason)
        for detail in breakdown["sul_americana"]["vias"].values():
            certify_base_destination(detail, False, reason)
        item["situacao_matematica"] = {
            **item.get("situacao_matematica", {}),
            "destino_continental": "libertadores_confirmado",
            "fundamento_continental": reason,
        }

    # Propagação conservadora para TODAS as faixas: 6º–11º e ao menos uma
    # vaga continental. Os 5 primeiros recebem Libertadores; entre os demais,
    # as 6 vagas da Sul-Americana seguem a classificação. Logo qualquer clube
    # comprovadamente no G11 terá uma vaga continental (mas não necessariamente
    # a Libertadores).
    for item in teams:
        name = item["clube"]
        proof = structural.get(name) or {}
        details = item["probabilidades_detalhes"]
        base_sula = proof.get("sul_americana_base") or {}
        if base_sula.get("certo") is True or base_sula.get("possivel") is False:
            certain = base_sula.get("certo") is True
            expected_base = 100.0 if certain else 0.0
            if float(item["probabilidades_pct"]["sul_americana_base"]) != expected_base:
                raise ValueError(f"Faixa-base 6º–11º contradiz limite matemático: {name}")
            reason = (
                base_sula.get("motivo_certeza") if certain else base_sula.get("motivo")
            ) or "Limite matemático da faixa-base 6º–11º pela pontuação restante."
            certify_base_destination(details["sul_americana_base"], certain, reason)

        league_proof = proof.get("rebaixamento") or {}
        worst_rank = league_proof.get("pior_posicao_possivel")
        if worst_rank is None or int(worst_rank) > base + sula:
            continue
        if float(item["probabilidades_pct"]["sem_competicao_continental"]) != 0.0:
            raise ValueError(f"G{base + sula} garantido contradiz chance sem continental: {name}")
        reason = (
            f"No máximo {int(worst_rank)}º lugar pelos limites de pontuação. "
            f"O modelo assegura vaga continental aos {base + sula} primeiros "
            f"({base} Libertadores-base e {sula} Sul-Americana)."
        )
        certify_base_destination(details["sem_competicao_continental"], False, reason)
        certify_base_destination(
            item["decomposicao_chances"]["sem_competicao_continental"]["total"], False, reason
        )
        item["situacao_matematica"] = {
            **item.get("situacao_matematica", {}),
            "vaga_continental_garantida": True,
            "limite_posicao_pior": int(worst_rank),
            "fundamento_vaga_continental": reason,
        }


def run_monte_carlo(
    state: CurrentState,
    forecasts: Sequence[MatchForecast],
    simulations: int,
    seed: int,
    rho: float,
    return_samples: bool = False,
    bolao_participants: Sequence[dict[str, Any]] | None = None,
    bolao_rules: dict[str, Any] | None = None,
    display_threshold_pct: float = 0.001,
    position_interval_percentiles: tuple[int, int] = (10, 90),
) -> dict[str, Any]:
    if simulations < 10_000:
        raise ValueError("produção exige pelo menos 10.000 simulações")
    lower_position_pct, upper_position_pct = (int(position_interval_percentiles[0]), int(position_interval_percentiles[1]))
    if not 0 <= lower_position_pct < upper_position_pct <= 100:
        raise ValueError("percentis da faixa de posição precisam satisfazer 0 <= inferior < superior <= 100")
    team_index = {team: index for index, team in enumerate(state.teams)}
    points = np.broadcast_to(state.points, (simulations, 20)).copy()
    wins = np.broadcast_to(state.wins, (simulations, 20)).copy()
    goals_for = np.broadcast_to(state.goals_for, (simulations, 20)).copy()
    goals_against = np.broadcast_to(state.goals_against, (simulations, 20)).copy()
    played = np.broadcast_to(state.played, (simulations, 20)).copy()
    rng = np.random.default_rng(seed)

    for forecast in forecasts:
        home_index = team_index[forecast.fixture.home]
        away_index = team_index[forecast.fixture.away]
        home_goals, away_goals = sample_scores(rng, forecast, simulations, rho)
        goals_for[:, home_index] += home_goals
        goals_against[:, home_index] += away_goals
        goals_for[:, away_index] += away_goals
        goals_against[:, away_index] += home_goals
        played[:, home_index] += 1
        played[:, away_index] += 1
        home_win = home_goals > away_goals
        away_win = away_goals > home_goals
        draw = ~(home_win | away_win)
        points[:, home_index] += home_win.astype(np.int16) * 3 + draw.astype(np.int16)
        points[:, away_index] += away_win.astype(np.int16) * 3 + draw.astype(np.int16)
        wins[:, home_index] += home_win.astype(np.int16)
        wins[:, away_index] += away_win.astype(np.int16)

    if not np.all(played == 38):
        offenders = np.where(np.any(played != 38, axis=0))[0]
        raise ValueError(f"simulação não encerrou com 38 jogos: {[state.teams[i] for i in offenders]}")

    goal_difference = goals_for - goals_against
    # Critérios primários oficiais: pontos, vitórias, saldo e gols pró.
    # Empates residuais após esses quatro critérios são resolvidos por uma
    # chave pseudoaleatória reproduzível, pois cartões e confronto direto não
    # estão disponíveis de forma homogênea para todas as partidas simuladas.
    residual = rng.integers(0, np.iinfo(np.int32).max, size=(simulations, 20), dtype=np.int32)
    order = np.lexsort((residual, -goals_for, -goal_difference, -wins, -points), axis=1)
    positions = np.empty_like(order, dtype=np.uint8)
    rows = np.arange(simulations)[:, None]
    positions[rows, order] = np.arange(1, 21, dtype=np.uint8)[None, :]

    sorted_points = points[rows, order]
    sorted_wins = wins[rows, order]
    sorted_gd = goal_difference[rows, order]
    sorted_gf = goals_for[rows, order]
    residual_ties = (
        (sorted_points[:, :-1] == sorted_points[:, 1:])
        & (sorted_wins[:, :-1] == sorted_wins[:, 1:])
        & (sorted_gd[:, :-1] == sorted_gd[:, 1:])
        & (sorted_gf[:, :-1] == sorted_gf[:, 1:])
    )
    simulations_with_residual_tie = int(np.any(residual_ties, axis=1).sum())
    total_residual_pairs = int(residual_ties.sum())

    half = simulations // 2
    team_results: list[dict[str, Any]] = []
    projection_sort_keys: dict[str, tuple[float, float, float, float, float]] = {}
    position_matrix: dict[str, list[float]] = {}
    convergence_deltas: list[float] = []
    # Aritmética antes da estatística: o que já está provado não depende de sorteio.
    structural = structural_status(state, forecasts)
    for index, team in enumerate(state.teams):
        team_positions = positions[:, index]
        counts = np.bincount(team_positions, minlength=21)[1:21]
        distribution = counts / simulations
        position_matrix[team] = [round(float(value * 100.0), 6) for value in distribution]
        criterion_masks = {
            "campeao": team_positions == 1,
            "g4": team_positions <= 4,
            "g6": team_positions <= 6,
            "libertadores_base": team_positions <= 5,
            "sul_americana_base": (team_positions >= 6) & (team_positions <= 11),
            "rebaixamento": team_positions >= 17,
        }
        criterion_counts = {key: int(np.sum(mask)) for key, mask in criterion_masks.items()}
        probabilities = {key: count / simulations for key, count in criterion_counts.items()}
        first_half = positions[:half, index]
        second_half = positions[half : 2 * half, index]
        for criterion, predicate in (
            ("campeao", lambda values: values == 1),
            ("g4", lambda values: values <= 4),
            ("g6", lambda values: values <= 6),
            ("rebaixamento", lambda values: values >= 17),
        ):
            delta = abs(float(np.mean(predicate(first_half))) - float(np.mean(predicate(second_half))))
            convergence_deltas.append(delta)
        points_team = points[:, index]
        position_mean = float(np.mean(team_positions))
        points_mean = float(np.mean(points_team))
        wins_mean = float(np.mean(wins[:, index]))
        goal_difference_mean = float(np.mean(goal_difference[:, index]))
        goals_for_mean = float(np.mean(goals_for[:, index]))
        projection_sort_keys[team] = (
            points_mean,
            wins_mean,
            goal_difference_mean,
            goals_for_mean,
            position_mean,
        )
        position_lower = int(np.percentile(team_positions, lower_position_pct, method="nearest"))
        position_upper = int(np.percentile(team_positions, upper_position_pct, method="nearest"))
        team_results.append(
            {
                "clube": team,
                "posicao_atual": index + 1,
                "pontos_atuais": int(state.points[index]),
                "jogos_atuais": int(state.played[index]),
                "probabilidades_pct": {
                    key: round(value * 100.0, 6) for key, value in probabilities.items()
                },
                "probabilidades_detalhes": {
                    key: display_probability(
                        count,
                        simulations,
                        display_threshold_pct,
                        structurally_possible=structural[team].get(key, {}).get("possivel", True),
                        structurally_certain=structural[team].get(key, {}).get("certo", False),
                        impossibility_reason=structural[team].get(key, {}).get("motivo"),
                        certainty_reason=structural[team].get(key, {}).get("motivo_certeza"),
                    )
                    for key, count in criterion_counts.items()
                },
                # A média marginal continua publicada para auditoria. A posição
                # única da classificação projetada é atribuída após processar
                # os 20 clubes, usando a pontuação média sem arredondamento.
                "posicao_projetada": None,
                "posicao_classificacao_projetada": None,
                "posicao_projetada_media": round(position_mean, 4),
                "posicao_projetada_mediana": int(np.median(team_positions)),
                "classificacao_projetada_criterios": {
                    "pontos_medios": round(points_mean, 8),
                    "vitorias_medias": round(wins_mean, 8),
                    "saldo_medio": round(goal_difference_mean, 8),
                    "gols_pro_medios": round(goals_for_mean, 8),
                    "posicao_media_simulada": round(position_mean, 8),
                },
                "faixa_posicao_80": {
                    "melhor": min(position_lower, position_upper),
                    "pior": max(position_lower, position_upper),
                    "percentil_inferior": lower_position_pct,
                    "percentil_superior": upper_position_pct,
                },
                "pontos_projetados": {
                    "media": _round_half_up(points_mean),
                    "media_estimada": round(points_mean, 3),
                    "mediana": int(np.median(points_team)),
                    "percentil_10": int(np.percentile(points_team, 10, method="nearest")),
                    "percentil_90": int(np.percentile(points_team, 90, method="nearest")),
                    "minimo_simulado": int(np.min(points_team)),
                    "maximo_simulado": int(np.max(points_team)),
                },
                "distribuicao_posicoes_pct": position_matrix[team],
            }
        )

    projected_table = sorted(
        team_results,
        key=lambda item: (
            -projection_sort_keys[item["clube"]][0],
            -projection_sort_keys[item["clube"]][1],
            -projection_sort_keys[item["clube"]][2],
            -projection_sort_keys[item["clube"]][3],
            projection_sort_keys[item["clube"]][4],
            item["clube"],
        ),
    )
    for projected_position, item in enumerate(projected_table, start=1):
        item["posicao_classificacao_projetada"] = projected_position
        # Mantém compatibilidade com consumidores anteriores, agora com a
        # semântica correta: uma posição exclusiva na tabela projetada.
        item["posicao_projetada"] = projected_position

    bolao = None
    if bolao_participants:
        bolao = calculate_bolao_probabilities(
            bolao_participants, bolao_rules or {}, state, points, positions, simulations,
            display_threshold_pct=display_threshold_pct,
        )

    team_results.sort(key=lambda item: (-item["probabilidades_pct"]["campeao"], item["posicao_projetada_media"]))
    standard_error_max = 100.0 * math.sqrt(0.25 / simulations)
    output: dict[str, Any] = {
        "clubes": team_results,
        "classificacao_projetada": {
            "posicoes_unicas": True,
            "criterios": [
                "pontos finais médios",
                "vitórias médias",
                "saldo de gols médio",
                "gols pró médios",
                "posição média simulada",
                "nome do clube como chave estável residual",
            ],
            "ordem": [
                {
                    "posicao": item["posicao_classificacao_projetada"],
                    "clube": item["clube"],
                    **item["classificacao_projetada_criterios"],
                }
                for item in projected_table
            ],
        },
        "simulacoes": simulations,
        "semente": seed,
        "convergencia": {
            "erro_padrao_maximo_pontos_percentuais": round(standard_error_max, 6),
            "margem_95_maxima_pontos_percentuais": round(1.96 * standard_error_max, 6),
            "maior_diferenca_entre_metades_pontos_percentuais": round(
                100.0 * max(convergence_deltas, default=0.0), 6
            ),
        },
        "desempate_residual": {
            "simulacoes_com_empate_apos_pontos_vitorias_saldo_gols": simulations_with_residual_tie,
            "percentual_simulacoes": round(100.0 * simulations_with_residual_tie / simulations, 6),
            "pares_residuais": total_residual_pairs,
        },
    }
    if bolao is not None:
        output["_bolao"] = bolao
    if return_samples:
        point_counts = np.bincount(points.ravel(), minlength=115).astype(np.int64)
        champion_points = points[rows[:, 0], order[:, 0]]
        title_counts = np.bincount(champion_points, minlength=115).astype(np.int64)
        permanence_counts = np.zeros(115, dtype=np.int64)
        for team_index_value in range(20):
            safe_points = points[positions[:, team_index_value] <= 16, team_index_value]
            permanence_counts += np.bincount(safe_points, minlength=115).astype(np.int64)
        output["_league_order"] = order
        output["_league_points"] = points
        output["_point_objectives"] = {
            "total": point_counts.tolist(),
            "titulo": title_counts.tolist(),
            "permanencia": permanence_counts.tolist(),
        }
    return output



def _weighted_isotonic(values: Sequence[float], weights: Sequence[int]) -> list[float]:
    """Regressão isotônica crescente (PAVA), sem dependência externa."""
    blocks: list[list[float]] = []
    for index, (value, weight) in enumerate(zip(values, weights)):
        w = max(1, int(weight))
        blocks.append([float(index), float(index), float(value) * w, float(w)])
        while len(blocks) >= 2:
            prev = blocks[-2]
            curr = blocks[-1]
            if prev[2] / prev[3] <= curr[2] / curr[3] + 1e-15:
                break
            merged = [prev[0], curr[1], prev[2] + curr[2], prev[3] + curr[3]]
            blocks[-2:] = [merged]
    result = [0.0] * len(values)
    for start, end, weighted_sum, total_weight in blocks:
        fitted = min(1.0, max(0.0, weighted_sum / total_weight))
        for index in range(int(start), int(end) + 1):
            result[index] = fitted
    return result


def build_points_thresholds(
    point_objectives: dict[str, Any],
    continental_points: dict[str, Any],
    simulations: int,
    generated_at: str,
    model_version: str,
    input_hash: str,
) -> dict[str, Any]:
    totals = np.asarray(point_objectives["total"], dtype=np.int64)
    objective_counts = {
        "titulo": np.asarray(point_objectives["titulo"], dtype=np.int64),
        "libertadores": np.asarray(continental_points["libertadores"], dtype=np.int64),
        "sul_americana_ou_melhor": np.asarray(continental_points["sul_americana_ou_melhor"], dtype=np.int64),
        "permanencia": np.asarray(point_objectives["permanencia"], dtype=np.int64),
    }
    active_points = np.flatnonzero(totals > 0)
    if active_points.size == 0:
        raise ValueError("sem amostras para calcular cortes por pontuação")
    min_point, max_point = int(active_points.min()), int(active_points.max())
    points = list(range(min_point, max_point + 1))
    weights = [int(totals[p]) if totals[p] > 0 else 1 for p in points]
    curves: dict[str, list[float]] = {}
    raw_curves: dict[str, list[float | None]] = {}
    for key, counts in objective_counts.items():
        raw = [None if totals[p] == 0 else float(counts[p] / totals[p]) for p in points]
        # Preenche lacunas raras com o último valor conhecido antes da PAVA.
        filled: list[float] = []
        last = 0.0
        for value in raw:
            if value is not None:
                last = value
            filled.append(last)
        curves[key] = _weighted_isotonic(filled, weights)
        raw_curves[key] = raw

    targets = [50.0, 60.0, 70.0, 80.0, 90.0, 95.0, 97.0, 99.0, 99.5, 99.9, 100.0]
    rows = []
    for target in targets:
        target_fraction = target / 100.0
        row: dict[str, Any] = {
            "probabilidade_pct": target,
            # Mesmo vocabulário da tabela de clubes: o til marca resultado
            # empírico das simulações, sem prova matemática.
            "rotulo": "~100% dos cenários" if target == 100.0 else (f"{target:g}%".replace(".", ",")),
        }
        for key, curve in curves.items():
            threshold = next((point for point, probability in zip(points, curve) if probability + 1e-12 >= target_fraction), None)
            row[key] = threshold
        rows.append(row)

    detailed = []
    for offset, point in enumerate(points):
        if totals[point] <= 0:
            continue
        detailed.append({
            "pontos": point,
            "amostras": int(totals[point]),
            **{
                key: {
                    "bruta_pct": round(float((raw_curves[key][offset] or 0.0) * 100.0), 6),
                    "calibrada_pct": round(float(curves[key][offset] * 100.0), 6),
                }
                for key in curves
            },
        })

    for key in objective_counts:
        values = [row[key] for row in rows if row[key] is not None]
        if values != sorted(values):
            raise ValueError(f"cortes não monotônicos para {key}: {values}")
    return {
        "schema_version": 1,
        "projeto": "AF-Previsão — Probabilidades por pontuação final",
        "temporada": 2026,
        "status": "ok",
        "gerado_em": generated_at,
        "versao_modelo": model_version,
        "hash_entrada": input_hash,
        "simulacoes": simulations,
        "metodo": {
            "definicao": "menor pontuação final cuja probabilidade calibrada é igual ou superior ao nível indicado",
            "calibracao": "regressão isotônica crescente ponderada pela quantidade de observações em cada pontuação",
            "sul_americana_ou_melhor": "classificação à Sul-Americana ou à Libertadores; a união evita o paradoxo de uma pontuação maior reduzir a chance de objetivo continental",
            "percentual_100": "ocorreu em todos os universos simulados disponíveis para aquela faixa; não é prova de impossibilidade matemática do cenário contrário",
        },
        "niveis": rows,
        "curva_por_pontuacao": detailed,
        "auditoria": {
            "observacoes_clube_universo": int(np.sum(totals)),
            "pontos_minimos_observados": min_point,
            "pontos_maximos_observados": max_point,
            "objetivos": list(objective_counts),
            "curvas_monotonicas": True,
        },
    }

def dixon_coles_sensitivity(forecasts: Sequence[MatchForecast], rho: float) -> dict[str, Any]:
    deltas: list[float] = []
    low_score_changes: list[float] = []
    for forecast in forecasts:
        base_matrix = score_matrix(forecast.home_rate, forecast.away_rate, 0.0)
        dc_matrix = score_matrix(forecast.home_rate, forecast.away_rate, rho)
        base_outcome = outcome_from_matrix(base_matrix)
        dc_outcome = outcome_from_matrix(dc_matrix)
        deltas.extend(abs(base_outcome[index] - dc_outcome[index]) for index in range(3))
        base_low = sum(base_matrix[i][j] for i, j in ((0, 0), (1, 0), (0, 1), (1, 1)))
        dc_low = sum(dc_matrix[i][j] for i, j in ((0, 0), (1, 0), (0, 1), (1, 1)))
        low_score_changes.append(dc_low - base_low)
    return {
        "rho_testado": rho,
        "aplicado_na_producao": False,
        "motivo": (
            "A Execução 1 mostrou melhora de calibração, mas piora nas três regras próprias de pontuação. "
            "A versão 1.0 mantém rho=0 e publica esta sensibilidade para reavaliação versionada."
        ),
        "diferenca_media_absoluta_1x2_pontos_percentuais": round(
            100.0 * float(np.mean(deltas)) if deltas else 0.0, 6
        ),
        "diferenca_maxima_1x2_pontos_percentuais": round(
            100.0 * max(deltas, default=0.0), 6
        ),
        "alteracao_media_massa_placares_baixos_pontos_percentuais": round(
            100.0 * float(np.mean(low_score_changes)) if low_score_changes else 0.0, 6
        ),
    }


def af_score_diagnostic(model: dict[str, Any], state: CurrentState) -> dict[str, Any]:
    if not AF_SCORE_PATH.exists():
        return {"disponivel": False, "aplicado_na_producao": False, "motivo": "arquivo AF-Score ausente"}
    data = load_json(AF_SCORE_PATH)
    ranking = data.get("ranking") or []
    scores = {str(item.get("clube") or item.get("time")): float(item.get("indice_final") or 0.0) for item in ranking}
    common = [team for team in state.teams if team in scores]
    if len(common) != 20:
        return {
            "disponivel": True,
            "cobertura_clubes": len(common),
            "aplicado_na_producao": False,
            "motivo": "cobertura incompleta no ranking atual",
        }
    model_strength = []
    af_values = []
    for team in common:
        attack = float(model.get("attack", {}).get(team, 0.0))
        defence = float(model.get("defence", {}).get(team, 0.0))
        model_strength.append(attack + defence)  # defesa positiva no MAP significa menos gols sofridos
        af_values.append(scores[team])
    correlation = float(np.corrcoef(model_strength, af_values)[0, 1]) if np.std(model_strength) > 0 else 0.0
    return {
        "disponivel": True,
        "cobertura_clubes": 20,
        "correlacao_pearson_com_forca_map": round(correlation, 6),
        "aplicado_na_producao": False,
        "motivo": (
            "O AF-Score não possui série histórica homogênea em 2023–2025. Incluí-lo agora impediria "
            "backtesting temporal equivalente e poderia introduzir vazamento."
        ),
    }


def serialize_match_forecasts(
    forecasts: Sequence[MatchForecast], limit: int | None = None
) -> list[dict[str, Any]]:
    output: list[dict[str, Any]] = []
    selected = forecasts if limit is None else forecasts[:limit]
    for forecast in selected:
        output.append(
            {
                "event_id": forecast.fixture.event_id,
                "rodada": forecast.fixture.round_no,
                "data_iso": forecast.fixture.kickoff,
                "mandante": forecast.fixture.home,
                "visitante": forecast.fixture.away,
                "estadio": forecast.fixture.stadium,
                "gols_esperados": {
                    "mandante": round(forecast.home_rate, 4),
                    "visitante": round(forecast.away_rate, 4),
                },
                "tendencia_recente": {
                    "taxa_base_mandante": round(forecast.base_home_rate if forecast.base_home_rate is not None else forecast.home_rate, 4),
                    "taxa_base_visitante": round(forecast.base_away_rate if forecast.base_away_rate is not None else forecast.away_rate, 4),
                    "ajuste_taxa_mandante_pct": round(forecast.trend_home_pct, 4),
                    "ajuste_taxa_visitante_pct": round(forecast.trend_away_pct, 4),
                },
                "probabilidades_pct": {
                    "mandante": round(100.0 * forecast.probabilities[0], 4),
                    "empate": round(100.0 * forecast.probabilities[1], 4),
                    "visitante": round(100.0 * forecast.probabilities[2], 4),
                },
                "placar_modal": {
                    "mandante": forecast.modal[0],
                    "visitante": forecast.modal[1],
                },
                "placares_mais_provaveis": [
                    {
                        "mandante": home,
                        "visitante": away,
                        "probabilidade_pct": round(100.0 * probability, 4),
                    }
                    for home, away, probability in forecast.score_probabilities
                ],
            }
        )
    return output


def highlight(teams: Sequence[dict[str, Any]], field: str, reverse: bool = True) -> dict[str, Any]:
    selected = sorted(
        teams,
        key=lambda item: item["probabilidades_pct"][field],
        reverse=reverse,
    )[0]
    return {
        "clube": selected["clube"],
        "probabilidade_pct": selected["probabilidades_pct"][field],
    }


def history_snapshot_hash(snapshot: dict[str, Any]) -> str:
    """Calcula o hash canônico do snapshot, incluindo o elo anterior."""
    payload = dict(snapshot)
    payload.pop("hash_snapshot", None)
    serialized = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(serialized).hexdigest()


def _completed_match_payload(match: Match) -> dict[str, Any]:
    return {
        "id": str(match.source_id),
        "rodada": int(match.round_no),
        "data": match.played_on.isoformat(),
        "mandante": match.home,
        "visitante": match.away,
        "gols_mandante": int(match.home_goals),
        "gols_visitante": int(match.away_goals),
    }


def completed_results_state_hash(current_matches: Sequence[Match]) -> str:
    """Hash estável dos resultados concluídos do Brasileirão."""
    rows = [
        _completed_match_payload(match)
        for match in sorted(current_matches, key=lambda item: (item.played_on, item.source_id))
    ]
    return canonical_hash_payload({"schema": 1, "resultados_concluidos": rows})


def history_prediction_state_hash(
    current_matches: Sequence[Match],
    model_version: str,
) -> tuple[str, dict[str, Any]]:
    """Identidade esportiva da previsão pública usada pelo histórico.

    Desde agosto/2026 o histórico precisa registrar também mudanças factuais das
    três copas que alteram as vagas continentais. O estado combina apenas entradas
    esportivas estáveis: resultados concluídos do Brasileirão, snapshots das copas
    e versão declarada do modelo. Timestamp, cache e nova amostragem Monte Carlo
    não criam um novo estado por si só.
    """
    br_hash = completed_results_state_hash(current_matches)
    continental_hash = ""
    try:
        snapshots = load_continental_snapshots()
        if snapshots:
            continental_hash = continental_snapshots_state_hash(snapshots)
    except (OSError, ValueError, KeyError, TypeError):
        # Compatibilidade com self-tests e migração local sem snapshots completos.
        continental_hash = "indisponivel"
    components = {
        "schema": 2,
        "brasileirao_resultados": br_hash,
        "continental": continental_hash,
        "versao_modelo": str(model_version or ""),
    }
    return canonical_hash_payload(components), components


def build_team_history_states(current_matches: Sequence[Match]) -> dict[str, dict[str, Any]]:
    """Constrói a referência histórica individual de cada clube.

    A chave do clube muda apenas quando ele próprio conclui uma partida. Isso
    permite que a interface mostre R18, R19 ou até R4 em caso de jogo atrasado,
    sem repetir linhas quando apenas outro clube jogou.
    """
    by_team: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for match in sorted(current_matches, key=lambda item: (item.played_on, item.source_id)):
        row = _completed_match_payload(match)
        by_team[match.home].append(row)
        by_team[match.away].append(row)

    states: dict[str, dict[str, Any]] = {}
    for team, rows in by_team.items():
        last = rows[-1]
        states[team] = {
            "hash_estado_clube": canonical_hash_payload(
                {"schema": 1, "clube": team, "partidas_concluidas": rows}
            ),
            "rodada_referencia_clube": int(last["rodada"]),
            "ultimo_jogo_concluido_id": str(last["id"]),
            "jogos_concluidos": len(rows),
        }
    return states


def _legacy_snapshot_state_hash(snapshot: dict[str, Any]) -> str:
    """Deriva uma chave estável para snapshots anteriores ao schema 4."""
    clubs = list(snapshot.get("clubes") or [])
    stable_rows = []
    meaningful = False
    for row in sorted(clubs, key=lambda item: str(item.get("clube") or "")):
        stable = {
            "clube": row.get("clube"),
            "posicao_atual": row.get("posicao_atual"),
            "pontos_atuais": row.get("pontos_atuais"),
            "jogos_atuais": row.get("jogos_atuais"),
        }
        if any(stable[key] is not None for key in ("posicao_atual", "pontos_atuais", "jogos_atuais")):
            meaningful = True
        stable_rows.append(stable)
    if meaningful:
        return canonical_hash_payload({"schema": "legado-tabela-v1", "clubes": stable_rows})
    # O primeiro registro legado não tinha estado corrente completo; preserve-o.
    return canonical_hash_payload(
        {
            "schema": "legado-sem-tabela-v1",
            "gerado_em": snapshot.get("gerado_em"),
            "hash_entrada": snapshot.get("hash_entrada"),
        }
    )


def _team_state_from_completed_count(
    team: str,
    completed_count: Any,
    current_matches: Sequence[Match],
) -> dict[str, Any] | None:
    try:
        count = int(completed_count)
    except (TypeError, ValueError):
        return None
    if count <= 0:
        return None
    rows = [
        _completed_match_payload(match)
        for match in sorted(current_matches, key=lambda item: (item.played_on, item.source_id))
        if team in {match.home, match.away}
    ]
    if count > len(rows):
        return None
    subset = rows[:count]
    last = subset[-1]
    return {
        "hash_estado_clube": canonical_hash_payload(
            {"schema": 1, "clube": team, "partidas_concluidas": subset}
        ),
        "rodada_referencia_clube": int(last["rodada"]),
        "ultimo_jogo_concluido_id": str(last["id"]),
        "jogos_concluidos": len(subset),
    }


def compact_history_snapshots(
    snapshots: Sequence[dict[str, Any]],
    current_matches: Sequence[Match],
) -> list[dict[str, Any]]:
    """Remove estados esportivos repetidos e migra referências por clube.

    Em uma sequência duplicada, preserva a versão mais recente do mesmo estado,
    pois ela contém o schema e a decomposição probabilística mais atuais.
    """
    compacted: list[dict[str, Any]] = []
    for original in snapshots:
        snapshot = json.loads(json.dumps(original, ensure_ascii=False))
        snapshot.pop("hash_anterior", None)
        snapshot.pop("hash_snapshot", None)
        snapshot.setdefault("hash_estado_esportivo", _legacy_snapshot_state_hash(snapshot))
        for row in list(snapshot.get("clubes") or []):
            if row.get("hash_estado_clube") and row.get("rodada_referencia_clube") is not None:
                continue
            team = str(row.get("clube") or "").strip()
            migrated = _team_state_from_completed_count(team, row.get("jogos_atuais"), current_matches)
            if migrated:
                row.update(migrated)
        if compacted and compacted[-1].get("hash_estado_esportivo") == snapshot.get("hash_estado_esportivo"):
            compacted[-1] = snapshot
        else:
            compacted.append(snapshot)
    return compacted


def chain_history_snapshots(snapshots: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """Recalcula uma cadeia SHA-256 determinística sobre os snapshots retidos."""
    chained: list[dict[str, Any]] = []
    previous_hash: str | None = None
    for original in snapshots:
        snapshot = json.loads(json.dumps(original, ensure_ascii=False))
        snapshot["hash_anterior"] = previous_hash
        snapshot.pop("hash_snapshot", None)
        snapshot["hash_snapshot"] = history_snapshot_hash(snapshot)
        previous_hash = snapshot["hash_snapshot"]
        chained.append(snapshot)
    return chained


def validate_history_chain(history: dict[str, Any]) -> None:
    snapshots = list(history.get("snapshots") or [])
    previous_hash: str | None = None
    seen_inputs: set[str] = set()
    seen_sports_states: set[str] = set()
    for index, snapshot in enumerate(snapshots, start=1):
        input_hash = str(snapshot.get("hash_entrada") or "")
        if not input_hash:
            raise ValueError(f"histórico inválido no snapshot {index}: hash_entrada ausente")
        # No schema 5, o mesmo hash de entrada do Brasileirão pode coexistir em
        # estados continentais diferentes. A deduplicação canônica passa a ser
        # hash_estado_esportivo; schemas anteriores preservam a regra histórica.
        if int(history.get("schema_version") or 0) < 5 and input_hash in seen_inputs:
            raise ValueError(f"histórico inválido no snapshot {index}: hash_entrada duplicado")
        seen_inputs.add(input_hash)
        sports_hash = str(snapshot.get("hash_estado_esportivo") or "")
        if int(history.get("schema_version") or 0) >= 4:
            if not sports_hash or sports_hash in seen_sports_states:
                raise ValueError(
                    f"histórico inválido no snapshot {index}: estado esportivo ausente ou duplicado"
                )
            seen_sports_states.add(sports_hash)
        if snapshot.get("hash_anterior") != previous_hash:
            raise ValueError(f"histórico inválido no snapshot {index}: elo anterior divergente")
        computed = history_snapshot_hash(snapshot)
        if snapshot.get("hash_snapshot") != computed:
            raise ValueError(f"histórico inválido no snapshot {index}: hash do conteúdo divergente")
        clubs = list(snapshot.get("clubes") or [])
        if len(clubs) != 20 or len({str(item.get("clube") or "") for item in clubs}) != 20:
            raise ValueError(f"histórico inválido no snapshot {index}: clubes incompletos")
        previous_hash = computed
    integrity = history.get("integridade") or {}
    if integrity.get("quantidade_snapshots") != len(snapshots):
        raise ValueError("histórico inválido: quantidade declarada diverge da lista")
    if integrity.get("hash_final") != previous_hash:
        raise ValueError("histórico inválido: hash final diverge da cadeia")
    if int(history.get("schema_version") or 0) >= 4:
        published = history.get("estado_publicado") or {}
        if not str(published.get("hash_entrada") or ""):
            raise ValueError("histórico inválido: hash da publicação corrente ausente")
        if not str(published.get("hash_estado_esportivo") or ""):
            raise ValueError("histórico inválido: estado esportivo corrente ausente")


def build_history_document(
    snapshots: Sequence[dict[str, Any]],
    published_state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    chained = chain_history_snapshots(snapshots)
    history = {
        "schema_version": 5,
        "projeto": "AF-Previsão",
        "descricao": (
            "Histórico público e encadeado das probabilidades; um snapshot global por mudança "
            "esportiva que altere a previsão publicada, incluindo Brasileirão e competições continentais."
        ),
        "criterio_snapshot": {
            "global": "novo estado esportivo publicado: Brasileirão, Copa do Brasil, Libertadores ou Sul-Americana",
            "por_clube": "hash_previsao_clube identifica cada estado público materialmente distinto do clube",
            "identidade_global": "hash_estado_esportivo combina Brasileirão, competições continentais e versão do modelo",
            "hash_entrada": "pode repetir quando somente o estado continental muda; não é mais a chave de deduplicação global",
            "nao_gera_snapshot": [
                "nova execução sem mudança esportiva",
                "timestamp ou cache atualizado",
                "oscilação Monte Carlo sem mudança de entrada esportiva",
            ],
        },
        "estado_publicado": dict(published_state or {}),
        "total_snapshots": len(chained),
        "integridade": {
            "algoritmo": "SHA-256",
            "regra": "cada hash inclui todo o snapshot e o hash do elo anterior",
            "quantidade_snapshots": len(chained),
            "hash_inicial": chained[0].get("hash_snapshot") if chained else None,
            "hash_final": chained[-1].get("hash_snapshot") if chained else None,
            "encadeamento_valido": True,
        },
        "snapshots": chained,
    }
    validate_history_chain(history)
    return history


def _history_club_rows(
    teams: Sequence[dict[str, Any]],
    team_states: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in teams:
        club_state = team_states.get(item["clube"], {})
        row = {
                "clube": item["clube"],
                "posicao_atual": item.get("posicao_atual"),
                "pontos_atuais": item.get("pontos_atuais"),
                "jogos_atuais": item.get("jogos_atuais"),
                "rodada_referencia_clube": club_state.get("rodada_referencia_clube"),
                "ultimo_jogo_concluido_id": club_state.get("ultimo_jogo_concluido_id"),
                "hash_estado_clube": club_state.get("hash_estado_clube"),
                "posicao_projetada": item.get("posicao_projetada"),
                "posicao_classificacao_projetada": item.get(
                    "posicao_classificacao_projetada", item.get("posicao_projetada")
                ),
                "posicao_media_estimada": item.get("posicao_projetada_media"),
                "posicao_mediana": item.get("posicao_projetada_mediana"),
                "classificacao_projetada_criterios": item.get("classificacao_projetada_criterios"),
                "faixa_posicao_80": item.get("faixa_posicao_80"),
                "distribuicao_posicoes_pct": item.get("distribuicao_posicoes_pct"),
                "pontos_projetados": item["pontos_projetados"].get("media"),
                "pontos_media_estimada": item["pontos_projetados"].get(
                    "media_estimada", item["pontos_projetados"].get("media")
                ),
                "pontos_percentis": {
                    "p10": item["pontos_projetados"].get("percentil_10"),
                    "p50": item["pontos_projetados"].get("percentil_50"),
                    "p90": item["pontos_projetados"].get("percentil_90"),
                },
                "campeao_pct": item["probabilidades_pct"]["campeao"],
                "libertadores_pct": item["probabilidades_pct"].get("libertadores"),
                "sul_americana_pct": item["probabilidades_pct"].get("sul_americana"),
                "libertadores_base_pct": item["probabilidades_pct"]["libertadores_base"],
                "sul_americana_base_pct": item["probabilidades_pct"]["sul_americana_base"],
                "rebaixamento_pct": item["probabilidades_pct"]["rebaixamento"],
                "exibicao": {
                    key: detail.get("exibicao")
                    for key, detail in (item.get("probabilidades_detalhes") or {}).items()
                },
                "ocorrencias": {
                    key: detail.get("ocorrencias")
                    for key, detail in (item.get("probabilidades_detalhes") or {}).items()
                },
                "decomposicao_chances": item.get("decomposicao_chances"),
                "tendencia_recente": item.get("tendencia_recente"),
                # Compatibilidade com snapshots das versões anteriores.
                "pontos_medios": item["pontos_projetados"].get(
                    "media_estimada", item["pontos_projetados"].get("media")
                ),
            }
        # Identidade da previsão individual: muda quando qualquer valor público
        # relevante do clube muda, inclusive por uma classificação continental.
        row["hash_previsao_clube"] = canonical_hash_payload({
            "schema": 1,
            "clube": row.get("clube"),
            "jogos_atuais": row.get("jogos_atuais"),
            "posicao_atual": row.get("posicao_atual"),
            "pontos_atuais": row.get("pontos_atuais"),
            "posicao_projetada": row.get("posicao_projetada"),
            "faixa_posicao_80": row.get("faixa_posicao_80"),
            "pontos_projetados": row.get("pontos_projetados"),
            "pontos_percentis": row.get("pontos_percentis"),
            "campeao_pct": row.get("campeao_pct"),
            "libertadores_pct": row.get("libertadores_pct"),
            "sul_americana_pct": row.get("sul_americana_pct"),
        })
        rows.append(row)
    return rows


def _history_public_rows_signature(rows: Sequence[Mapping[str, Any]]) -> str:
    """Assinatura apenas do que é material para a timeline pública do clube."""
    normalized = []
    for row in rows:
        normalized.append({
            "clube": row.get("clube"),
            "jogos_atuais": row.get("jogos_atuais"),
            "posicao_atual": row.get("posicao_atual"),
            "pontos_atuais": row.get("pontos_atuais"),
            "posicao_projetada": row.get("posicao_classificacao_projetada", row.get("posicao_projetada")),
            "faixa_posicao_80": row.get("faixa_posicao_80"),
            "pontos_projetados": row.get("pontos_projetados", row.get("pontos_medios")),
            "pontos_percentis": row.get("pontos_percentis"),
            "campeao_pct": row.get("campeao_pct"),
            "libertadores_pct": row.get("libertadores_pct", row.get("libertadores_base_pct")),
            "sul_americana_pct": row.get("sul_americana_pct", row.get("sul_americana_base_pct")),
        })
    normalized.sort(key=lambda item: str(item.get("clube") or ""))
    return canonical_hash_payload({"schema": 1, "clubes": normalized})


def update_history(
    existing: dict[str, Any] | None,
    generated_at: str,
    input_hash: str,
    teams: Sequence[dict[str, Any]],
    model_version: str,
    round_reference: int,
    simulations: int,
    current_matches: Sequence[Match] | None = None,
    max_snapshots: int = 300,
) -> dict[str, Any]:
    if existing and int(existing.get("schema_version") or 0) >= 3:
        # Não recalcula silenciosamente uma cadeia já publicada: primeiro
        # verifica se o conteúdo ainda corresponde aos hashes registrados.
        validate_history_chain(existing)

    current_matches = list(current_matches or [])
    if current_matches:
        sports_state_hash, state_components = history_prediction_state_hash(current_matches, model_version)
    else:
        sports_state_hash = input_hash
        state_components = {"schema": "self-test", "hash_entrada": input_hash, "versao_modelo": model_version}
    team_states = build_team_history_states(current_matches) if current_matches else {}
    snapshots = compact_history_snapshots(
        list((existing or {}).get("snapshots") or []), current_matches
    )
    current_rows = _history_club_rows(teams, team_states)
    current_public_signature = _history_public_rows_signature(current_rows)
    previous_public_signature = (
        _history_public_rows_signature(list(snapshots[-1].get("clubes") or []))
        if snapshots else None
    )

    # Migração sem linha artificial: se apenas a definição da chave global mudou
    # e a previsão pública é materialmente idêntica, atualiza a identidade do
    # último snapshot e reencadeia os hashes. Se os percentuais/faixas mudaram
    # (ex.: classificação na Copa do Brasil), preserva ambos os estados.
    if (
        snapshots
        and snapshots[-1].get("hash_estado_esportivo") != sports_state_hash
        and previous_public_signature == current_public_signature
    ):
        snapshots[-1]["hash_estado_esportivo"] = sports_state_hash
        snapshots[-1]["estado_componentes"] = state_components
        snapshots[-1]["motivo_registro"] = snapshots[-1].get("motivo_registro") or "migracao_identidade_esportiva_sem_mudanca_publica"

    if not snapshots or snapshots[-1].get("hash_estado_esportivo") != sports_state_hash:
        snapshots.append(
            {
                "gerado_em": generated_at,
                "rodada_referencia": int(round_reference),
                "hash_entrada": input_hash,
                "hash_estado_esportivo": sports_state_hash,
                "estado_componentes": state_components,
                "motivo_registro": "mudanca_estado_esportivo_publicavel",
                "versao_modelo": model_version,
                "metodologia": "AF-Previsão Integrada com tendência controlada",
                "simulacoes": int(simulations),
                "clubes": current_rows,
            }
        )

    snapshots = snapshots[-max(1, int(max_snapshots)) :]
    published_state = {
        "gerado_em": generated_at,
        "hash_entrada": input_hash,
        "hash_estado_esportivo": sports_state_hash,
        "estado_componentes": state_components,
        "versao_modelo": model_version,
        "simulacoes": int(simulations),
    }
    return build_history_document(snapshots, published_state=published_state)


def reconcile_history_with_published_output(
    published_output: dict[str, Any],
    published_audit: dict[str, Any],
    history: dict[str, Any],
) -> dict[str, Any]:
    """Reconcilia metadados do histórico com o AF efetivamente publicado.

    Esta operação é deliberadamente leve: não executa Monte Carlo e não cria
    snapshot. Ela existe para o caminho em que o workflow preserva o último AF
    válido (`run_af=false`) ou interrompe uma nova publicação por
    dessincronização temporária da ESPN. Nesses casos, `estado_publicado` deve
    apontar para os mesmos metadados de probabilidades-brasileirao.json.
    """
    if published_output.get("status") != "ok":
        raise ValueError("não é possível sincronizar histórico: AF publicado inválido")
    if published_audit.get("status") != "ok":
        raise ValueError("não é possível sincronizar histórico: auditoria publicada inválida")

    output_hash = str(published_output.get("hash_entrada") or "").strip()
    audit_hash = str(published_audit.get("hash_entrada") or "").strip()
    if not output_hash or output_hash != audit_hash:
        raise ValueError(
            "não é possível sincronizar histórico: hash divergente entre AF e auditoria"
        )

    snapshots_original = list(history.get("snapshots") or [])
    if not snapshots_original:
        raise ValueError("não é possível sincronizar histórico vazio")
    if int(history.get("schema_version") or 0) >= 3:
        validate_history_chain(history)

    snapshots = compact_history_snapshots(snapshots_original, [])
    matching_snapshot = next(
        (item for item in reversed(snapshots) if str(item.get("hash_entrada") or "") == output_hash),
        None,
    )
    latest_snapshot = snapshots[-1] if snapshots else {}
    previous_published = history.get("estado_publicado") or {}
    sports_hash = str(
        (matching_snapshot or {}).get("hash_estado_esportivo")
        or previous_published.get("hash_estado_esportivo")
        or latest_snapshot.get("hash_estado_esportivo")
        or _legacy_snapshot_state_hash(latest_snapshot)
        or ""
    ).strip()
    if not sports_hash:
        raise ValueError("não é possível sincronizar histórico: estado esportivo ausente")

    published_state = {
        "gerado_em": published_output.get("gerado_em"),
        "hash_entrada": output_hash,
        "hash_estado_esportivo": sports_hash,
        "versao_modelo": published_output.get("versao_modelo"),
        "simulacoes": (published_output.get("simulacao") or {}).get("quantidade"),
    }
    reconciled = build_history_document(snapshots, published_state=published_state)
    if (reconciled.get("estado_publicado") or {}).get("hash_entrada") != output_hash:
        raise AssertionError("reconciliação não atualizou o hash da publicação corrente")
    return reconciled


def synchronize_history_publication_metadata() -> dict[str, Any]:
    """Sincroniza e grava apenas os metadados da publicação corrente."""
    if season_frozen():
        verify_season_freeze()
        return load_json(HISTORY_PATH)
    published_output = load_json(OUTPUT_PATH)
    published_audit = load_json(AUDIT_PATH)
    history = load_json(HISTORY_PATH)
    reconciled = reconcile_history_with_published_output(
        published_output, published_audit, history
    )
    if reconciled != history:
        write_json(HISTORY_PATH, reconciled)
        print(
            "Histórico sincronizado com o AF publicado: "
            f"{published_output.get('hash_entrada')}"
        )
    else:
        print("Histórico já estava sincronizado com o AF publicado.")
    return reconciled


def parse_optional_datetime(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=BRT)
        return parsed.astimezone(BRT)
    except ValueError:
        return None


def continental_collection_readiness(max_age_minutes: int = 30) -> dict[str, Any]:
    """Confirma que as três copas foram verificadas nesta execução recente.

    A consistência do hash esportivo continua sendo a prova da publicação. Esta
    checagem adicional impede que snapshots antigos, embora internamente válidos,
    sejam confundidos com uma coleta externa recém-realizada.
    """
    reasons: list[str] = []
    try:
        audit = load_json(CONTINENTAL_AUDIT_PATH)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        return {"pronto": False, "motivos": [f"auditoria continental indisponível: {exc}"]}
    generated = parse_optional_datetime(audit.get("gerado_em"))
    if not generated:
        reasons.append("auditoria continental sem horário válido")
    else:
        age = datetime.now(BRT) - generated
        if age > timedelta(minutes=max_age_minutes):
            reasons.append(
                "auditoria continental não pertence à execução corrente "
                f"({int(age.total_seconds() // 60)} min)"
            )
    if int(audit.get("schema_version") or 0) < 2:
        reasons.append("auditoria continental em schema anterior à coleta independente")
    if audit.get("status") != "ok" or audit.get("coleta_confiavel") is not True:
        reasons.append("uma ou mais competições continentais não foram confirmadas")
    if audit.get("snapshots_prontos_para_af") is False:
        reasons.append("auditoria continental marcou snapshots como impróprios para o AF")
    rows = {str(row.get("competicao") or ""): row for row in (audit.get("competicoes") or [])}
    expected = {"copa_do_brasil", "libertadores", "sul_americana"}
    if set(rows) != expected:
        reasons.append("auditoria continental não cobre exatamente as três competições")
    accepted = {"atualizado", "cache_valido", "preservado_apos_falha_seguro"}
    for key in sorted(expected):
        if key in rows and rows[key].get("status") not in accepted:
            reasons.append(f"{key}: coleta não confirmada ({rows[key].get('status')})")

    current_hash = ""
    try:
        snapshots = load_continental_snapshots()
        current_hash = continental_snapshots_state_hash(snapshots)
        audit_hash = str(audit.get("hash_estado_depois") or "")
        if not audit_hash:
            reasons.append("auditoria continental sem hash do estado coletado")
        elif audit_hash != current_hash:
            reasons.append("snapshots continentais divergem da auditoria da coleta corrente")
    except (OSError, ValueError, json.JSONDecodeError, ContinentalDataNotReady) as exc:
        reasons.append(f"snapshots continentais indisponíveis: {exc}")

    return {
        "pronto": not reasons,
        "gerado_em": audit.get("gerado_em"),
        "hash_estado": current_hash or audit.get("hash_estado_depois"),
        "mudanca_esportiva": bool(audit.get("mudanca_esportiva")),
        "motivos": reasons,
    }


def continental_snapshots_coverage(snapshots: dict[str, dict[str, Any]]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    timestamps: list[datetime] = []
    for key, snapshot in sorted(snapshots.items()):
        meta = snapshot.get("competicao") or {}
        generated = parse_optional_datetime(snapshot.get("gerado_em"))
        if generated:
            timestamps.append(generated)
        summary = snapshot.get("resumo") or {}
        rows.append(
            {
                "chave": key,
                "nome": meta.get("nome"),
                "gerado_em": snapshot.get("gerado_em"),
                "fase_atual": snapshot.get("fase_atual") or {},
                "eventos_finalizados": int(summary.get("finalizados") or 0),
                "eventos_pendentes": int(summary.get("pendentes") or 0),
                "modo_coleta": (snapshot.get("coleta") or {}).get("modo"),
            }
        )
    expected = {"copa_do_brasil", "libertadores", "sul_americana"}
    covered = {str(row.get("chave") or "") for row in rows}
    all_valid = covered == expected and all(
        (snapshots.get(key) or {}).get("status") == "ok" for key in expected
    )
    return {
        "todas_consideradas": all_valid,
        "competicoes": rows,
        "referencia_mais_antiga_em": min(timestamps).isoformat() if timestamps else None,
        "referencia_mais_recente_em": max(timestamps).isoformat() if timestamps else None,
        # Campo de compatibilidade mantido para consumidores já publicados.
        "snapshots_atualizados_em": max(timestamps).isoformat() if timestamps else None,
    }


def continental_snapshots_state_hash(snapshots: dict[str, dict[str, Any]]) -> str:
    """Hash apenas do estado esportivo, sem timestamps de coleta/cache."""
    stable: dict[str, Any] = {}
    for key, snapshot in sorted(snapshots.items()):
        stable[key] = {
            "status": snapshot.get("status"),
            "temporada": snapshot.get("temporada"),
            "competicao": snapshot.get("competicao"),
            "fase_atual": snapshot.get("fase_atual"),
            "eventos": snapshot.get("eventos") or [],
        }
    return canonical_hash_payload(stable)


def assess_publication_freshness(
    published: dict[str, Any],
    expected_hash: str,
    state: CurrentState,
    current: Sequence[Match],
    fixtures: Sequence[Fixture],
) -> dict[str, Any]:
    """Compara o AF publicado com o estado esportivo que deveria alimentá-lo.

    O hash é a verificação principal; as verificações redundantes produzem um
    diagnóstico legível e impedem que um arquivo antigo pareça atual apenas por
    conter uma estrutura JSON válida.
    """
    reasons: list[str] = []
    published_hash = str(published.get("hash_entrada") or "")
    base = published.get("base_corrente") or {}
    current_count = len(current)
    remaining_count = len(fixtures)

    if published.get("status") != "ok":
        reasons.append("status publicado diferente de ok")
    if not published_hash:
        reasons.append("AF publicado sem hash_entrada")
    elif published_hash != expected_hash:
        reasons.append("hash_entrada publicado não corresponde ao estado esportivo atual")
    if int(base.get("partidas_concluidas") or -1) != current_count:
        reasons.append(
            "quantidade de partidas concluídas publicada diverge da fonte atual "
            f"({base.get('partidas_concluidas')}/{current_count})"
        )
    if int(base.get("partidas_restantes") or -1) != remaining_count:
        reasons.append(
            "quantidade de partidas restantes publicada diverge do calendário atual "
            f"({base.get('partidas_restantes')}/{remaining_count})"
        )
    if int(base.get("partidas_totais") or -1) != 380:
        reasons.append("base publicada não totaliza 380 partidas")
    if int(published.get("total_previsoes_partidas") or -1) != remaining_count:
        reasons.append("lista publicada de previsões não cobre os jogos restantes atuais")

    concluded_keys = {
        sporting_fixture_key(match.round_no, match.home, match.away) for match in current
    }
    published_remaining_keys = {
        sporting_fixture_key(
            int(item.get("rodada") or 0),
            str(item.get("mandante") or ""),
            str(item.get("visitante") or ""),
        )
        for item in (published.get("partidas_restantes") or [])
    }
    overlap = sorted(concluded_keys & published_remaining_keys)
    if overlap:
        readable = [f"{home} x {away}" for home, away in overlap[:5]]
        reasons.append(
            "partida já concluída ainda consta nas previsões: " + ", ".join(readable)
        )

    published_clubs = {
        str(item.get("clube") or ""): item for item in (published.get("clubes") or [])
    }
    if len(published_clubs) != 20:
        reasons.append("AF publicado não contém 20 clubes únicos")
    for index, team in enumerate(state.teams):
        row = published_clubs.get(team)
        if row is None:
            reasons.append(f"clube ausente no AF publicado: {team}")
            continue
        if int(row.get("pontos_atuais") or 0) != int(state.points[index]):
            reasons.append(f"pontuação atual publicada diverge para {team}")
        if int(row.get("jogos_atuais") or 0) != int(state.played[index]):
            reasons.append(f"quantidade de jogos publicada diverge para {team}")
        probabilities = row.get("probabilidades_pct") or {}
        details = row.get("probabilidades_detalhes") or {}
        decomposition = row.get("decomposicao_chances") or {}
        required_destinations = ("libertadores", "sul_americana", "sem_competicao_continental")
        missing = [field for field in required_destinations if field not in probabilities]
        if missing:
            reasons.append(
                f"publicação continental incompleta para {team}: " + ", ".join(missing)
            )
            continue
        if any(field not in details for field in required_destinations):
            reasons.append(f"detalhamento continental incompleto para {team}")
        if any(field not in decomposition for field in required_destinations):
            reasons.append(f"decomposição continental incompleta para {team}")
        destination_total = sum(float(probabilities[field]) for field in required_destinations)
        if abs(destination_total - 100.0) > 0.000001:
            reasons.append(f"destinos continentais publicados não fecham 100% para {team}")

    return {
        "atualizado": not reasons,
        "estado_pronto": True,
        "hash_esperado": expected_hash,
        "hash_publicado": published_hash,
        "partidas_concluidas_atuais": current_count,
        "partidas_concluidas_publicadas": base.get("partidas_concluidas"),
        "partidas_restantes_atuais": remaining_count,
        "partidas_restantes_publicadas": base.get("partidas_restantes"),
        "motivos": reasons,
    }


def current_publication_freshness() -> dict[str, Any]:
    """Determina se o AF publicado representa exatamente os dados correntes."""
    try:
        config = load_json(CONFIG_PATH)
        audit_models = load_json(AUDIT_MODELS_PATH)
        table = load_json(TABLE_PATH)
        events = load_json(EVENTS_PATH)
        results = load_json(RESULTS_PATH) if RESULTS_PATH.exists() else {"resultados": []}
        calendar = load_json(CALENDAR_PATH)
        state = load_current_state(table)
        allowed_teams = set(state.teams)
        current = load_current_matches(events, allowed_teams, results)
        validate_current_results_against_table(current, state)
        concluded_ids = {str(match.source_id) for match in current}
        concluded_keys = {
            sporting_fixture_key(match.round_no, match.home, match.away) for match in current
        }
        fixtures, _ = load_fixtures(
            calendar, concluded_ids, allowed_teams, concluded_keys=concluded_keys
        )
        if len(current) + len(fixtures) != 380:
            raise CurrentDataNotSynchronized(
                "resultados e calendário atuais não totalizam 380 partidas"
            )
        if season_frozen():
            frozen_meta = verify_season_freeze()
            published = load_json(OUTPUT_PATH)
            return {
                "atualizado": False, "congelado": True, "estado_pronto": True,
                "hash_esperado": published["hash_entrada"], "hash_publicado": published["hash_entrada"],
                "partidas_concluidas_atuais": len(current), "partidas_concluidas_publicadas": 370,
                "partidas_restantes_atuais": len(fixtures), "partidas_restantes_publicadas": 10,
                "forecast_revision": frozen_meta["revision"], "motivos": ["season_2026_frozen"],
            }
        snapshots = load_continental_snapshots()
        brasileirao_hash = build_model_state_hash(
            config, audit_models, state, current, fixtures
        )
        expected_hash = canonical_hash_payload({
            "brasileirao": brasileirao_hash,
            "competicoes": continental_snapshots_state_hash(snapshots),
        })
        if not OUTPUT_PATH.exists():
            return {
                "atualizado": False,
                "estado_pronto": True,
                "hash_esperado": expected_hash,
                "hash_publicado": "",
                "partidas_concluidas_atuais": len(current),
                "partidas_concluidas_publicadas": None,
                "partidas_restantes_atuais": len(fixtures),
                "partidas_restantes_publicadas": None,
                "motivos": ["arquivo de probabilidades ainda não existe"],
            }
        published = load_json(OUTPUT_PATH)
        return assess_publication_freshness(
            published, expected_hash, state, current, fixtures
        )
    except (OSError, ValueError, json.JSONDecodeError, ContinentalDataNotReady) as exc:
        return {
            "atualizado": False,
            "estado_pronto": False,
            "hash_esperado": "",
            "hash_publicado": "",
            "partidas_concluidas_atuais": None,
            "partidas_concluidas_publicadas": None,
            "partidas_restantes_atuais": None,
            "partidas_restantes_publicadas": None,
            "motivos": [str(exc)],
        }


def write_github_outputs(values: dict[str, Any]) -> None:
    """Expõe ao workflow se houve publicação nova ou preservação temporária."""
    output_path = str(os.environ.get("GITHUB_OUTPUT") or "").strip()
    if not output_path:
        return
    with Path(output_path).open("a", encoding="utf-8", newline="\n") as handle:
        for key, value in values.items():
            safe_value = str(value).replace("\r", " ").replace("\n", " ")
            handle.write(f"{key}={safe_value}\n")


def validate_probabilities(teams: Sequence[dict[str, Any]]) -> None:
    if len(teams) != 20 or len({item["clube"] for item in teams}) != 20:
        raise ValueError("resultado probabilístico precisa conter 20 clubes únicos")
    projected_positions = sorted(
        int(item.get("posicao_classificacao_projetada") or 0) for item in teams
    )
    if projected_positions != list(range(1, 21)):
        raise ValueError(
            "classificação projetada precisa conter exatamente uma posição de 1º a 20º"
        )
    if any(
        int(item.get("posicao_projetada") or 0)
        != int(item.get("posicao_classificacao_projetada") or 0)
        for item in teams
    ):
        raise ValueError("campo de compatibilidade da posição projetada está divergente")
    expected_sums = {
        "campeao": 100.0,
        "g4": 400.0,
        "g6": 600.0,
        "libertadores_base": 500.0,
        "sul_americana_base": 600.0,
        "rebaixamento": 400.0,
    }
    for field, expected in expected_sums.items():
        total = sum(float(item["probabilidades_pct"][field]) for item in teams)
        if abs(total - expected) > 0.02:
            raise ValueError(f"soma probabilística inválida em {field}: {total:.6f}, esperado {expected:.1f}")
    for item in teams:
        distribution = item["distribuicao_posicoes_pct"]
        if len(distribution) != 20 or abs(sum(distribution) - 100.0) > 0.02:
            raise ValueError(f"distribuição de posições inválida para {item['clube']}")
        for value in item["probabilidades_pct"].values():
            if not math.isfinite(float(value)) or not 0.0 <= float(value) <= 100.0:
                raise ValueError(f"probabilidade fora do intervalo para {item['clube']}")


def generate(simulations: int | None = None, seed_override: int | None = None) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any], dict[str, Any]]:
    prohibit_generation()
    config = load_json(CONFIG_PATH)
    audit_models = load_json(AUDIT_MODELS_PATH)
    table = load_json(TABLE_PATH)
    events = load_json(EVENTS_PATH)
    results = load_json(RESULTS_PATH) if RESULTS_PATH.exists() else {"resultados": []}
    calendar = load_json(CALENDAR_PATH)
    if str(os.environ.get("AF_EXIGIR_COLETA_CONTINENTAL_ATUAL", "")).lower() == "true":
        readiness = continental_collection_readiness(30)
        if not readiness.get("pronto"):
            raise CurrentDataNotSynchronized(
                "coleta continental ainda não foi confirmada nesta execução: "
                + "; ".join(readiness.get("motivos") or ["motivo não informado"])
            )
    state = load_current_state(table)
    allowed_teams = set(state.teams)
    bolao_participants, bolao_rules = load_bolao_participants(allowed_teams)
    historical = load_historical_matches()
    current = load_current_matches(events, allowed_teams, results)
    integrity = validate_current_results_against_table(current, state)
    concluded_ids = {str(match.source_id) for match in current}
    concluded_keys = {
        sporting_fixture_key(match.round_no, match.home, match.away) for match in current
    }
    fixtures, concluded_in_calendar = load_fixtures(
        calendar, concluded_ids, allowed_teams, concluded_keys=concluded_keys
    )
    if len(current) + len(fixtures) != 380:
        raise ValueError("quantidade de partidas correntes não totaliza 380")

    reference = latest_concluded_datetime(events, current)
    latest_played = max((match.played_on for match in current), default=reference.date())
    as_of = max(reference.date(), latest_played) + timedelta(days=1)
    map_config = extract_map_config(audit_models)

    execution = config.get("execucao_2") or {}
    configured_prior = float(execution.get("desvio_prior", map_config.prior_sd))
    configured_half_life = execution.get("meia_vida_dias", map_config.half_life_days)
    configured_half_life = None if configured_half_life is None else float(configured_half_life)
    if abs(configured_prior - map_config.prior_sd) > 1e-12 or configured_half_life != map_config.half_life_days:
        raise ValueError(
            "configuração da Execução 2 diverge dos hiperparâmetros selecionados no backtesting"
        )
    model = fit_poisson_map([*historical, *current], as_of, map_config)

    simulations_final = int(simulations or execution.get("simulacoes_monte_carlo") or 2_000_000)
    seed = int(seed_override if seed_override is not None else execution.get("semente") or 20260717)
    rho_production = float(execution.get("rho_dixon_coles_producao") or 0.0)
    rho_sensitivity = float(execution.get("rho_dixon_coles_sensibilidade") or 0.08)
    execution_4 = config.get("execucao_4") or {}
    trend_settings = execution_4.get("tendencia_recente") or {}
    recent_trends = calculate_recent_trends(current, model, state.teams, trend_settings)
    forecasts = build_forecasts(
        fixtures,
        model,
        rho_production,
        recent_trends=recent_trends,
        max_fixture_adjustment_pct=float(trend_settings.get("limite_ajuste_taxa_partida_pct") or 10.0),
    )
    execution_25 = config.get("execucao_2_5") or {}
    display_threshold = float(execution_25.get("limiar_exibicao_percentual", 0.001))
    projection_settings = execution_4.get("projecoes_exibicao") or {}
    raw_position_percentiles = projection_settings.get("faixa_posicao_percentis") or [10, 90]
    position_percentiles = (int(raw_position_percentiles[0]), int(raw_position_percentiles[1]))
    simulation = run_monte_carlo(
        state,
        forecasts,
        simulations_final,
        seed,
        rho_production,
        return_samples=True,
        bolao_participants=bolao_participants,
        bolao_rules=bolao_rules,
        display_threshold_pct=display_threshold,
        position_interval_percentiles=position_percentiles,
    )
    league_order = simulation.pop("_league_order")
    league_points = simulation.pop("_league_points")
    point_objectives = simulation.pop("_point_objectives")
    bolao = simulation.pop("_bolao")
    try:
        continental_snapshots = load_continental_snapshots()
        continental = integrate_continental_probabilities(
            continental_snapshots,
            model,
            league_order,
            state.teams,
            simulations_final,
            seed,
            execution_25,
            league_points=league_points,
        )
    except ContinentalDataNotReady as exc:
        raise CurrentDataNotSynchronized(f"AF-Previsão Continental aguardando dados: {exc}") from exc

    input_hash = build_model_state_hash(config, audit_models, state, current, fixtures)
    continental_hash = continental_snapshots_state_hash(continental_snapshots)
    continental_coverage = continental_snapshots_coverage(continental_snapshots)
    input_hash = canonical_hash_payload({"brasileirao": input_hash, "competicoes": continental_hash})
    generated_at = reference.replace(microsecond=0).isoformat()
    calculated_at = datetime.now(BRT).replace(microsecond=0).isoformat()
    model_version = str(config.get("versao_modelo") or "AF-Previsão 1.0")

    points_thresholds = build_points_thresholds(
        point_objectives,
        continental["pontuacao_objetivos"],
        simulations_final,
        generated_at,
        model_version,
        input_hash,
    )
    del league_points
    max_half_delta = float(simulation["convergencia"]["maior_diferenca_entre_metades_pontos_percentuais"])
    if max_half_delta > 1.0:
        raise ValueError(
            f"Monte Carlo sem convergência suficiente: diferença entre metades de {max_half_delta:.4f} p.p."
        )
    teams = simulation["clubes"]
    validate_probabilities(teams)
    continental_by_team = continental["clubes"]
    for item in teams:
        trend = recent_trends[item["clube"]]
        item["tendencia_recente"] = {
            "metodo": "EWMA sem sazonalidade",
            "jogos_considerados": trend.matches_used,
            "ajuste_ataque_pct": trend.attack_adjustment_pct,
            "ajuste_defesa_pct": trend.defence_adjustment_pct,
            "ajuste_forca_pct": trend.strength_adjustment_pct,
            "classificacao": trend.label,
            "peso_no_modelo": float(trend_settings.get("peso_no_modelo") or 0.08),
        }
        integrated = continental_by_team[item["clube"]]
        item["probabilidades_pct"]["libertadores"] = integrated["libertadores"]["total"]["percentual_estimado"]
        item["probabilidades_pct"]["sul_americana"] = integrated["sul_americana"]["total"]["percentual_estimado"]
        item["probabilidades_pct"]["sem_competicao_continental"] = integrated["sem_competicao_continental"]["total"]["percentual_estimado"]
        item["probabilidades_detalhes"]["libertadores"] = integrated["libertadores"]["total"]
        item["probabilidades_detalhes"]["sul_americana"] = integrated["sul_americana"]["total"]
        item["probabilidades_detalhes"]["sem_competicao_continental"] = integrated["sem_competicao_continental"]["total"]
        item["decomposicao_chances"] = {
            "libertadores": integrated["libertadores"],
            "sul_americana": integrated["sul_americana"],
            "sem_competicao_continental": integrated["sem_competicao_continental"],
        }
    structural_final = structural_status(state, forecasts)
    apply_continental_mathematical_certainty(
        teams, structural_final, execution_25
    )
    for item in teams:
        title_proof = structural_final[item["clube"]]["campeao"]
        detail = item["probabilidades_detalhes"]["campeao"]
        empirical = float(item["probabilidades_pct"]["campeao"])
        if title_proof["certo"] is True:
            if empirical != 100.0 or int(detail["ocorrencias"]) != int(detail["simulacoes"]):
                raise ValueError(f"Prova de título contradiz Monte Carlo: {item['clube']}")
            item["situacao_matematica"] = {
                **item.get("situacao_matematica", {}),
                "titulo": "campeao_confirmado",
                "fundamento_titulo": title_proof["motivo_certeza"],
            }
        elif title_proof["possivel"] is False and empirical != 0.0:
            raise ValueError(f"Eliminação matemática contradiz Monte Carlo: {item['clube']}")

    # Prova de destino: G6 matemático + repasse mínimo CBF assegurado.
    # O output percentual e as ocorrências da simulação permanecem intocados.
    def _certify_g6_detail(detail, certain, reason):
        detail["exibicao"] = "100%" if certain else "0%"
        detail["possivel_estruturalmente"] = certain
        detail["impossivel_estruturalmente"] = not certain
        detail["certeza_estrutural"] = certain
        detail["motivo_certeza"] = reason if certain else None
        detail["motivo_impossibilidade"] = None if certain else reason
        detail["limite_superior_95_regra_dos_tres_pct"] = None

    certified_g6 = apply_g6_continental_certainty(
        teams, structural_final,
        load_json(ROOT / "dados-br" / "competicoes-af-previsao" / "copa-do-brasil.json"),
        _certify_g6_detail,
    )
    if certified_g6:
        print("HOTFIX R35-R1 — classificados matematicamente pelo G6:",
              ", ".join(certified_g6))
    certified_g7 = apply_g7_continental_certainty(
        teams, structural_final, continental_snapshots["copa_do_brasil"],
        continental_snapshots["libertadores"], _certify_g6_detail,
    )
    if certified_g7:
        print("CF-R2 G7 matemático:", ", ".join(certified_g7))
    excluded_cup = certify_cup_finalist_exclusion(
        teams, load_json(ROOT / "dados-br" / "competicoes-af-previsao" / "copa-do-brasil.json"), execution_25
    )
    if excluded_cup:
        print("R37 — Sul-Americana matematicamente impossível para finalistas:", ", ".join(excluded_cup))
    total_sul_integrada = sum(item["probabilidades_pct"]["sul_americana"] for item in teams)
    if abs(total_sul_integrada - 600.0) > 0.02:
        raise ValueError(f"soma integrada da Sul-Americana inválida: {total_sul_integrada:.6f}")
    for item in teams:
        for field in ("libertadores", "sul_americana", "sem_competicao_continental"):
            value = float(item["probabilidades_pct"][field])
            if not math.isfinite(value) or not 0.0 <= value <= 100.0:
                raise ValueError(f"probabilidade integrada inválida para {item['clube']}: {field}")
        destinos = sum(
            float(item["probabilidades_pct"][field])
            for field in ("libertadores", "sul_americana", "sem_competicao_continental")
        )
        if abs(destinos - 100.0) > 0.000001:
            raise ValueError(f"destinos continentais não fecham 100% para {item['clube']}: {destinos:.6f}")

    bolao["gerado_em"] = generated_at
    bolao["versao_modelo"] = model_version
    bolao["hash_entrada"] = input_hash
    methodology = {
        "arquitetura": "Poisson log-linear ajustado por MAP com priors gaussianos e partial pooling",
        "modelo_de_gols": "Poisson duplo com parâmetros de ataque, defesa e vantagem de mando",
        "regularizacao": "aproximação bayesiana MAP; clubes com menos evidência regridem à média",
        "tendencia_recente": {
            "metodo": "EWMA de resíduos de gols sem componente sazonal",
            "janela_jogos": int(trend_settings.get("janela_jogos") or 12),
            "peso_no_modelo": float(trend_settings.get("peso_no_modelo") or 0.08),
            "limite_ajuste_taxa_partida_pct": float(trend_settings.get("limite_ajuste_taxa_partida_pct") or 10.0),
            "regra": "ajuste marginal e limitado; não substitui a força acumulada nem a simulação da tabela restante",
        },
        "decaimento_temporal_meia_vida_dias": map_config.half_life_days,
        "desvio_prior": map_config.prior_sd,
        "dixon_coles": {
            "implementado": True,
            "rho_producao": rho_production,
            "regra": "ativação condicionada a ganho fora da amostra; atualmente mantido como sensibilidade",
        },
        "monte_carlo": simulations_final,
        "criterios_ordenacao": [
            "pontos",
            "vitórias",
            "saldo de gols",
            "gols pró",
            "desempate residual pseudoaleatório reproduzível quando os quatro critérios permanecem iguais",
        ],
        "zonas_base": {
            "campeao": "1º lugar",
            "g4": "1º ao 4º",
            "g6": "1º ao 6º",
            "libertadores_base": "1º ao 5º (quatro vagas diretas e uma preliminar)",
            "sul_americana_base": "6º ao 11º antes dos repasses",
            "libertadores": "chance consolidada por Brasileirão, Copa do Brasil, Libertadores, Sul-Americana e repasses",
            "sul_americana": "seis vagas alocadas após a definição de todos os classificados à Libertadores",
            "rebaixamento": "17º ao 20º",
            "posicao_projetada": "posição única na classificação projetada, ordenada pela pontuação final média sem arredondamento; empates seguem vitórias, saldo, gols pró, posição média simulada e nome do clube",
            "posicao_projetada_media": "média marginal das posições simuladas, preservada separadamente para auditoria e leitura da incerteza",
            "faixa_posicao_80": "intervalo entre os percentis 10 e 90 das posições simuladas",
        },
        "projecoes_exibicao": "pontos aparecem como inteiros e cada clube recebe uma posição exclusiva de 1º a 20º na classificação projetada; médias sem arredondamento permanecem no JSON para auditoria",
        "af_score": "auditado como diagnóstico, não aplicado sem backtesting histórico homogêneo",
    }
    probabilities = {
        "schema_version": 2,
        "projeto": "AF-Previsão",
        "versao_modelo": model_version,
        "temporada": 2026,
        "gerado_em": generated_at,
        "referencia_esportiva_em": generated_at,
        "calculado_em": calculated_at,
        "fonte_resultados_calendario": "ESPN",
        "status": "ok",
        "hash_entrada": input_hash,
        "responsavel": config.get("responsavel"),
        "metodologia_resumida": methodology,
        "base_corrente": {
            "partidas_concluidas": len(current),
            "partidas_restantes": len(fixtures),
            "partidas_totais": 380,
            "rodada_maxima_com_resultado": max((match.round_no for match in current), default=0),
        },
        "simulacao": {
            "quantidade": simulations_final,
            "semente": seed,
            **simulation["convergencia"],
        },
        "classificacao_projetada": simulation["classificacao_projetada"],
        "destaques": {
            "maior_chance_titulo": highlight(teams, "campeao"),
            "maior_chance_libertadores": highlight(teams, "libertadores"),
            "maior_chance_sul_americana": highlight(teams, "sul_americana"),
            "maior_risco_rebaixamento": highlight(teams, "rebaixamento"),
        },
        "clubes": teams,
        "integracao_continental": {
            "status": "ok",
            "competicoes": ["Copa do Brasil", "CONMEBOL Libertadores", "CONMEBOL Sudamericana"],
            "decomposicao_exclusiva_por_via": True,
            "limiar_exibicao_percentual": float(execution_25.get("limiar_exibicao_percentual", 0.001)),
            "hash_snapshots": continental_hash,
            "cobertura": continental_coverage,
        },
        "cobertura_dados": {
            "atualizado_em": calculated_at,
            "brasileirao": {
                "fonte": "ESPN",
                "referencia_esportiva_em": generated_at,
                "partidas_concluidas": len(current),
                "partidas_restantes": len(fixtures),
            },
            "copas": continental_coverage,
        },
        "total_previsoes_partidas": len(forecasts),
        "partidas_restantes": serialize_match_forecasts(forecasts),
        "avisos": [
            "Probabilidades não são certezas e mudam quando novos jogos são concluídos.",
            "Libertadores e Sul-Americana são probabilidades consolidadas e incluem os caminhos por copas e repasses regulamentares.",
            "Valores exibidos como <0,001% não significam impossibilidade matemática; indicam evento abaixo da resolução visual escolhida.",
            "O modelo não utiliza cotações de apostas.",
        ],
    }

    strengths = []
    for team in state.teams:
        attack = float(model.get("attack", {}).get(team, 0.0))
        defence = float(model.get("defence", {}).get(team, 0.0))
        strengths.append(
            {
                "clube": team,
                "ataque_log": round(attack, 8),
                "defesa_log": round(defence, 8),
                "multiplicador_ataque": round(math.exp(attack), 8),
                "multiplicador_protecao_defensiva": round(math.exp(defence), 8),
                "tendencia_recente": {
                    "jogos_considerados": recent_trends[team].matches_used,
                    "ajuste_ataque_pct": recent_trends[team].attack_adjustment_pct,
                    "ajuste_defesa_pct": recent_trends[team].defence_adjustment_pct,
                    "ajuste_forca_pct": recent_trends[team].strength_adjustment_pct,
                    "classificacao": recent_trends[team].label,
                },
            }
        )
    dc_audit = dixon_coles_sensitivity(forecasts, rho_sensitivity)
    af_audit = af_score_diagnostic(model, state)
    audit = {
        "schema_version": 2,
        "projeto": "AF-Previsão",
        "versao_modelo": model_version,
        "etapa": "Execução 5 — histórico encadeado e avaliação científica preparada",
        "gerado_em": generated_at,
        "referencia_esportiva_em": generated_at,
        "calculado_em": calculated_at,
        "status": "ok",
        "hash_entrada": input_hash,
        "responsavel": config.get("responsavel"),
        "integridade": {
            "base_historica_partidas": len(historical),
            "temporadas_historicas": sorted({match.season for match in historical}),
            "partidas_2026_concluidas": len(current),
            "partidas_2026_restantes": len(fixtures),
            "partidas_calendario": len(current) + len(fixtures),
            "concluidos_reconhecidos_no_calendario": concluded_in_calendar,
            "comparacao_resultados_tabela": integrity,
        },
        "modelo": {
            "selecionado_execucao_1": "poisson_map_bayesiano",
            "data_ajuste": as_of.isoformat(),
            "desvio_prior": map_config.prior_sd,
            "meia_vida_dias": map_config.half_life_days,
            "intercepto_log": round(float(model["mu"]), 8),
            "vantagem_mando_log": round(float(model["home_adv"]), 8),
            "multiplicador_mando": round(math.exp(float(model["home_adv"])), 8),
            "forcas_clubes": strengths,
        },
        "simulacao": {
            "quantidade": simulations_final,
            "semente": seed,
            "rho_producao": rho_production,
            "convergencia": simulation["convergencia"],
            "desempate_residual": simulation["desempate_residual"],
        },
        "tendencia_recente": {
            "configuracao": trend_settings,
            "maior_ajuste_absoluto_forca_pct": round(max((abs(item.strength_adjustment_pct) for item in recent_trends.values()), default=0.0), 4),
            "maior_ajuste_absoluto_taxa_partida_pct": round(max((max(abs(forecast.trend_home_pct), abs(forecast.trend_away_pct)) for forecast in forecasts), default=0.0), 4),
            "observacao": "Ajuste complementar sem sazonalidade, limitado e separado entre ataque e defesa.",
        },
        "sensibilidade_dixon_coles": dc_audit,
        "diagnostico_af_score": af_audit,
        "integracao_continental": continental["auditoria"],
        "cobertura_dados": {
            "brasileirao": {
                "referencia_esportiva_em": generated_at,
                "partidas_concluidas": len(current),
                "partidas_restantes": len(fixtures),
            },
            "copas": continental_coverage,
        },
        "validacoes": {
            "clubes": len(teams),
            "soma_campeao_pct": round(sum(item["probabilidades_pct"]["campeao"] for item in teams), 6),
            "soma_g4_pct": round(sum(item["probabilidades_pct"]["g4"] for item in teams), 6),
            "soma_g6_pct": round(sum(item["probabilidades_pct"]["g6"] for item in teams), 6),
            "soma_libertadores_consolidada_pct": round(
                sum(item["probabilidades_pct"]["libertadores"] for item in teams), 6
            ),
            "soma_sul_americana_base_pct": round(
                sum(item["probabilidades_pct"]["sul_americana_base"] for item in teams), 6
            ),
            "soma_sul_americana_consolidada_pct": round(
                sum(item["probabilidades_pct"]["sul_americana"] for item in teams), 6
            ),
            "soma_rebaixamento_pct": round(
                sum(item["probabilidades_pct"]["rebaixamento"] for item in teams), 6
            ),
            "todas_distribuicoes_posicao_somam_100": True,
            "sem_nan_ou_infinity": True,
        },
        "limites_conhecidos": [
            "O ajuste é MAP regularizado, não amostragem MCMC da posterior completa.",
            "A incerteza publicada vem dos resultados futuros simulados; a versão atual não amostra incerteza dos parâmetros.",
            "A tendência recente usa placares, não xG, e por isso recebe peso pequeno e limites rígidos para reduzir o efeito de jogos atípicos.",
            "Clubes brasileiros fora da Série A 2026 continuam elegíveis por Copa do Brasil ou títulos continentais; estrangeiros não alteram a alocação brasileira.",
            "O pareamento de fases futuras é inferido da chave ESPN; na Copa do Brasil, sorteios ainda não realizados são simulados.",
            "Confronto direto e cartões não são simulados; empates residuais após pontos, vitórias, saldo e gols pró usam chave reproduzível.",
            "AF-Score não altera a previsão enquanto não houver backtesting histórico comparável.",
        ],
        "arquivos": {
            "probabilidades": "dados-br/probabilidades-brasileirao.json",
            "historico": "dados-br/historico-probabilidades.json",
            "auditoria": "dados-br/auditoria-probabilidades.json",
            "probabilidades_bolao": "dados-br/probabilidades-bolao.json",
        },
    }

    # Reapply title proof on every generation, not as a transient postprocessing step.
    from reconciliar_titulo_matematico import certify as certify_title
    probabilities, title_status = certify_title(probabilities, load_json(TABLE_PATH), load_json(ROOT / "jogos.json"))
    if any(item.get("situacao_matematica", {}).get("titulo") == "campeao_confirmado" for item in teams):
        if title_status != next(item["clube"] for item in teams if item.get("situacao_matematica", {}).get("titulo") == "campeao_confirmado"):
            raise ValueError("CF-R2: selo de título não reconciliado: " + title_status)
    existing_history = load_json(HISTORY_PATH) if HISTORY_PATH.exists() else None
    history = update_history(
        existing_history, generated_at, input_hash, teams, model_version,
        round_reference=max((match.round_no for match in current), default=0),
        simulations=simulations_final,
        current_matches=current,
        max_snapshots=int(execution.get("historico_max_snapshots") or 300),
    )
    return probabilities, audit, history, bolao, points_thresholds


def self_test() -> None:
    # Testes unitários de ordenação, somas e reprodutibilidade em liga sintética de 20 clubes.
    teams = tuple(f"Clube {index:02d}" for index in range(20))
    state = CurrentState(
        teams=teams,
        points=np.zeros(20, dtype=np.int16),
        wins=np.zeros(20, dtype=np.int16),
        draws=np.zeros(20, dtype=np.int16),
        losses=np.zeros(20, dtype=np.int16),
        goals_for=np.zeros(20, dtype=np.int16),
        goals_against=np.zeros(20, dtype=np.int16),
        played=np.zeros(20, dtype=np.int16),
    )
    fixtures: list[Fixture] = []
    for round_no in range(1, 39):
        shift = (round_no - 1) % 19
        for index in range(10):
            home = teams[(index + shift) % 20]
            away = teams[(19 - index + shift) % 20]
            if home == away:
                away = teams[(19 - index + shift + 1) % 20]
            fixtures.append(Fixture(str(round_no * 100 + index), round_no, home, away, None, ""))
    # A construção acima pode repetir pares, mas cada clube precisa totalizar 38 jogos no self-test.
    counts = defaultdict(int)
    for fixture in fixtures:
        counts[fixture.home] += 1
        counts[fixture.away] += 1
    if set(counts.values()) != {38}:
        # Usa calendário circular garantido quando a construção simplificada não satisfizer a trava.
        fixtures = []
        rotation = list(teams)
        first_half: list[list[tuple[str, str]]] = []
        for round_index in range(19):
            games = []
            for index in range(10):
                a = rotation[index]
                b = rotation[-1 - index]
                games.append((a, b) if (round_index + index) % 2 == 0 else (b, a))
            first_half.append(games)
            rotation = [rotation[0], rotation[-1], *rotation[1:-1]]
        event = 1
        for round_index, games in enumerate(first_half, start=1):
            for home, away in games:
                fixtures.append(Fixture(str(event), round_index, home, away, None, ""))
                event += 1
        for round_index, games in enumerate(first_half, start=20):
            for home, away in games:
                fixtures.append(Fixture(str(event), round_index, away, home, None, ""))
                event += 1
    forecasts = [
        MatchForecast(
            fixture=fixture,
            home_rate=1.35 + (0.02 if fixture.home == teams[0] else 0.0),
            away_rate=1.05,
            probabilities=(0.45, 0.28, 0.27),
            modal=(1, 1),
            score_probabilities=((1, 1, 0.12),),
        )
        for fixture in fixtures
    ]
    trend_model = {
        "mu": math.log(1.10),
        "home_adv": math.log(1.20),
        "attack": {team: 0.0 for team in teams},
        "defence": {team: 0.0 for team in teams},
    }
    trend_settings = {
        "janela_jogos": 12,
        "alpha": 0.18,
        "peso_no_modelo": 0.08,
        "minimo_jogos_ativacao": 6,
        "jogos_para_confianca_total": 12,
        "pseudo_contagem_gols": 0.75,
        "limite_residuo_log": 0.8,
        "limite_ajuste_componente_pct": 6.0,
    }
    trend_matches = [
        Match(2026, 9000 + index, index + 1, date(2026, 1, 1) + timedelta(days=index), teams[0], teams[1], 4, 0)
        for index in range(12)
    ]
    recent = calculate_recent_trends(trend_matches, trend_model, teams, trend_settings)
    if recent[teams[0]].strength_adjustment_pct <= 0:
        raise AssertionError("EWMA não reconheceu melhora ofensiva/defensiva sintética")
    if abs(recent[teams[0]].attack_adjustment_pct) > 6.0001 or abs(recent[teams[0]].defence_adjustment_pct) > 6.0001:
        raise AssertionError("ajuste recente ultrapassou a trava por componente")
    short_recent = calculate_recent_trends(trend_matches[:5], trend_model, teams, trend_settings)
    if short_recent[teams[0]].strength_adjustment_pct != 0.0:
        raise AssertionError("tendência não deveria ativar antes do mínimo de jogos")
    adjusted_forecast = build_forecasts(
        [Fixture("trend", 13, teams[0], teams[1], None, "")],
        trend_model,
        0.0,
        recent_trends=recent,
        max_fixture_adjustment_pct=10.0,
    )[0]
    if abs(adjusted_forecast.trend_home_pct) > 10.0001 or abs(adjusted_forecast.trend_away_pct) > 10.0001:
        raise AssertionError("ajuste recente ultrapassou a trava da taxa da partida")

    result_a = run_monte_carlo(state, forecasts, 10_000, 12345, 0.0)
    result_b = run_monte_carlo(state, forecasts, 10_000, 12345, 0.0)
    if json.dumps(result_a, sort_keys=True) != json.dumps(result_b, sort_keys=True):
        raise AssertionError("Monte Carlo não é reproduzível com a mesma semente")
    validate_probabilities(result_a["clubes"])
    if result_a["simulacoes"] != 10_000:
        raise AssertionError("quantidade de simulações incorreta")
    for team_row in result_a["clubes"]:
        if not isinstance(team_row.get("posicao_projetada"), int):
            raise AssertionError("posição projetada precisa ser inteira na publicação")
        if not isinstance((team_row.get("pontos_projetados") or {}).get("media"), int):
            raise AssertionError("pontos projetados precisam ser inteiros na publicação")
        if not isinstance((team_row.get("pontos_projetados") or {}).get("media_estimada"), float):
            raise AssertionError("média bruta de pontos precisa permanecer auditável")
        interval = team_row.get("faixa_posicao_80") or {}
        if not 1 <= int(interval.get("melhor") or 0) <= int(interval.get("pior") or 0) <= 20:
            raise AssertionError("faixa de posição de 80% inválida")
    synthetic_history = update_history(
        None, "2026-07-18T08:00:00-03:00", "hash-teste", result_a["clubes"],
        "AF-Previsão teste", round_reference=19, simulations=10_000, max_snapshots=10,
    )
    repeated_history = update_history(
        synthetic_history, "2026-07-18T09:00:00-03:00", "hash-teste", result_a["clubes"],
        "AF-Previsão teste", round_reference=19, simulations=10_000, max_snapshots=10,
    )
    if synthetic_history["total_snapshots"] != 1 or repeated_history["total_snapshots"] != 1:
        raise AssertionError("histórico criou snapshot artificial sem mudança esportiva")

    completed_r18 = Match(
        season=2026, source_id=9001, round_no=18, played_on=date(2026, 7, 17),
        home=teams[0], away=teams[1], home_goals=1, away_goals=0,
    )
    club_history = update_history(
        None, "2026-07-17T22:00:00-03:00", "entrada-r18", result_a["clubes"],
        "AF-Previsão teste", round_reference=18, simulations=10_000,
        current_matches=[completed_r18], max_snapshots=10,
    )
    same_results_new_execution = update_history(
        club_history, "2026-07-17T22:15:00-03:00", "entrada-tecnica-nova", result_a["clubes"],
        "AF-Previsão teste", round_reference=18, simulations=10_000,
        current_matches=[completed_r18], max_snapshots=10,
    )
    if same_results_new_execution["total_snapshots"] != 1:
        raise AssertionError("nova execução sem resultado novo criou snapshot")
    if (same_results_new_execution.get("estado_publicado") or {}).get("hash_entrada") != "entrada-tecnica-nova":
        raise AssertionError("histórico não registrou a publicação corrente fora da cadeia")

    completed_delayed_r4 = Match(
        season=2026, source_id=9002, round_no=4, played_on=date(2026, 7, 21),
        home=teams[0], away=teams[2], home_goals=2, away_goals=2,
    )
    result_after_delayed = deepcopy(result_a["clubes"])
    result_after_delayed[0]["jogos_atuais"] = int(result_after_delayed[0].get("jogos_atuais") or 0) + 1
    result_after_delayed[0]["pontos_atuais"] = int(result_after_delayed[0].get("pontos_atuais") or 0) + 1
    delayed_history = update_history(
        same_results_new_execution, "2026-07-21T23:00:00-03:00", "entrada-r4", result_after_delayed,
        "AF-Previsão teste", round_reference=18, simulations=10_000,
        current_matches=[completed_r18, completed_delayed_r4], max_snapshots=10,
    )
    if delayed_history["total_snapshots"] != 2:
        raise AssertionError("novo resultado concluído não criou snapshot")
    latest_rows = {row["clube"]: row for row in delayed_history["snapshots"][-1]["clubes"]}
    if latest_rows[teams[0]].get("rodada_referencia_clube") != 4:
        raise AssertionError("jogo atrasado não preservou a rodada real do clube")
    if latest_rows[teams[1]].get("rodada_referencia_clube") != 18:
        raise AssertionError("clube sem nova partida teve sua rodada individual alterada")
    if latest_rows[teams[0]].get("hash_estado_clube") == delayed_history["snapshots"][0]["clubes"][0].get("hash_estado_clube"):
        raise AssertionError("estado individual do clube não mudou após nova partida")

    stale_publication = json.loads(json.dumps(same_results_new_execution))
    stale_publication["estado_publicado"]["hash_entrada"] = "hash-publicacao-antigo"
    snapshot_hashes_before = [
        item.get("hash_snapshot") for item in stale_publication.get("snapshots") or []
    ]
    repaired_publication = reconcile_history_with_published_output(
        {
            "status": "ok",
            "gerado_em": "2026-07-18T09:00:00-03:00",
            "hash_entrada": "entrada-tecnica-nova",
            "versao_modelo": "AF-Previsão teste",
            "simulacao": {"quantidade": 10_000},
        },
        {"status": "ok", "hash_entrada": "entrada-tecnica-nova"},
        stale_publication,
    )
    if (repaired_publication.get("estado_publicado") or {}).get("hash_entrada") != "entrada-tecnica-nova":
        raise AssertionError("reconciliação não corrigiu referência de publicação antiga")
    if repaired_publication["total_snapshots"] != stale_publication["total_snapshots"]:
        raise AssertionError("reconciliação criou snapshot sem resultado novo")
    snapshot_hashes_after = [
        item.get("hash_snapshot") for item in repaired_publication.get("snapshots") or []
    ]
    if snapshot_hashes_after != snapshot_hashes_before:
        raise AssertionError("reconciliação alterou a cadeia histórica sem necessidade")
    try:
        reconcile_history_with_published_output(
            {"status": "ok", "hash_entrada": "A", "simulacao": {"quantidade": 10_000}},
            {"status": "ok", "hash_entrada": "B"},
            stale_publication,
        )
    except ValueError:
        pass
    else:
        raise AssertionError("reconciliação aceitou AF e auditoria com hashes divergentes")

    saved = synthetic_history["snapshots"][0]
    if saved.get("rodada_referencia") != 19 or saved["clubes"][0].get("posicao_projetada") is None:
        raise AssertionError("histórico não guardou rodada e projeção final")
    if len(saved["clubes"][0].get("distribuicao_posicoes_pct") or []) != 20:
        raise AssertionError("histórico não guardou a distribuição completa das posições")
    validate_history_chain(synthetic_history)
    tampered_history = json.loads(json.dumps(synthetic_history))
    tampered_history["snapshots"][0]["clubes"][0]["campeao_pct"] = 99.0
    try:
        update_history(
            tampered_history, "2026-07-18T10:00:00-03:00", "hash-teste-2", result_a["clubes"],
            "AF-Previsão teste", round_reference=20, simulations=10_000, max_snapshots=10,
        )
    except ValueError:
        pass
    else:
        raise AssertionError("alteração retroativa em cadeia publicada não foi bloqueada")
    snapshot_a = {
        "copa_do_brasil": {"status": "ok", "temporada": 2026, "competicao": {"chave": "copa_do_brasil"}, "fase_atual": {}, "eventos": [], "gerado_em": "2026-07-18T00:00:00-03:00"}
    }
    snapshot_b = json.loads(json.dumps(snapshot_a))
    snapshot_b["copa_do_brasil"]["gerado_em"] = "2026-07-18T01:00:00-03:00"
    if continental_snapshots_state_hash(snapshot_a) != continental_snapshots_state_hash(snapshot_b):
        raise AssertionError("timestamp de coleta não pode criar snapshot histórico artificial")
    # O bolão precisa repartir empates de título sem perder ou duplicar probabilidade.
    test_points = np.tile(np.arange(20, 40, dtype=np.int16), (100, 1))
    test_positions = np.tile(np.arange(1, 21, dtype=np.uint8), (100, 1))
    test_participants = [
        {"nome": "A", "coracao": {"time": teams[0], "palpite": 1}, "times": [
            {"time": teams[1], "palpite": 2}, {"time": teams[2], "palpite": 3},
            {"time": teams[3], "palpite": 4}, {"time": teams[4], "palpite": 5},
            {"time": teams[5], "palpite": 6}], "cai": teams[19]},
        {"nome": "B", "coracao": {"time": teams[0], "palpite": 1}, "times": [
            {"time": teams[1], "palpite": 2}, {"time": teams[2], "palpite": 3},
            {"time": teams[3], "palpite": 4}, {"time": teams[4], "palpite": 5},
            {"time": teams[5], "palpite": 6}], "cai": teams[19]},
    ]
    test_bolao = calculate_bolao_probabilities(test_participants, {}, state, test_points, test_positions, 100)
    if abs(sum(item["chance_titulo_pct"] for item in test_bolao["participantes"]) - 100.0) > 1e-9:
        raise AssertionError("chances do bolão não somam 100%")
    if any(abs(item["chance_titulo_pct"] - 50.0) > 1e-9 for item in test_bolao["participantes"]):
        raise AssertionError("empate do bolão não foi dividido igualmente")

    snapshot_b["copa_do_brasil"]["eventos"] = [{"event_id": "novo"}]
    if continental_snapshots_state_hash(snapshot_a) == continental_snapshots_state_hash(snapshot_b):
        raise AssertionError("mudança esportiva precisa alterar o hash continental")

    # IDs distintos da ESPN para o mesmo jogo reagendado não podem criar duas
    # partidas concluídas nem remover um confronto adicional do calendário.
    duplicate_events = {"eventos": [
        {
            "event_id": "90001", "concluido": True, "rodada": 7,
            "data_iso": "2026-03-01T16:00:00-03:00",
            "mandante": "Clube A", "visitante": "Clube B",
            "placar_mandante": 1, "placar_visitante": 0,
        },
        {
            # A rodada mudou no feed após o reagendamento. O mando continua
            # sendo a identidade esportiva da mesma partida.
            "event_id": "90002", "concluido": True, "rodada": 99,
            "data_iso": "2026-03-08T16:00:00-03:00",
            "mandante": "Clube A", "visitante": "Clube B",
            "placar_mandante": 1, "placar_visitante": 0,
        },
    ]}
    deduplicated = load_current_matches(
        duplicate_events, {"Clube A", "Clube B"}, {"resultados": []}
    )
    if len(deduplicated) != 1 or deduplicated[0].source_id != 90002:
        raise AssertionError("reagendamento ESPN não foi deduplicado pela identidade esportiva")
    conflicting_events = json.loads(json.dumps(duplicate_events))
    conflicting_events["eventos"][1]["placar_mandante"] = 2
    try:
        load_current_matches(
            conflicting_events, {"Clube A", "Clube B"}, {"resultados": []}
        )
    except ValueError:
        pass
    else:
        raise AssertionError("duplicata ESPN com placares conflitantes não foi bloqueada")
    total_counts = [0] * 115
    title_counts = [0] * 115
    permanence_counts = [0] * 115
    lib_counts = [0] * 115
    continental_counts = [0] * 115
    for point in range(30, 81):
        total_counts[point] = 100
        title_counts[point] = max(0, min(100, (point - 60) * 5))
        lib_counts[point] = max(0, min(100, (point - 45) * 4))
        continental_counts[point] = max(0, min(100, (point - 35) * 4))
        permanence_counts[point] = max(0, min(100, (point - 30) * 5))
    threshold_test = build_points_thresholds(
        {"total": total_counts, "titulo": title_counts, "permanencia": permanence_counts},
        {"libertadores": lib_counts, "sul_americana_ou_melhor": continental_counts},
        100, "2026-07-20T00:00:00-03:00", "teste", "hash-teste",
    )
    assert threshold_test["auditoria"]["curvas_monotonicas"] is True
    for key in ("titulo", "libertadores", "sul_americana_ou_melhor", "permanencia"):
        cuts = [row[key] for row in threshold_test["niveis"] if row[key] is not None]
        assert cuts == sorted(cuts), (key, cuts)

    coverage_test = continental_snapshots_coverage({
        "copa_do_brasil": {
            "status": "ok",
            "gerado_em": "2026-08-05T00:10:00-03:00",
            "competicao": {"nome": "Copa do Brasil"},
            "fase_atual": {"nome": "Quartas de final"},
            "resumo": {"finalizados": 10, "pendentes": 6},
            "coleta": {"modo": "incremental"},
        },
        "libertadores": {
            "status": "ok",
            "gerado_em": "2026-08-05T00:11:00-03:00",
            "competicao": {"nome": "CONMEBOL Libertadores"},
            "fase_atual": {}, "resumo": {}, "coleta": {"modo": "incremental"},
        },
        "sul_americana": {
            "status": "ok",
            "gerado_em": "2026-08-05T00:12:00-03:00",
            "competicao": {"nome": "CONMEBOL Sudamericana"},
            "fase_atual": {}, "resumo": {}, "coleta": {"modo": "incremental"},
        },
    })
    assert coverage_test["todas_consideradas"] is True
    assert coverage_test["referencia_mais_antiga_em"] == "2026-08-05T00:10:00-03:00"
    assert coverage_test["referencia_mais_recente_em"] == "2026-08-05T00:12:00-03:00"
    assert coverage_test["snapshots_atualizados_em"] == "2026-08-05T00:12:00-03:00"
    print("Self-test AF-Previsão Execução 5: OK")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--simulacoes", type=int, default=None, help="substitui a quantidade configurada")
    parser.add_argument("--semente", type=int, default=None, help="substitui a semente configurada")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument(
        "--sincronizar-historico-publicado",
        action="store_true",
        help="reconcilia o histórico com o AF já publicado, sem executar simulações",
    )
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if season_frozen():
        verify_season_freeze()
        write_github_outputs({"af_updated":"false","af_pending":"false","af_reason":"season_2026_frozen"})
        print("SC-R1: forecast frozen; no generation or history mutation")
        return 0
    if args.sincronizar_historico_publicado:
        synchronize_history_publication_metadata()
        return 0
    try:
        probabilities, audit, history, bolao, points_thresholds = generate(args.simulacoes, args.semente)
    except CurrentDataNotSynchronized as exc:
        previous_files = (OUTPUT_PATH, AUDIT_PATH, HISTORY_PATH, BOLAO_OUTPUT_PATH, POINT_THRESHOLDS_OUTPUT_PATH)
        previous_valid = all(path.exists() for path in previous_files)
        if previous_valid:
            try:
                previous_output = load_json(OUTPUT_PATH)
                previous_audit = load_json(AUDIT_PATH)
                previous_history = load_json(HISTORY_PATH)
                previous_bolao = load_json(BOLAO_OUTPUT_PATH)
                previous_points_thresholds = load_json(POINT_THRESHOLDS_OUTPUT_PATH)
                previous_valid = (
                    previous_output.get("status") == "ok"
                    and previous_audit.get("status") == "ok"
                    and bool(previous_history.get("snapshots"))
                    and previous_output.get("hash_entrada") == previous_audit.get("hash_entrada")
                    and previous_bolao.get("status") == "ok"
                    and previous_points_thresholds.get("status") == "ok"
                )
            except (OSError, ValueError, json.JSONDecodeError):
                previous_valid = False
        if not previous_valid:
            raise
        # Preserva probabilidades e auditoria anteriores e reconcilia, de forma
        # leve, o ponteiro estado_publicado do histórico com esses arquivos.
        synchronize_history_publication_metadata()
        print(
            "::warning title=AF-Previsão aguardando sincronização da ESPN::"
            f"{exc}. Probabilidades e auditoria anteriores foram preservadas; "
            "o histórico foi apenas encadeado, sem criar novo estado esportivo."
        )
        write_github_outputs({
            "af_updated": "false",
            "af_pending": "true",
            "af_reason": str(exc),
        })
        return 0
    write_json(OUTPUT_PATH, probabilities)
    write_json(AUDIT_PATH, audit)
    write_json(HISTORY_PATH, history)
    write_json(BOLAO_OUTPUT_PATH, bolao)
    write_json(POINT_THRESHOLDS_OUTPUT_PATH, points_thresholds)
    freshness = current_publication_freshness()
    if not freshness.get("atualizado"):
        reasons = "; ".join(freshness.get("motivos") or ["motivo não informado"])
        raise RuntimeError(
            "a nova publicação do AF não representa integralmente o estado atual: " + reasons
        )
    write_github_outputs({
        "af_updated": "true",
        "af_pending": "false",
        "af_reason": "ok",
        "af_hash": probabilities.get("hash_entrada") or "",
    })
    print(
        "AF-Previsão gerado: "
        f"{probabilities['base_corrente']['partidas_concluidas']} concluídos, "
        f"{probabilities['base_corrente']['partidas_restantes']} restantes, "
        f"{probabilities['simulacao']['quantidade']:,} simulações."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
