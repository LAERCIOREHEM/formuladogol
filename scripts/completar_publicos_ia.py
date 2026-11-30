#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
completar_publicos_ia.py

Camada de resgate para o público presente das partidas do Brasileirão.

Por que existe
--------------
O coletor determinístico (atualizar_publicos_brasileirao.py) depende da matéria
CONSOLIDADA da rodada no ge/Gato Mestre ("Veja os públicos da Nª rodada"), que
só é publicada depois que a rodada inteira termina. Enquanto isso, a reportagem
de CADA jogo já traz a ficha técnica com público e renda poucas horas após o
apito final. Este script cobre exatamente essa janela: usa a API da OpenAI com
web_search para localizar e ler a fonte por partida, e devolve o número.

Princípios (iguais aos do coletor determinístico)
-------------------------------------------------
  * só preenche lacuna; nunca sobrescreve público já existente;
  * público PRESENTE ou TOTAL; pagante nunca vira presente;
  * a URL declarada pelo modelo precisa constar nas fontes que a própria
    ferramenta web efetivamente devolveu/leu; não existe allowlist rígida de domínio;
  * uma única requisição por execução, com teto de chamadas de ferramenta;
  * nenhuma lacuna é abandonada por contagem de tentativas; público e renda
    possuem backoff independente e permanecem elegíveis até resolução documental.

Saídas:
  - dados-br/publicos-complementares.json  (mesmo formato do coletor)
  - dados-br/jogos-detalhes.json           (propagação sem rede)
  - dados-br/estado-publicos-ia.json       (estado por campo, backoff e auditoria)
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

from atualizar_publicos_brasileirao import (  # noqa: E402
    numero_publico,
    numero_renda,
    propagar_publicos_para_detalhes,
)

RESULTADOS = ROOT / "resultados.json"
DETALHES = ROOT / "dados-br" / "jogos-detalhes.json"
COMPLEMENTOS = ROOT / "dados-br" / "publicos-complementares.json"
ESTADO = ROOT / "dados-br" / "estado-publicos-ia.json"
CONFIG_ORQ = ROOT / "dados-br" / "config-orquestrador.json"

FUSO_BRASILIA = timezone(timedelta(hours=-3))
from ai_gateway import OpenAITransportError, post_openai_responses
DIAG_PREFIX = "FDG_DIAGNOSTICO_JSON="
DEFAULT_MODEL = "gpt-5.6-sol"

# Público e renda são ficha técnica, não interpretação editorial. Fontes oficiais,
# imprensa esportiva e imprensa regional são PREFERIDAS, mas não formam uma cerca
# de busca: uma allowlist rígida foi justamente o que impediu o resgate de dados
# já publicados em portais válidos. A proteção real é determinística: a URL precisa
# constar entre as páginas efetivamente retornadas/lidas pelo web_search, o número
# passa por faixa de sanidade e confiança mínima, pagante nunca vira presente e
# nenhum valor existente é sobrescrito.
PREFERRED_WEB_DOMAINS = (
    # oficiais e agências
    "cbf.com.br",
    "ge.globo.com",
    "globoesporte.globo.com",
    "sportv.globo.com",
    "oglobo.globo.com",
    "espn.com.br",
    "uol.com.br",
    "folha.uol.com.br",
    "band.uol.com.br",
    "lance.com.br",
    "gazetaesportiva.com",
    "terra.com.br",
    "r7.com",
    "estadao.com.br",
    "metropoles.com",
    "cnnbrasil.com.br",
    # imprensa regional: costuma publicar a ficha técnica primeiro
    "bahianoticias.com.br",
    "itatiaia.com.br",
    "otempo.com.br",
    "em.com.br",
    "gauchazh.clicrbs.com.br",
    "nsctotal.com.br",
    "diariodonordeste.verdesmares.com.br",
    "opovo.com.br",
    "correiobraziliense.com.br",
    "gp1.com.br",
    "oliberal.com",
    "acritica.com",
    # portais oficiais dos clubes
    "santosfc.com.br",
    "palmeiras.com.br",
    "flamengo.com.br",
    "corinthians.com.br",
    "saopaulofc.net",
    "fluminense.com.br",
    "vasco.com.br",
    "botafogo.com.br",
    "cruzeiro.com.br",
    "atletico.com.br",
    "internacional.com.br",
    "gremio.net",
    "esporteclubebahia.com.br",
    "ecvitoria.com.br",
    "athleticoparanaense.com",
    "coritiba.com.br",
    "chapecoense.com",
    "redbullbragantino.com.br",
    "mirassolfc.com.br",
    "remo.com.br",
)

MIN_CONFIANCA = 0.90

# A busca paga de público/renda roda SOMENTE no Cloudflare Worker (postgame
# fastlane, política v3). Esta camada importa, sem custo, o que o Worker já
# encontrou e grava nos JSONs do repositório pelo mesmo validador de sempre.
# A busca antiga por OpenAI a partir do GitHub só volta com PUBLICOS_IA_GITHUB=on.
WORKER_POSTGAME_URL = os.environ.get("FDG_POSTGAME_URL", "https://push.formuladogol.com.br/v1/postgame").strip()
WORKER_JUSTIFICATIVA = "Importado do Cloudflare postgame fastlane: número com URL verificada pelo web_search do Worker."
MAX_PUBLICO = 250_000
GRACE_HORAS_PADRAO = 0.5
MAX_TENTATIVAS_PADRAO = 0  # compatibilidade CLI; não existe mais esgotamento definitivo
MAX_JOGOS_PADRAO = 10
SEARCH_POLICY_VERSION = 4
TECHNICAL_RETRY_MINUTES = 30
DEFAULT_RETRY_BANDS = ((2, 30), (6, 60), (12, 90), (24, 120), (48, 180), (72, 360), (168, 720), (99999, 720))


class PublicoIAError(RuntimeError):
    pass


# --------------------------------------------------------------------------- #
# utilidades locais
# --------------------------------------------------------------------------- #
def agora_brt() -> datetime:
    return datetime.now(FUSO_BRASILIA).replace(microsecond=0)


def carregar_json(path: Path, padrao: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return json.loads(json.dumps(padrao))


def salvar_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)


def normalizar_url(valor: Any) -> str:
    try:
        parsed = urllib.parse.urlsplit(str(valor or "").strip())
    except ValueError:
        return ""
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return ""
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    caminho = parsed.path.rstrip("/") or "/"
    return f"https://{host}{caminho}"


def dominio_preferido(url: str) -> bool:
    """Sinal informativo; nunca bloqueia uma fonte que o web_search realmente leu."""
    try:
        host = urllib.parse.urlsplit(url).netloc.lower()
    except ValueError:
        return False
    if host.startswith("www."):
        host = host[4:]
    return any(host == d or host.endswith("." + d) for d in PREFERRED_WEB_DOMAINS)


def parse_dt(valor: Any) -> datetime | None:
    texto = str(valor or "").strip()
    if not texto:
        return None
    try:
        dt = datetime.fromisoformat(texto.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=FUSO_BRASILIA)
    return dt.astimezone(FUSO_BRASILIA)


def nome_time(valor: Any) -> str:
    if isinstance(valor, Mapping):
        return str(valor.get("nome") or valor.get("sigla") or "").strip()
    return str(valor or "").strip()


def _retry_bands() -> tuple[tuple[float, int], ...]:
    config = carregar_json(CONFIG_ORQ, {})
    rows = ((config.get("publicos") or {}).get("intervalos_retentativa") if isinstance(config, Mapping) else None) or []
    out: list[tuple[float, int]] = []
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        try:
            out.append((float(row.get("ate_horas")), int(row.get("minutos"))))
        except (TypeError, ValueError):
            continue
    return tuple(out) or DEFAULT_RETRY_BANDS


def retry_minutes(age_hours: float) -> int:
    for limit, minutes in _retry_bands():
        if age_hours <= limit:
            return max(1, int(minutes))
    return 1440


def final_time(raw: Mapping[str, Any], det: Mapping[str, Any] | None) -> datetime | None:
    for value in ((det or {}).get("finalizado_em"), raw.get("finalizado_em")):
        dt = parse_dt(value)
        if dt is not None:
            return dt
    kickoff = parse_dt((det or {}).get("data_iso")) or parse_dt(raw.get("data_iso"))
    return kickoff + timedelta(minutes=115) if kickoff else None


def _legacy_field_state(estado_jogo: Mapping[str, Any], campo: str) -> dict[str, Any]:
    campos = estado_jogo.get("campos") if isinstance(estado_jogo.get("campos"), Mapping) else {}
    current = campos.get(campo) if isinstance(campos.get(campo), Mapping) else None
    if current is not None:
        return dict(current)
    # Migração transparente do schema antigo. O antigo `esgotado=true` NÃO é
    # honrado: ele foi justamente a causa de partidas abandonadas cedo demais.
    last = estado_jogo.get("ultima_tentativa")
    attempts = int(estado_jogo.get("tentativas") or 0)
    return {
        "status": "pending",
        "tentativas": attempts,
        "ultima_tentativa": last or "",
        "proxima_tentativa": "",
    }


def _field_due(estado_jogo: Mapping[str, Any], campo: str, ended: datetime, agora: datetime) -> bool:
    st = _legacy_field_state(estado_jogo, campo)
    if st.get("status") == "resolved":
        return False
    next_at = parse_dt(st.get("proxima_tentativa"))
    if next_at is not None:
        return agora >= next_at
    last = parse_dt(st.get("ultima_tentativa"))
    if last is None:
        return True
    age_hours = max(0.0, (agora - ended).total_seconds() / 3600.0)
    return agora >= last + timedelta(minutes=retry_minutes(age_hours))


# --------------------------------------------------------------------------- #
# seleção das pendências
# --------------------------------------------------------------------------- #
def pendencias(
    *,
    grace_horas: float,
    max_tentativas: int,
    max_jogos: int,
    agora: datetime,
    modo: str = "automatico",
    event_id_alvo: str = "",
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    del max_tentativas  # legado CLI: não existe mais limite definitivo de tentativas.
    resultados = carregar_json(RESULTADOS, {})
    linhas = resultados.get("resultados") if isinstance(resultados, Mapping) else []
    detalhes = carregar_json(DETALHES, {})
    jogos_det = detalhes.get("jogos") if isinstance(detalhes, Mapping) else {}
    comp = carregar_json(COMPLEMENTOS, {})
    jogos_comp = comp.get("jogos") if isinstance(comp, Mapping) else {}
    estado = carregar_json(ESTADO, {})
    tentativas = estado.get("jogos") if isinstance(estado, Mapping) else {}
    if not isinstance(tentativas, dict):
        tentativas = {}

    # Política v4: libera imediatamente estados pendentes criados por uma busca
    # anterior que podia encerrar cedo demais após uma página/snippet desatualizado. Mantemos
    # a contagem histórica, mas zeramos relógios de backoff uma única vez para a busca orientada tentar agora.
    try:
        policy_version = int(estado.get("search_policy_version") or 0)
    except (TypeError, ValueError):
        policy_version = 0
    if policy_version < SEARCH_POLICY_VERSION:
        for event_id, row in list(tentativas.items()):
            if not isinstance(row, Mapping):
                continue
            novo = dict(row)
            campos = novo.get("campos") if isinstance(novo.get("campos"), Mapping) else {}
            novos_campos: dict[str, Any] = {}
            for campo, raw_st in campos.items():
                if not isinstance(raw_st, Mapping):
                    continue
                st = dict(raw_st)
                if st.get("status") != "resolved":
                    st["ultima_tentativa"] = ""
                    st["proxima_tentativa"] = ""
                    st.pop("backoff_minutos", None)
                novos_campos[str(campo)] = st
            novo["campos"] = novos_campos
            novo["proxima_tentativa"] = ""
            tentativas[str(event_id)] = novo
        estado["search_policy_version"] = SEARCH_POLICY_VERSION

    pendentes: list[dict[str, Any]] = []
    for bruto in linhas or []:
        if not isinstance(bruto, Mapping):
            continue
        event_id = str(bruto.get("event_id") or bruto.get("id") or "").strip()
        if not event_id:
            continue
        alvo = str(event_id_alvo or "").strip()
        if alvo and event_id != alvo:
            continue
        det = jogos_det.get(event_id) if isinstance(jogos_det, Mapping) else None
        cmp_ = jogos_comp.get(event_id) if isinstance(jogos_comp, Mapping) else None
        if not isinstance(det, Mapping) or det.get("placar_mandante") is None:
            continue

        tem_publico = (
            numero_publico(det.get("publico")) is not None
            or numero_publico((cmp_ or {}).get("publico")) is not None
        )
        tem_renda = (
            numero_renda(det.get("renda")) is not None
            or numero_renda((cmp_ or {}).get("renda")) is not None
        )
        faltando_real = [campo for campo, presente in (("publico", tem_publico), ("renda", tem_renda)) if not presente]
        if not faltando_real:
            # Limpa resíduos de estados antigos/pendências já resolvidas por outra
            # fonte para que o orquestrador não continue acordando sem necessidade.
            tentativas.pop(event_id, None)
            continue

        # Se um dos campos foi resolvido por outra camada, retire-o do estado
        # pendente mesmo antes desta execução fazer nova busca.
        estado_jogo_mut = tentativas.get(event_id) if isinstance(tentativas.get(event_id), Mapping) else {}
        if isinstance(estado_jogo_mut, Mapping) and isinstance(estado_jogo_mut.get("campos"), Mapping):
            novo_estado_jogo = dict(estado_jogo_mut)
            novos_campos = {
                str(k): dict(v)
                for k, v in estado_jogo_mut.get("campos", {}).items()
                if isinstance(v, Mapping) and str(k) in faltando_real
            }
            novo_estado_jogo["campos"] = novos_campos
            tentativas[event_id] = novo_estado_jogo

        ended = final_time(bruto, det)
        if ended is None:
            continue
        horas = (agora - ended).total_seconds() / 3600.0
        if horas < grace_horas:
            continue

        estado_jogo = tentativas.get(event_id) if isinstance(tentativas.get(event_id), Mapping) else {}
        # Cada campo tem agenda própria. Público resolvido não paralisa renda e
        # nenhuma lacuna é abandonada definitivamente por contagem de tentativas.
        # Uma partida explicitamente solicitada já foi escolhida pelo
        # orquestrador (ou pelo operador). Nesse modo não há competição com o
        # backlog e o backoff global não pode expulsá-la da chamada atual.
        faltando_due = list(faltando_real) if alvo else [campo for campo in faltando_real if _field_due(estado_jogo, campo, ended, agora)]
        if not faltando_due:
            continue

        campos_estado = {campo: _legacy_field_state(estado_jogo, campo) for campo in faltando_due}
        pendentes.append({
            "event_id": event_id,
            "rodada": int(det.get("rodada") or bruto.get("rodada") or 0),
            "data_iso": str(det.get("data_iso") or bruto.get("data_iso") or ""),
            "finalizado_em": ended.isoformat(),
            "mandante": nome_time(det.get("mandante") or bruto.get("mandante")),
            "visitante": nome_time(det.get("visitante") or bruto.get("visitante")),
            "estadio": str(det.get("estadio") or ""),
            "placar": f"{det.get('placar_mandante')}x{det.get('placar_visitante')}",
            "horas_desde_final": round(horas, 1),
            "tentativas_anteriores": max((int(v.get("tentativas") or 0) for v in campos_estado.values()), default=0),
            "faltando": faltando_due,
        })

    # "backlog" é deliberadamente antigo→novo. O modo automático, quando
    # chamado sem event_id, prioriza o jogo mais recente. O modo "partida"
    # contém no máximo o alvo explícito e não compete com nenhum outro jogo.
    reverso = str(modo or "automatico").lower() != "backlog"
    pendentes.sort(
        key=lambda item: (item.get("finalizado_em") or "", item.get("event_id") or ""),
        reverse=reverso,
    )
    estado["schema_version"] = 2
    estado["jogos"] = tentativas
    estado["esgotados"] = []
    limite = 1 if str(event_id_alvo or "").strip() else max(1, int(max_jogos))
    return pendentes[:limite], estado


# --------------------------------------------------------------------------- #
# camada OpenAI
# --------------------------------------------------------------------------- #
def propostas_do_worker(linhas: Sequence[Mapping[str, Any]]) -> tuple[list[dict[str, Any]], set[str]]:
    """Converte linhas do /v1/postgame no formato de proposta aceito por validar()."""
    propostas: list[dict[str, Any]] = []
    fontes: set[str] = set()
    for linha in linhas or []:
        if not isinstance(linha, Mapping):
            continue
        event_id = str(linha.get("event_id") or "").strip()
        fontes_linha = linha.get("public_sources") if isinstance(linha.get("public_sources"), Mapping) else {}
        publico = linha.get("publico")
        renda = linha.get("renda")
        pagantes = linha.get("publico_pagante")
        fonte_pub = str(fontes_linha.get("publico") or "").strip()
        fonte_renda = str(fontes_linha.get("renda") or "").strip()
        tem_publico = numero_publico(publico) is not None and bool(normalizar_url(fonte_pub))
        tem_renda = numero_renda(renda) is not None and bool(normalizar_url(fonte_renda))
        if not event_id or not (tem_publico or tem_renda):
            continue
        for url in (fonte_pub, fonte_renda, str(fontes_linha.get("publico_pagante") or "")):
            alvo = normalizar_url(url)
            if alvo:
                fontes.add(alvo)
        propostas.append({
            "event_id": event_id,
            "encontrado": True,
            "publico": numero_publico(publico) if tem_publico else None,
            "tipo": "presente" if tem_publico else "indefinido",
            "pagantes": numero_publico(pagantes) if tem_publico else None,
            "renda": numero_renda(renda) if tem_renda else None,
            "fonte_url": fonte_pub if tem_publico else "",
            "fonte_url_renda": fonte_renda if tem_renda else "",
            "confianca": 0.95,
            "justificativa": WORKER_JUSTIFICATIVA,
        })
    return propostas, fontes


def buscar_linhas_worker(event_ids: Sequence[str], timeout: int = 20) -> list[dict[str, Any]]:
    ids = [str(e).strip() for e in event_ids if str(e).strip()][:40]
    if not ids or not WORKER_POSTGAME_URL:
        return []
    url = f"{WORKER_POSTGAME_URL}?event_ids={urllib.parse.quote(','.join(ids), safe=',')}"
    req = urllib.request.Request(url, headers={"User-Agent": "FormulaDoGol-Importador/1.0", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        dados = json.loads(resp.read().decode("utf-8"))
    linhas = dados.get("rows") if isinstance(dados, Mapping) else None
    return [dict(x) for x in linhas or [] if isinstance(x, Mapping)]


def schema_resposta() -> dict[str, Any]:
    item = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "event_id": {"type": "string", "minLength": 1, "maxLength": 40},
            "encontrado": {"type": "boolean"},
            "publico": {"anyOf": [{"type": "integer", "minimum": 100, "maximum": MAX_PUBLICO}, {"type": "null"}]},
            "tipo": {"type": "string", "enum": ["presente", "total", "indefinido"]},
            "pagantes": {"anyOf": [{"type": "integer", "minimum": 1, "maximum": MAX_PUBLICO}, {"type": "null"}]},
            "renda": {"anyOf": [{"type": "number", "minimum": 0}, {"type": "null"}]},
            "fonte_url": {"type": "string", "maxLength": 1200},
            "fonte_url_renda": {"type": "string", "maxLength": 1200},
            "confianca": {"type": "number", "minimum": 0, "maximum": 1},
            "justificativa": {"type": "string", "minLength": 3, "maxLength": 400},
        },
        "required": [
            "event_id", "encontrado", "publico", "tipo",
            "pagantes", "renda", "fonte_url", "fonte_url_renda", "confianca", "justificativa",
        ],
    }
    return {
        "type": "object",
        "additionalProperties": False,
        "properties": {"jogos": {"type": "array", "items": item, "maxItems": 20}},
        "required": ["jogos"],
    }


def consultas_obrigatorias(partida: Mapping[str, Any]) -> list[str]:
    mandante = str(partida.get("mandante") or "").strip()
    visitante = str(partida.get("visitante") or "").strip()
    data_iso = str(partida.get("data_iso") or "").strip()
    ano = data_iso[:4] if len(data_iso) >= 4 else "2026"
    confronto = f"{mandante} x {visitante}".strip()
    return [
        f'{mandante} {visitante} público renda',
        f'"{confronto}" público renda {ano}',
        f'"{confronto}" "PÚBLICO" "RENDA"',
        f'"{confronto}" ficha técnica público renda',
        f'site:uol.com.br "{mandante}" "{visitante}" "PÚBLICO" "RENDA" {ano}',
        f'site:bol.uol.com.br "{mandante}" "{visitante}" "PÚBLICO" "RENDA" {ano}',
        f'site:itatiaia.com.br "{mandante}" "{visitante}" "público" "renda" {ano}',
        f'site:metro1.com.br "{mandante}" "{visitante}" "público" "renda" {ano}',
        f'site:gauchazh.clicrbs.com.br "{mandante}" "{visitante}" "PÚBLICO" "RENDA" {ano}',
        f'site:estadao.com.br "{confronto}" público renda',
        f'site:ge.globo.com "{confronto}" público renda',
        f'site:terra.com.br "{confronto}" público renda',
    ]


def montar_payload(pendentes: Sequence[Mapping[str, Any]], model: str, max_tool_calls: int) -> dict[str, Any]:
    instrucao = (
        "Você localiza PÚBLICO e RENDA de partidas do Campeonato Brasileiro Série A já encerradas. "
        "O campo 'faltando' de cada partida diz exatamente o que está em falta: busque TODOS os itens "
        "listados ali, não apenas o primeiro. Público e renda têm o mesmo peso. "
        "Se a primeira página trouxer só um dos dois, faça uma NOVA busca para o outro — a renda costuma "
        "aparecer na ficha técnica sob rótulos como 'Renda', 'Renda bruta' ou 'Borderô', muitas vezes numa "
        "matéria diferente daquela que traz o público. Quando a renda vier de outra página, informe a URL "
        "dela em 'fonte_url_renda'; quando vier da mesma, repita a URL. "
        "Para CADA partida, USE O WEB_SEARCH e execute consultas diferentes antes de concluir que não há dado. "
        "O dossiê traz 'buscas_obrigatorias': faça pelo menos três consultas distintas dessa lista, incluindo "
        "uma consulta literal com PÚBLICO/RENDA e uma consulta site: em grande portal. Não pare na primeira "
        "matéria antiga que diga 'não divulgado': procure versões atualizadas e resultados indexados mais novos. "
        "Um snippet de resultado de busca pode ser usado como evidência quando ele próprio declara de forma "
        "inequívoca o público/renda, identifica a partida correta e a URL correspondente aparece entre as fontes "
        "retornadas pelo web_search; isso é especialmente importante para páginas com paywall/robots. "
        "Priorize CBF, ge, grandes portais esportivos, imprensa regional e páginas oficiais dos clubes, "
        "mas NÃO deixe de usar outra página jornalística válida quando ela for a única que já publicou "
        "a ficha técnica exata. Evite redes sociais, fóruns, casas de aposta e páginas sem autoria/ficha técnica. "
        "Regras inegociáveis: "
        "(1) informe como 'presente' apenas o público presente/total declarado pela fonte; "
        "(2) NUNCA converta público pagante em presente — se a fonte só traz pagantes, preencha 'pagantes' "
        "e deixe 'publico' nulo com tipo 'indefinido'; "
        "(3) fonte_url deve ser a URL exata da página ou resultado indexado que sustenta o número e que conste "
        "entre as fontes retornadas pela busca; "
        "(4) se não encontrar algum número, devolva-o como nulo — não estime, não interpole, não use "
        "capacidade do estádio, preço médio de ingresso nem média histórica; devolver público sem renda "
        "é aceitável, mas só depois de procurar a renda de verdade em mais de uma fonte; "
        "(5) confianca reflete a certeza de que o número pertence àquela partida específica "
        "(confira mandante, visitante, data e placar antes de responder). "
        "Responda exatamente no JSON Schema, uma entrada por event_id recebido."
    )
    partidas = []
    for bruto in pendentes:
        item = dict(bruto)
        item["buscas_obrigatorias"] = consultas_obrigatorias(item)
        partidas.append(item)
    dossie = {
        "competicao": "Campeonato Brasileiro Série A 2026",
        "instrucao_busca": (
            "Procure a ficha técnica da partida (público e renda) em reportagens pós-jogo e também nos "
            "snippets atuais do índice de busca quando a página estiver bloqueada/paywall."
        ),
        "partidas": partidas,
    }
    return {
        "model": model,
        "store": False,
        "reasoning": {"effort": "medium"},
        "input": [
            {"role": "developer", "content": instrucao},
            {"role": "user", "content": "Partidas sem público:\n" + json.dumps(dossie, ensure_ascii=False, separators=(",", ":"))},
        ],
        "max_output_tokens": 4000,
        "text": {
            "format": {
                "type": "json_schema",
                "name": "publicos_brasileirao",
                "strict": True,
                "schema": schema_resposta(),
            }
        },
        "tools": [{
            "type": "web_search",
            "search_context_size": "high",
            "user_location": {
                "type": "approximate",
                "country": "BR",
                "timezone": "America/Sao_Paulo",
            },
        }],
        # Há apenas uma ferramenta disponível; required garante pesquisa real
        # em vez de permitir resposta só com memória do modelo.
        "tool_choice": "required",
        "max_tool_calls": int(max_tool_calls),
        "include": ["web_search_call.action.sources"],
    }


def extrair_texto(resposta: Mapping[str, Any]) -> str:
    partes: list[str] = []
    for item in resposta.get("output") or []:
        if not isinstance(item, Mapping):
            continue
        for bloco in item.get("content") or []:
            if isinstance(bloco, Mapping) and bloco.get("type") == "output_text" and bloco.get("text"):
                partes.append(str(bloco["text"]))
    return "".join(partes)


def coletar_fontes(resposta: Mapping[str, Any]) -> set[str]:
    urls: set[str] = set()
    for item in resposta.get("output") or []:
        if not isinstance(item, Mapping):
            continue
        if item.get("type") == "web_search_call":
            acao = item.get("action") or {}
            if isinstance(acao, Mapping):
                for fonte in acao.get("sources") or []:
                    if isinstance(fonte, Mapping):
                        alvo = normalizar_url(fonte.get("url"))
                        if alvo:
                            urls.add(alvo)
        for bloco in item.get("content") or []:
            if not isinstance(bloco, Mapping):
                continue
            for anotacao in bloco.get("annotations") or []:
                if not isinstance(anotacao, Mapping):
                    continue
                candidato = anotacao.get("url")
                if not candidato and isinstance(anotacao.get("url_citation"), Mapping):
                    candidato = anotacao["url_citation"].get("url")
                alvo = normalizar_url(candidato)
                if alvo:
                    urls.add(alvo)
    return urls


def diagnostico_web(resposta: Mapping[str, Any]) -> dict[str, Any]:
    calls = 0
    source_rows = 0
    queries: list[str] = []
    for item in resposta.get("output") or []:
        if not isinstance(item, Mapping) or item.get("type") != "web_search_call":
            continue
        calls += 1
        action = item.get("action") or {}
        if isinstance(action, Mapping):
            source_rows += sum(1 for row in (action.get("sources") or []) if isinstance(row, Mapping))
            candidatos = []
            if action.get("query"):
                candidatos.append(action.get("query"))
            raw_queries = action.get("queries")
            if isinstance(raw_queries, Sequence) and not isinstance(raw_queries, (str, bytes)):
                candidatos.extend(raw_queries)
            for q in candidatos:
                texto = str(q or "").strip()
                if texto and texto not in queries:
                    queries.append(texto)
    urls = sorted(coletar_fontes(resposta))
    return {
        "web_search_calls": calls,
        "source_rows": source_rows,
        "search_queries": queries[:30],
        "urls": urls[:60],
    }


def emitir_diagnostico(payload: Mapping[str, Any]) -> None:
    print(DIAG_PREFIX + json.dumps(dict(payload), ensure_ascii=False, separators=(",", ":")))


def chamar_openai(payload: Mapping[str, Any], api_key: str, timeout: int = 210) -> dict[str, Any]:
    try:
        resposta = post_openai_responses(
            payload,
            api_key,
            timeout=timeout,
            component="publicos-github-fallback",
            purpose="attendance-search",
        )
    except OpenAITransportError as exc:
        raise PublicoIAError(str(exc)) from exc
    if not isinstance(resposta, dict):
        raise PublicoIAError("OpenAI não devolveu objeto JSON")
    if resposta.get("status") == "incomplete":
        raise PublicoIAError(f"Resposta incompleta: {resposta.get('incomplete_details') or 'sem detalhe'}")
    texto = extrair_texto(resposta)
    if not texto:
        raise PublicoIAError("OpenAI não devolveu output_text")
    try:
        resposta["_parsed"] = json.loads(texto)
    except json.JSONDecodeError as exc:
        raise PublicoIAError("output_text não é JSON válido") from exc
    return resposta


# --------------------------------------------------------------------------- #
# validação determinística
# --------------------------------------------------------------------------- #
def validar(
    propostas: Sequence[Mapping[str, Any]],
    pendentes: Sequence[Mapping[str, Any]],
    fontes_web: set[str],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    por_id = {str(p["event_id"]): p for p in pendentes}
    aceitos: list[dict[str, Any]] = []
    rejeitados: list[dict[str, Any]] = []

    for bruto in propostas or []:
        if not isinstance(bruto, Mapping):
            continue
        item = dict(bruto)
        event_id = str(item.get("event_id") or "")
        motivos: list[str] = []

        if event_id not in por_id:
            rejeitados.append({"event_id": event_id, "motivos": ["event_id fora da lista de pendências"]})
            continue
        if item.get("encontrado") is not True:
            rejeitados.append({"event_id": event_id, "motivos": ["modelo declarou que não encontrou"], "nao_e_erro": True})
            continue

        faltando = set(por_id[event_id].get("faltando") or ["publico", "renda"])
        publico = numero_publico(item.get("publico"))
        renda_bruta = numero_renda(item.get("renda"))
        # Quando só a renda está em falta, exigir público seria descartar a
        # resposta útil e deixar a partida pela metade para sempre.
        if "publico" in faltando:
            if publico is None:
                motivos.append("público ausente ou fora da faixa de sanidade")
            if item.get("tipo") not in {"presente", "total"}:
                motivos.append("tipo não é presente/total")
        elif publico is None and renda_bruta is None:
            motivos.append("nada aproveitável: renda continua ausente")

        try:
            confianca = float(item.get("confianca") or 0)
        except (TypeError, ValueError):
            confianca = 0.0
        if confianca < MIN_CONFIANCA:
            motivos.append(f"confiança {confianca:.2f} abaixo de {MIN_CONFIANCA:.2f}")

        def checar_fonte(url_bruta: Any, rotulo: str) -> str:
            alvo = normalizar_url(url_bruta)
            if not alvo:
                motivos.append(f"{rotulo} inválida")
            elif alvo not in fontes_web:
                motivos.append(f"{rotulo} não consta entre as páginas efetivamente lidas pela busca")
            else:
                return alvo
            return ""

        fonte = checar_fonte(item.get("fonte_url"), "fonte_url") if publico is not None else ""
        if publico is None and "publico" not in faltando:
            # Só a renda estava faltando: a fonte principal não é exigida.
            motivos = [m for m in motivos if not m.startswith("fonte_url")]

        if event_id == '401841336' and 'fogaonet.com/noticias-do-botafogo/botafogo-bahia-30-mil-ingressos-quebrar-recorde-publico-2026' in str(fonte).lower():
            motivos.append('fonte pré-jogo relata público de outro confronto')
        pagantes = numero_publico(item.get("pagantes"))
        if pagantes is not None and publico is not None and pagantes > publico:
            motivos.append("pagantes maior que público presente")
            pagantes = None

        renda = renda_bruta
        fonte_renda = ""
        if renda is not None:
            bruta_renda = item.get("fonte_url_renda") or item.get("fonte_url")
            fonte_renda = checar_fonte(bruta_renda, "fonte_url_renda")
            if not fonte_renda:
                # Renda sem fonte verificável é descartada, mas não invalida o
                # público, que tem fonte própria já checada acima.
                motivos = [m for m in motivos if not m.startswith("fonte_url_renda")]
                renda = None

        if motivos:
            rejeitados.append({"event_id": event_id, "motivos": motivos, "proposta": item})
            continue

        registro: dict[str, Any] = {
            "origem": "openai:web_search",
            "fonte_adicional": "Camada de IA sobre reportagem do jogo",
            "confianca": round(confianca, 3),
        }
        if publico is not None:
            registro["tipo"] = str(item.get("tipo"))
            registro["fonte"] = fonte
            registro["publico_status"] = "divulgado"
            registro["publico"] = publico
        if pagantes is not None:
            registro["pagantes"] = pagantes
            registro["pagantes_status"] = "divulgado"
        if renda is not None:
            registro["renda"] = renda
            registro["renda_status"] = "divulgado"
            registro["fonte_renda"] = fonte_renda or fonte
        if not registro.get("fonte"):
            registro["fonte"] = fonte or fonte_renda
        registro["fonte_preferida"] = bool(dominio_preferido(registro.get("fonte") or registro.get("fonte_renda") or ""))
        aceitos.append({"event_id": event_id, "registro": registro, "justificativa": str(item.get("justificativa") or "")})

    return aceitos, rejeitados


# --------------------------------------------------------------------------- #
# gravação
# --------------------------------------------------------------------------- #
def aplicar(aceitos: Sequence[Mapping[str, Any]]) -> int:
    if not aceitos:
        return 0
    comp = carregar_json(COMPLEMENTOS, {"jogos": {}})
    jogos = comp.get("jogos") if isinstance(comp.get("jogos"), dict) else {}
    gravados = 0
    for item in aceitos:
        event_id = str(item["event_id"])
        atual = dict(jogos.get(event_id) or {}) if isinstance(jogos.get(event_id), Mapping) else {}
        novo_reg = dict(item["registro"])
        # Complementa campo a campo: jamais sobrescreve um valor já existente,
        # mas preenche o que falta. É o que permite a renda chegar depois do
        # público, numa execução seguinte, sem apagar nada.
        mudou = False
        for chave, valor in novo_reg.items():
            if chave in {"publico", "renda", "pagantes"}:
                if atual.get(chave) not in (None, "", 0):
                    continue
            elif atual.get(chave) not in (None, ""):
                if chave not in {"confianca", "origem", "fonte_adicional"}:
                    continue
            atual[chave] = valor
            mudou = True
        if mudou:
            jogos[event_id] = atual
            gravados += 1
    if not gravados:
        return 0
    comp["jogos"] = jogos
    comp["atualizado_em"] = agora_brt().isoformat()
    salvar_json(COMPLEMENTOS, comp)

    detalhes = carregar_json(DETALHES, {})
    novo, alteracoes, _ = propagar_publicos_para_detalhes(detalhes, comp)
    if alteracoes:
        salvar_json(DETALHES, novo)
    return gravados


def atualizar_estado(
    estado: dict[str, Any],
    pendentes: Sequence[Mapping[str, Any]],
    aceitos: Sequence[Mapping[str, Any]],
    rejeitados: Sequence[Mapping[str, Any]],
    max_tentativas: int,
    erro: str,
    agora: datetime,
) -> dict[str, Any]:
    del max_tentativas  # mantido apenas para compatibilidade com chamadas antigas.
    jogos_antigos = estado.get("jogos") if isinstance(estado.get("jogos"), dict) else {}
    jogos: dict[str, Any] = {str(k): dict(v) for k, v in jogos_antigos.items() if isinstance(v, Mapping)}
    aceitos_por_id = {str(a.get("event_id") or ""): a for a in aceitos if isinstance(a, Mapping)}

    for p in pendentes:
        event_id = str(p["event_id"])
        anterior = jogos.get(event_id) if isinstance(jogos.get(event_id), Mapping) else {}
        campos_antigos = anterior.get("campos") if isinstance(anterior.get("campos"), Mapping) else {}
        campos: dict[str, Any] = {str(k): dict(v) for k, v in campos_antigos.items() if isinstance(v, Mapping)}
        accepted = aceitos_por_id.get(event_id) or {}
        registro = accepted.get("registro") if isinstance(accepted.get("registro"), Mapping) else {}
        ended = parse_dt(p.get("finalizado_em")) or agora
        age_hours = max(0.0, (agora - ended).total_seconds() / 3600.0)
        interval = retry_minutes(age_hours)

        for campo in p.get("faltando") or []:
            previo = _legacy_field_state(anterior, str(campo))
            attempts = int(previo.get("tentativas") or 0) + 1
            resolvido = (
                (campo == "publico" and numero_publico(registro.get("publico")) is not None)
                or (campo == "renda" and numero_renda(registro.get("renda")) is not None)
            )
            if resolvido:
                campos[str(campo)] = {
                    "status": "resolved",
                    "tentativas": attempts,
                    "ultima_tentativa": agora.isoformat(),
                    "resolvido_em": agora.isoformat(),
                    "proxima_tentativa": "",
                }
            else:
                campos[str(campo)] = {
                    "status": "pending",
                    "tentativas": attempts,
                    "ultima_tentativa": agora.isoformat(),
                    "proxima_tentativa": (agora + timedelta(minutes=interval)).isoformat(),
                    "backoff_minutos": interval,
                }

        pending_times = [
            parse_dt(v.get("proxima_tentativa"))
            for v in campos.values()
            if isinstance(v, Mapping) and v.get("status") == "pending"
        ]
        pending_times = [dt for dt in pending_times if dt is not None]
        jogos[event_id] = {
            "schema_version": 2,
            "rodada": p.get("rodada"),
            "partida": f"{p.get('mandante')} x {p.get('visitante')}",
            "campos": campos,
            "esgotado": False,
            "proxima_tentativa": min(pending_times).isoformat() if pending_times else "",
        }

    estado["schema_version"] = 2
    estado["search_policy_version"] = SEARCH_POLICY_VERSION
    estado["_comentario"] = (
        "Estado por campo da camada IA de público/renda. Não há esgotamento definitivo: "
        "lacunas permanecem em backoff até serem resolvidas documentalmente."
    )
    estado["jogos"] = jogos
    estado["gerado_em"] = agora.isoformat()
    estado["ultima_execucao"] = {
        "pendentes_avaliados": len(pendentes),
        "aceitos": len(aceitos),
        "rejeitados": len([r for r in rejeitados if not r.get("nao_e_erro")]),
        "nao_encontrados": len([r for r in rejeitados if r.get("nao_e_erro")]),
        "erro": erro,
        "rejeicoes_detalhadas": [
            {
                "event_id": str(r.get("event_id") or ""),
                "motivos": [str(m)[:240] for m in (r.get("motivos") or [])][:6],
                "nao_e_erro": bool(r.get("nao_e_erro")),
            }
            for r in rejeitados[:20]
        ],
    }
    # Compatibilidade de leitura para versões antigas do orquestrador. A lista
    # permanece vazia por definição no schema v2.
    estado["esgotados"] = []
    return estado


def atualizar_estado_erro_tecnico(
    estado: dict[str, Any],
    pendentes: Sequence[Mapping[str, Any]],
    erro: str,
    agora: datetime,
) -> dict[str, Any]:
    """Erro de API/rede não conta como tentativa documental da partida."""
    jogos_antigos = estado.get("jogos") if isinstance(estado.get("jogos"), dict) else {}
    jogos: dict[str, Any] = {str(k): dict(v) for k, v in jogos_antigos.items() if isinstance(v, Mapping)}
    proxima = agora + timedelta(minutes=TECHNICAL_RETRY_MINUTES)
    for p in pendentes:
        event_id = str(p.get("event_id") or "")
        if not event_id:
            continue
        anterior = jogos.get(event_id) if isinstance(jogos.get(event_id), Mapping) else {}
        campos_antigos = anterior.get("campos") if isinstance(anterior.get("campos"), Mapping) else {}
        campos: dict[str, Any] = {str(k): dict(v) for k, v in campos_antigos.items() if isinstance(v, Mapping)}
        for campo in p.get("faltando") or []:
            st = _legacy_field_state(anterior, str(campo))
            st["status"] = "pending"
            st["proxima_tentativa"] = proxima.isoformat()
            st["backoff_minutos"] = TECHNICAL_RETRY_MINUTES
            st["ultima_falha_tecnica"] = agora.isoformat()
            st["falhas_tecnicas"] = int(st.get("falhas_tecnicas") or 0) + 1
            # Não alteramos tentativas/ultima_tentativa: não houve pesquisa documental válida.
            campos[str(campo)] = st
        jogos[event_id] = {
            "schema_version": 2,
            "rodada": p.get("rodada"),
            "partida": f"{p.get('mandante')} x {p.get('visitante')}",
            "campos": campos,
            "esgotado": False,
            "proxima_tentativa": proxima.isoformat(),
        }
    estado["schema_version"] = 2
    estado["search_policy_version"] = SEARCH_POLICY_VERSION
    estado["jogos"] = jogos
    estado["gerado_em"] = agora.isoformat()
    estado["ultima_execucao"] = {
        "pendentes_avaliados": len(pendentes),
        "aceitos": 0,
        "rejeitados": 0,
        "nao_encontrados": 0,
        "erro": erro,
        "falha_tecnica": True,
        "retry_em_minutos": TECHNICAL_RETRY_MINUTES,
    }
    estado["esgotados"] = []
    return estado


# --------------------------------------------------------------------------- #
# self-test
# --------------------------------------------------------------------------- #
def self_test() -> int:
    # As URLs de fontes_web chegam normalizadas por coletar_fontes(); o teste
    # precisa usar a mesma forma, senão compara maçã com laranja.
    fontes = {normalizar_url("https://ge.globo.com/futebol/times/fluminense/noticia/2026/08/22/exemplo.ghtml")}
    pend = [{"event_id": "1", "rodada": 24, "data_iso": "2026-08-22T16:00",
             "mandante": "Fluminense", "visitante": "Remo", "estadio": "Maracanã",
             "placar": "2x0", "finalizado_em": "2026-08-23T00:00:00-03:00",
             "horas_desde_final": 12.0, "tentativas_anteriores": 0,
             "faltando": ["publico", "renda"]}]
    URL = normalizar_url("https://ge.globo.com/futebol/times/fluminense/noticia/2026/08/22/exemplo.ghtml")

    ok = [{"event_id": "1", "encontrado": True, "publico": 41234, "tipo": "presente",
           "pagantes": 38000, "renda": 2100000.0,
           "fonte_url": URL, "fonte_url_renda": URL,
           "confianca": 0.97, "justificativa": "ficha técnica da partida"}]
    aceitos, rejeitados = validar(ok, pend, fontes)
    assert len(aceitos) == 1 and not rejeitados, (aceitos, rejeitados)
    assert aceitos[0]["registro"]["publico"] == 41234
    assert aceitos[0]["registro"]["pagantes"] == 38000

    # Domínio fora da antiga allowlist agora é aceito SE foi realmente retornado/lido
    # pelo web_search. Isso evita cegueira para imprensa regional válida.
    URL_REGIONAL = normalizar_url("https://www.futebolinterior.com.br/exemplo-ficha")
    regional = [dict(ok[0], fonte_url=URL_REGIONAL, fonte_url_renda=URL_REGIONAL)]
    ac, rej = validar(regional, pend, fontes | {URL_REGIONAL})
    assert len(ac) == 1 and not rej, (ac, rej)

    nao_lida = [dict(ok[0], fonte_url="https://ge.globo.com/outra/materia.ghtml",
                     fonte_url_renda="https://ge.globo.com/outra/materia.ghtml")]
    _, rej = validar(nao_lida, pend, fontes)
    assert rej and any("efetivamente lidas" in m for m in rej[0]["motivos"])

    # Renda de OUTRA página, também lida pela busca: aceita as duas fontes.
    URL2 = normalizar_url("https://www.uol.com.br/esporte/2026/08/30/ficha.htm")
    duas = [dict(ok[0], fonte_url_renda=URL2)]
    ac, rej = validar(duas, pend, fontes | {URL2})
    assert len(ac) == 1 and not rej, (ac, rej)
    assert ac[0]["registro"]["fonte_renda"] == URL2

    # Renda com fonte não lida: descarta SÓ a renda, preserva o público.
    renda_ruim = [dict(ok[0], fonte_url_renda="https://ge.globo.com/inventada.ghtml")]
    ac, rej = validar(renda_ruim, pend, fontes)
    assert len(ac) == 1 and not rej, (ac, rej)
    assert ac[0]["registro"]["publico"] == 41234
    assert "renda" not in ac[0]["registro"], "renda sem fonte verificável não pode entrar"

    # Partida onde SÓ a renda falta: resposta sem público continua aproveitável.
    so_renda_pend = [dict(pend[0], faltando=["renda"])]
    so_renda = [{"event_id": "1", "encontrado": True, "publico": None, "tipo": "indefinido",
                 "pagantes": None, "renda": 1850000.0,
                 "fonte_url": "", "fonte_url_renda": URL2,
                 "confianca": 0.95, "justificativa": "ficha técnica traz apenas a renda"}]
    ac, rej = validar(so_renda, so_renda_pend, fontes | {URL2})
    assert len(ac) == 1 and not rej, (ac, rej)
    assert ac[0]["registro"]["renda"] == 1850000.0
    assert "publico" not in ac[0]["registro"]

    baixa = [dict(ok[0], confianca=0.5)]
    _, rej = validar(baixa, pend, fontes)
    assert rej and any("confiança" in m for m in rej[0]["motivos"])

    so_pagante = [dict(ok[0], publico=None, tipo="indefinido")]
    _, rej = validar(so_pagante, pend, fontes)
    assert rej and any("público ausente" in m for m in rej[0]["motivos"])

    invertido = [dict(ok[0], publico=30000, pagantes=38000)]
    _, rej = validar(invertido, pend, fontes)
    assert rej and any("pagantes maior" in m for m in rej[0]["motivos"])

    nada = [dict(ok[0], encontrado=False, publico=None)]
    ac, rej = validar(nada, pend, fontes)
    assert not ac and rej[0].get("nao_e_erro") is True

    agora = datetime(2026, 8, 23, 12, 0, tzinfo=FUSO_BRASILIA)
    estado: dict[str, Any] = {}
    for passo in range(3):
        instante = agora + timedelta(hours=passo * 6)
        estado = atualizar_estado(estado, pend, [], [], max_tentativas=3, erro="", agora=instante)
    campos = estado["jogos"]["1"]["campos"]
    assert campos["publico"]["tentativas"] == 3
    assert campos["renda"]["tentativas"] == 3
    assert campos["publico"]["status"] == "pending" and campos["renda"]["status"] == "pending"
    assert estado["jogos"]["1"]["esgotado"] is False
    assert estado["esgotados"] == [], "schema v2 nunca abandona definitivamente a partida"

    # Resolver só público não pode encerrar a renda.
    so_publico_aceito = [{"event_id": "1", "registro": {"publico": 41234, "tipo": "presente", "fonte": URL}}]
    estado = atualizar_estado(estado, pend, so_publico_aceito, [], max_tentativas=3, erro="", agora=agora + timedelta(hours=24))
    campos = estado["jogos"]["1"]["campos"]
    assert campos["publico"]["status"] == "resolved"
    assert campos["renda"]["status"] == "pending", "renda precisa continuar independente do público"

    # Estado legado esgotado é automaticamente reaberto para o campo faltante.
    legado = {"tentativas": 8, "ultima_tentativa": "2026-08-23T01:00:00-03:00", "esgotado": True}
    migrated = _legacy_field_state(legado, "publico")
    assert migrated["status"] == "pending" and migrated["tentativas"] == 8

    payload = montar_payload(pend, DEFAULT_MODEL, 4)
    assert "filters" not in payload["tools"][0], "busca não pode ficar presa a allowlist"
    assert payload["tools"][0]["search_context_size"] == "high"
    assert payload["tool_choice"] == "required"
    assert payload["text"]["format"]["strict"] is True
    assert payload["max_tool_calls"] == 4
    dossier = json.loads(payload["input"][1]["content"].split("\n", 1)[1])
    buscas = dossier["partidas"][0]["buscas_obrigatorias"]
    assert any("site:estadao.com.br" in q for q in buscas)
    assert any('"PÚBLICO" "RENDA"' in q for q in buscas)
    assert payload["reasoning"]["effort"] == "medium"

    diag = diagnostico_web({
        "output": [{
            "type": "web_search_call",
            "action": {"query": '"Fluminense x Remo" público renda', "sources": [{"url": URL}]},
        }]
    })
    assert diag["web_search_calls"] == 1 and diag["source_rows"] == 1
    assert diag["search_queries"] == ['"Fluminense x Remo" público renda']

    # Erro técnico não pode aumentar tentativas documentais nem gerar backoff longo.
    base = atualizar_estado({}, pend, [], [], max_tentativas=3, erro="", agora=agora)
    tent_antes = base["jogos"]["1"]["campos"]["publico"]["tentativas"]
    tecnico = atualizar_estado_erro_tecnico(base, pend, "timeout", agora + timedelta(minutes=5))
    st = tecnico["jogos"]["1"]["campos"]["publico"]
    assert st["tentativas"] == tent_antes
    assert st["backoff_minutos"] == TECHNICAL_RETRY_MINUTES

    # Estado tem de sobreviver mesmo quando não há chave nem pendência: é o único
    # rastro auditável de que a camada rodou.
    vazio = atualizar_estado({}, [], [], [], max_tentativas=8, erro="OPENAI_API_KEY ausente", agora=agora)
    assert vazio["ultima_execucao"]["erro"] == "OPENAI_API_KEY ausente"
    assert vazio["gerado_em"] == agora.isoformat()

    # Importador do Worker: converte, respeita fontes e passa pelo validador real.
    linhas = [
        {"event_id": "1", "publico": 42317, "publico_pagante": 40100, "renda": 2150000.0,
         "public_sources": {"publico": "https://www.espn.com.br/futebol/partida/_/jogoId/1",
                            "renda": "https://ge.globo.com/futebol/jogo.ghtml"}},
        {"event_id": "2", "publico": None, "renda": None, "public_sources": {}},
        {"event_id": "3", "publico": 30000, "renda": None, "public_sources": {}},
    ]
    props, fontes_w = propostas_do_worker(linhas)
    assert [p["event_id"] for p in props] == ["1"], "sem fonte ou sem número não vira proposta"
    assert props[0]["publico"] == 42317 and props[0]["renda"] == 2150000.0
    assert normalizar_url("https://ge.globo.com/futebol/jogo.ghtml") in fontes_w
    pend_w = [{"event_id": "1", "faltando": ["publico", "renda"]}]
    ok_w, rej_w = validar(props, pend_w, fontes_w)
    assert len(ok_w) == 1 and not rej_w, (ok_w, rej_w)

    print("Self-test completar_publicos_ia: OK")
    return 0


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #
def main() -> int:
    parser = argparse.ArgumentParser(description="Completa público das partidas usando a camada de IA com busca web.")
    parser.add_argument("--self-test", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Consulta e valida, mas não grava artefatos.")
    parser.add_argument("--grace-horas", type=float, default=GRACE_HORAS_PADRAO)
    parser.add_argument("--max-tentativas", type=int, default=MAX_TENTATIVAS_PADRAO)
    parser.add_argument("--max-jogos", type=int, default=MAX_JOGOS_PADRAO)
    parser.add_argument("--modo", choices=["automatico", "partida", "backlog"], default="automatico")
    parser.add_argument("--event-id", default="", help="No modo partida, força esta partida a entrar sozinha na pesquisa.")
    parser.add_argument(
        "--reabrir-esgotados",
        action="store_true",
        help=(
            "Compatibilidade com operação antiga: zera o estado de backoff. O schema v2 "
            "não possui mais esgotamento definitivo e reabre automaticamente estados legados."
        ),
    )
    args = parser.parse_args()

    if args.self_test:
        return self_test()

    agora = agora_brt()
    alvo = str(args.event_id or "").strip()
    if args.modo == "partida" and not alvo:
        raise PublicoIAError("--modo partida exige --event-id")
    if alvo and args.modo != "partida":
        args.modo = "partida"

    if args.reabrir_esgotados and not args.dry_run:
        estado_atual = carregar_json(ESTADO, {})
        jogos_estado = estado_atual.get("jogos") if isinstance(estado_atual.get("jogos"), dict) else {}
        if jogos_estado:
            estado_atual["jogos"] = {}
            estado_atual["esgotados"] = []
            estado_atual["reaberto_em"] = agora.isoformat()
            salvar_json(ESTADO, estado_atual)
            print(f"Backoff zerado manualmente para {len(jogos_estado)} jogo(s).")

    pendentes, estado = pendencias(
        grace_horas=args.grace_horas,
        max_tentativas=args.max_tentativas,
        max_jogos=args.max_jogos,
        agora=agora,
        modo=args.modo,
        event_id_alvo=alvo,
    )

    def encerrar(motivo: str, *, contar_tentativa: bool) -> int:
        """Sempre deixa rastro em disco: sem isto não há como auditar a camada."""
        if args.dry_run:
            print(f"[dry-run] {motivo}")
            emitir_diagnostico({
                "modo": args.modo, "event_id": alvo, "openai_called": False,
                "model": "", "web_search": False, "web_search_calls": 0,
                "source_rows": 0, "urls": [], "resultado": motivo,
                "pendentes": [str(p.get("event_id") or "") for p in pendentes],
            })
            print("novos=false")
            return 0
        if contar_tentativa:
            novo_estado = atualizar_estado(estado, pendentes, [], [], args.max_tentativas, motivo, agora)
        else:
            novo_estado = dict(estado)
            novo_estado.setdefault("jogos", estado.get("jogos") or {})
            novo_estado["schema_version"] = 2
            novo_estado["search_policy_version"] = SEARCH_POLICY_VERSION
            novo_estado["_comentario"] = (
                "Estado por campo da camada IA de público/renda. Não há esgotamento definitivo: "
                "lacunas permanecem em backoff até serem resolvidas documentalmente."
            )
            novo_estado["gerado_em"] = agora.isoformat()
            novo_estado["ultima_execucao"] = {
                "pendentes_avaliados": len(pendentes),
                "aceitos": 0,
                "rejeitados": 0,
                "nao_encontrados": 0,
                "erro": motivo,
            }
            novo_estado["esgotados"] = []
        salvar_json(ESTADO, novo_estado)
        print(motivo)
        emitir_diagnostico({
            "modo": args.modo, "event_id": alvo, "openai_called": False,
            "model": "", "web_search": False, "web_search_calls": 0,
            "source_rows": 0, "urls": [], "resultado": motivo,
            "pendentes": [str(p.get("event_id") or "") for p in pendentes],
        })
        print("novos=false")
        return 0

    if not pendentes:
        return encerrar(
            "Nenhuma lacuna elegível agora: público/renda já resolvidos ou aguardando o próximo backoff.",
            contar_tentativa=False,
        )

    if os.environ.get("PUBLICOS_IA_GITHUB", "").strip().lower() not in {"1", "true", "on", "sim"}:
        return importar_do_worker(args, pendentes, estado, agora, alvo)

    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        print("ERRO DE CONFIGURAÇÃO: OPENAI_API_KEY não chegou ao runner.", file=sys.stderr)
        print("Verifique Settings > Secrets and variables > Actions > Repository secrets.", file=sys.stderr)
        # Falha de configuração não consome tentativa: a partida continua elegível.
        return encerrar("OPENAI_API_KEY ausente no ambiente do workflow", contar_tentativa=False)

    model = os.environ.get("OPENAI_PUBLICOS_MODEL", os.environ.get("OPENAI_MODEL", DEFAULT_MODEL)).strip() or DEFAULT_MODEL
    max_tool_calls = min(40, max(12, len(pendentes) * 7))

    print(f"Consultando {len(pendentes)} partida(s) com lacuna de público/renda (modelo {model}, até {max_tool_calls} buscas).")
    for p in pendentes:
        print(f"  - {p['event_id']} R{p['rodada']} {p['mandante']} x {p['visitante']} ({p['horas_desde_final']}h pós-FINAL; faltando={','.join(p['faltando'])})")

    erro = ""
    aceitos: list[dict[str, Any]] = []
    rejeitados: list[dict[str, Any]] = []
    fontes_web: set[str] = set()
    web_diag: dict[str, Any] = {"web_search_calls": 0, "source_rows": 0, "search_queries": [], "urls": []}
    try:
        resposta = chamar_openai(montar_payload(pendentes, model, max_tool_calls), api_key)
        fontes_web = coletar_fontes(resposta)
        web_diag = diagnostico_web(resposta)
        propostas = (resposta.get("_parsed") or {}).get("jogos") or []
        aceitos, rejeitados = validar(propostas, pendentes, fontes_web)
    except PublicoIAError as exc:
        erro = str(exc)[:500]
        print(f"Camada de IA falhou: {erro}", file=sys.stderr)

    if erro and not args.dry_run:
        estado = atualizar_estado_erro_tecnico(estado, pendentes, erro, agora)
        salvar_json(ESTADO, estado)
        print(f"Falha técnica: nova tentativa em {TECHNICAL_RETRY_MINUTES} min sem consumir tentativa documental.")
        emitir_diagnostico({
            "modo": args.modo, "event_id": alvo, "openai_called": True, "model": model,
            "web_search": bool(web_diag.get("web_search_calls")), **web_diag,
            "resultado": "erro_tecnico", "erro": erro,
            "pendentes": [str(p.get("event_id") or "") for p in pendentes],
        })
        print("novos=false")
        return 0

    gravados = 0
    if aceitos and not args.dry_run:
        gravados = aplicar(aceitos)

    for item in aceitos:
        reg = item.get("registro") or {}
        partes = []
        if numero_publico(reg.get("publico")) is not None:
            partes.append(f"público={reg.get('publico')}")
        if numero_renda(reg.get("renda")) is not None:
            partes.append(f"renda={reg.get('renda')}")
        print(f"  ACEITO  {item['event_id']}: {', '.join(partes) or 'complemento'} — {reg.get('fonte') or reg.get('fonte_renda') or ''}")
    for item in rejeitados:
        rotulo = "sem fonte" if item.get("nao_e_erro") else "REJEITADO"
        print(f"  {rotulo} {item.get('event_id')}: {'; '.join(item.get('motivos') or [])}")

    if not args.dry_run:
        estado = atualizar_estado(estado, pendentes, aceitos, rejeitados, args.max_tentativas, erro, agora)
        if isinstance(estado.get("ultima_execucao"), dict):
            estado["ultima_execucao"]["fontes_consultadas"] = sorted(fontes_web)[:60]
        salvar_json(ESTADO, estado)

    emitir_diagnostico({
        "modo": args.modo, "event_id": alvo, "openai_called": True, "model": model,
        "web_search": bool(web_diag.get("web_search_calls")), **web_diag,
        "pendentes": [str(p.get("event_id") or "") for p in pendentes],
        "aceitos": [str(x.get("event_id") or "") for x in aceitos],
        "rejeitados": [{"event_id": str(x.get("event_id") or ""), "motivos": list(x.get("motivos") or [])} for x in rejeitados],
        "resultado": "dados_novos" if gravados else "nao_encontrado_ou_sem_alteracao",
    })
    print(f"novos={'true' if gravados else 'false'}")
    return 0


def importar_do_worker(args: argparse.Namespace, pendentes: Sequence[Mapping[str, Any]], estado: Mapping[str, Any], agora: datetime, alvo: str) -> int:
    """Caminho padrão: zero OpenAI. Traz do Worker o que ele já validou."""
    ids = [str(p.get("event_id") or "") for p in pendentes]
    print(f"Importando do Cloudflare Worker {len(ids)} partida(s) com lacuna de público/renda (sem chamada de IA).")
    erro = ""
    try:
        linhas = buscar_linhas_worker(ids)
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        linhas = []
        erro = f"worker_indisponivel: {str(exc)[:200]}"
        print(f"Worker indisponível: {erro}", file=sys.stderr)
    propostas, fontes = propostas_do_worker(linhas)
    aceitos, rejeitados = validar(propostas, pendentes, fontes)
    gravados = aplicar(aceitos) if (aceitos and not args.dry_run) else 0
    for item in aceitos:
        reg = item.get("registro") or {}
        print(f"  IMPORTADO {item['event_id']}: público={reg.get('publico')} renda={reg.get('renda')}")
    if not args.dry_run:
        if erro:
            novo = atualizar_estado_erro_tecnico(dict(estado), pendentes, erro, agora)
        else:
            novo = atualizar_estado(dict(estado), pendentes, aceitos, rejeitados, args.max_tentativas, "", agora)
        salvar_json(ESTADO, novo)
    emitir_diagnostico({
        "modo": args.modo, "event_id": alvo, "openai_called": False, "model": "",
        "web_search": False, "web_search_calls": 0, "source_rows": len(linhas), "urls": sorted(fontes)[:20],
        "origem": "cloudflare-postgame-fastlane",
        "pendentes": ids,
        "aceitos": [str(x.get("event_id") or "") for x in aceitos],
        "rejeitados": [{"event_id": str(x.get("event_id") or ""), "motivos": list(x.get("motivos") or [])} for x in rejeitados],
        "resultado": "erro_tecnico" if erro else ("dados_novos" if gravados else "nao_encontrado_ou_sem_alteracao"),
    })
    print(f"novos={'true' if gravados else 'false'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
