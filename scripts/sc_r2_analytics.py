#!/usr/bin/env python3
"""SC-R2 stage A: offline factual cuts and scientific audit, never a forecast writer."""
from __future__ import annotations

import argparse
import json
import math
import subprocess
from functools import lru_cache
from collections import Counter, defaultdict
from pathlib import Path

from af_season_freeze import ROOT, read, key, inspect, factual_revision, standings_projection
from gerar_resultados_af_e3 import project, parse_time, digest, OUTCOMES
from gerar_acuracia_placares_e4 import evaluate, metrics, wilson95

E1 = "dados-br/auditoria-historica-placares-af-2026.json"
E3 = "dados-br/resultados-af-placares-2026.json"


def result(h, a):
    return "mandante" if h > a else "visitante" if h < a else "empate"


def losses(p, observed):
    # Same convention as legacy AF: sum of three squared errors / 3.
    if observed not in OUTCOMES or set(p) != set(OUTCOMES):
        raise ValueError("Unknown outcome")
    if any(not math.isfinite(x) or x < 0 or x > 1 for x in p.values()) or abs(sum(p.values()) - 1) > 1e-9:
        raise ValueError("Invalid probability vector")
    return (sum((p[k] - int(k == observed)) ** 2 for k in OUTCOMES) / 3,
            -math.log(max(1e-15, p[observed])))


def probability_vector(game):
    raw = game["probabilidades_ved_pct"]
    if set(raw) != set(OUTCOMES) or any(not math.isfinite(x) or not 0 <= x <= 100 for x in raw.values()):
        raise ValueError("Invalid documented V/E/D")
    total = sum(raw.values())
    if abs(total - 100) > .05:
        raise ValueError("Documented V/E/D does not sum to 100")
    # Correct only decimal rounding, never reconstruct a missing probability.
    return {k: raw[k] / total for k in OUTCOMES}


def prior_reference(finals, cutoff):
    """Laplace-smoothed observed home/draw/away frequencies; strictly prior FINAL only."""
    counts = Counter()
    for f in finals:
        try:
            finished = parse_time(f.get("finalizado_em"))
        except (ValueError, TypeError):
            continue
        if finished < cutoff:
            counts[result(f["placar_mandante"], f["placar_visitante"])] += 1
    n = sum(counts.values())
    return ({k: (counts[k] + 1) / (n + 3) for k in OUTCOMES}, n) if n >= 20 else (None, n)


def summarize(rows):
    n = len(rows)
    out = metrics(rows)
    out["ved_modal"] = {"acertos": sum(r["acerto_ved_modal"] for r in rows),
                        "amostra": n,
                        "taxa_pct": round(100 * sum(r["acerto_ved_modal"] for r in rows) / n, 2) if n else None}
    out["brier_multiclasse_div3"] = sum(r["brier"] for r in rows) / n if n else None
    out["log_loss"] = sum(r["log_loss"] for r in rows) / n if n else None
    out["probabilidade_zero_observada"] = sum(r["probabilidade_zero_observada"] for r in rows)
    out["calibracao_ved"] = {}
    for outcome in OUTCOMES:
        bins = []
        for lower in range(0, 100, 10):
            upper = lower + 10
            selected = [r for r in rows if lower <= r["p_ved"][outcome] * 100 < upper or (upper == 100 and r["p_ved"][outcome] == 1)]
            m = len(selected)
            if m:
                hits = sum(r["resultado_ved_observado"] == outcome for r in selected)
                bins.append({"faixa_pct": [lower, upper], "amostra": m, "ocorrencias": hits,
                             "previsto_pct": 100 * sum(r["p_ved"][outcome] for r in selected) / m,
                             "observado_pct": 100 * hits / m, "ic95_wilson_pct": wilson95(hits, m),
                             "amostra_reduzida": m < 20})
        if sum(b["amostra"] for b in bins) != n:
            raise ValueError("Incomplete calibration")
        out["calibracao_ved"][outcome] = bins
    out["benchmark_uniforme"] = {"amostra": n, "brier": 2 / 9 if n else None,
                                 "log_loss": math.log(3) if n else None}
    common = [r for r in rows if r["benchmark_brier"] is not None]
    m = len(common)
    out["benchmark_empirico_coorte_comum"] = {
        "amostra": m, "excluidos_sem_20_finais_anteriores": n - m,
        "brier_af": sum(r["brier"] for r in common) / m if m else None,
        "brier_referencia": sum(r["benchmark_brier"] for r in common) / m if m else None,
        "log_loss_af": sum(r["log_loss"] for r in common) / m if m else None,
        "log_loss_referencia": sum(r["benchmark_log_loss"] for r in common) / m if m else None,
    }
    return out


@lru_cache(maxsize=128)
def historical_results(root, cutoff):
    """Only a Git-persisted result snapshot available strictly before model time."""
    args = ["git", "-C", str(root)]
    try:
        commit = subprocess.check_output(args + ["log", "-1", "--format=%H", "--before="+cutoff.isoformat(), "--", "resultados.json"], stderr=subprocess.DEVNULL).decode().strip()
        if not commit:
            return []
        stamp = subprocess.check_output(args + ["show", "-s", "--format=%cI", commit]).decode().strip()
        if parse_time(stamp) >= cutoff:
            return []
        snapshot = json.loads(subprocess.check_output(args + ["show", commit+":resultados.json"]))
        rows = snapshot["resultados"]
        if len({key(x) for x in rows}) != len(rows):
            return []
        return [x for x in rows if x.get("estado") == "post" and type(x.get("placar_mandante")) is int and type(x.get("placar_visitante")) is int]
    except (subprocess.CalledProcessError, ValueError, KeyError, OSError, TypeError):
        return []


def audit(e3, finals, root=None):
    factual = {key(f): f for f in finals}
    if len(factual) != len(finals):
        raise ValueError("Duplicate factual match")
    exclusions = Counter()
    seen = set()
    rows = []
    for game in e3["jogos"]:
        fixture = (game["rodada_auditada"], game["mandante"], game["visitante"])
        if fixture in seen:
            raise ValueError("Duplicate E3 fixture")
        seen.add(fixture)
        f = factual.get(fixture)
        if not f:
            raise ValueError("E3 fixture absent from factual finals")
        if game["placar_final_auditado"] != {"mandante": f["placar_mandante"], "visitante": f["placar_visitante"]}:
            exclusions["divergencia_placar_factual"] += 1
            continue
        if str(f["event_id"]) not in game["event_ids"]:
            exclusions["identidade_evento_nao_conciliada"] += 1
            continue
        if game["situacao"] != "comprovado":
            exclusions[game["situacao"]] += 1
            continue
        r = evaluate(game)
        p = probability_vector(game)
        observed = r["resultado_ved_observado"]
        brier, logloss = losses(p, observed)
        modal = game["placar_previsto"]
        cutoff = parse_time(game["prova"]["gerado_em"])
        if cutoff >= parse_time(game["inicio_factual"]):
            raise ValueError("Post-kickoff evidence")
        # The target fixture is excluded even if its source has an erroneous early FINAL timestamp.
        prior = historical_results(root, cutoff) if root is not None else []
        ref, training_n = prior_reference([x for x in prior if key(x) != fixture], cutoff)
        rb, rl = losses(ref, observed) if ref is not None else (None, None)
        rows.append({**r, "versao_modelo": game["prova"].get("versao_modelo") or "nao_documentada",
                     "p_ved": p, "brier": brier, "log_loss": logloss,
                     "probabilidade_zero_observada": p[observed] == 0,
                     "acerto_ved_modal": result(modal["mandante"], modal["visitante"]) == observed,
                     "benchmark_treino_n": training_n, "benchmark_brier": rb, "benchmark_log_loss": rl})
    exclusions["sem_auditoria_e3_atualizada"] = len(set(factual) - seen)
    if len(rows) + sum(exclusions.values()) != len(finals):
        raise ValueError("Cohort denominator mismatch")
    return rows, dict(exclusions)


def cuts(finals, clubs):
    groups = {name: {c: Counter() for c in clubs} for name in ("geral", "turno", "returno", "mandante", "visitante")}
    for f in finals:
        rnd, home, away = key(f)
        h, a = f["placar_mandante"], f["placar_visitante"]
        for team, gp, gc, venue in ((home, h, a, "mandante"), (away, a, h, "visitante")):
            for split in ("geral", "turno" if rnd <= 19 else "returno", venue):
                x = groups[split][team]
                x.update(jogos=1, gp=gp, gc=gc, sg=gp-gc, vitorias=int(gp>gc), empates=int(gp==gc),
                         derrotas=int(gp<gc), pontos=3*int(gp>gc)+int(gp==gc))
    output = {}
    for split, group in groups.items():
        entries = [{"time": c, **{k: x[k] for k in ("jogos","gp","gc","sg","vitorias","empates","derrotas","pontos")},
                    "aproveitamento_pct": 100*x["pontos"]/(3*x["jogos"]) if x["jogos"] else None}
                   for c,x in group.items()]
        # Display order only; equal primary criteria share the same rank.
        entries.sort(key=lambda x: (-x["pontos"],-x["vitorias"],-x["sg"],-x["gp"],x["time"]))
        last = None
        for i,x in enumerate(entries, 1):
            primary = tuple(x[k] for k in ("pontos","vitorias","sg","gp"))
            if primary != last:
                rank = i
            x["ordem_estatistica"] = rank
            last = primary
        output[split] = entries
    return output


def build(root=ROOT):
    frozen = inspect(root)  # validates all eight protected files and factual/CBF state
    results, table = read(root, "resultados.json"), read(root, "tabela.json")
    finals = results["resultados"]
    raw = (root / E1).read_bytes()
    e3 = read(root, E3)
    if project(json.loads(raw), raw) != e3:
        raise ValueError("E3 not an exact projection of E1")
    rows, exclusions = audit(e3, finals, root)
    by_round = defaultdict(list)
    by_club = defaultdict(list)
    by_version = defaultdict(list)
    for r in rows:
        by_round[r["rodada"]].append(r)
        by_version[r["versao_modelo"]].append(r)
        for c in (r["mandante"], r["visitante"]):
            by_club[c].append(r)
    clubs = sorted(x["time"] for x in table["tabela"])
    coverage_ready = not any(exclusions.get(k, 0) for k in (
        "sem_auditoria_e3_atualizada", "divergencia_placar_factual", "identidade_evento_nao_conciliada",
        "conflito_resultado", "inicio_factual_indisponivel"))
    # This candidate has no publication writer. Even an eligible cohort needs the
    # remaining SC-R2 ranking, provenance, editorial and UI gates.
    return {"schema":1, "season":2026, "state":"PREPARATION_ONLY",
            "publication_authorized":False, "official_closure":frozen["official_closure_certified"],
            "documentary_coverage_ready":coverage_ready, "factual_revision":factual_revision(results,table),
            "forecast_revision":frozen["forecast_revision"], "forecast_sha256":frozen["sha256"],
            "e3_hash":digest(e3), "coverage":{"factual_finals":len(finals), "expected_finals":380,
                "documented_predictions":len(rows), "exclusions":exclusions},
            "methodology":{"brier":"sum((p-y)^2)/3; 0 best", "log_loss":"natural logarithm; floor 1e-15",
                "normalization":"rounding only; sum deviation <= 0.05 percentage points",
                "benchmark":"uniform and Laplace-smoothed frequencies from a Git-persisted prior snapshot and explicit FINAL timestamps strictly before model generation; minimum 20",
                "limitations":"Not a random sample; no inference of missing forecasts, no causal or superiority claim; no exact-score log loss without full distribution",
                "ties":"aggregated V/E/D ties excluded from Top-1 by E4; modal outcome separate; statistical cuts do not replace official tiebreaks"},
            "classification":standings_projection(table), "statistical_cuts":cuts(finals,clubs),
            "metrics":summarize(rows), "by_round":{str(k):summarize(v) for k,v in sorted(by_round.items())},
            "by_club":{c:summarize(by_club[c]) for c in clubs},
            "by_model_version":{k:summarize(v) for k,v in sorted(by_version.items())},
            "matches":rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(json.dumps(build(), ensure_ascii=False, sort_keys=True, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
