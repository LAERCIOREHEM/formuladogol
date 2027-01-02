(function () {
  "use strict";

  const ESPN_API_ROOT = "https://site.api.espn.com/apis/site/v2/sports/soccer";
  const LIVE_GATEWAY_ROOT = "https://push.formuladogol.com.br/v1/live";
  const LIVE_STATE_CONTRACT_VERSION = 1;
  const LIVE_GATEWAY_TIMEOUT_MS = 4500;
  const DIRECT_ESPN_FALLBACK_TIMEOUT_MS = 4500;
  const DEFAULT_LEAGUE = "bra.1";
  // R2: presentation context only. No new league is requested by this selector.
  // Existing providers, score reconciliation and refresh cadence stay unchanged.
  const navigationParams = new URLSearchParams(window.location.search || "");
  const archiveContext = navigationParams.get("temporada") === "2026";
  const currentSeason = archiveContext ? 2026 : 2027;
  const selectedDivision = navigationParams.get("serie") === "B" ? "B" : "A";
  const allCompetitions = navigationParams.get("competicoes") === "todas";
  function visibleInSeason(game) {
    const league=String(game?.espnLeague || DEFAULT_LEAGUE);
    if(league!=="bra.1"&&league!=="bra.2")return true;
    if(!(game?.date instanceof Date)||!Number.isFinite(game.date.getTime()))return false;
    const year=Number(new Intl.DateTimeFormat("en",{timeZone:"America/Sao_Paulo",year:"numeric"}).format(game.date));
    return year===currentSeason&&(allCompetitions||league===(selectedDivision==="B"?"bra.2":"bra.1"));
  }
  const LEAGUE_META = {
    "bra.1": { competitionKey: "brasileirao", competitionName: "Campeonato Brasileiro Série A", competitionShort: "Brasileirão" },
    "bra.copa_do_brazil": { competitionKey: "copa_do_brasil", competitionName: "Copa do Brasil", competitionShort: "Copa do Brasil" },
    "conmebol.libertadores": { competitionKey: "libertadores", competitionName: "CONMEBOL Libertadores", competitionShort: "Libertadores" },
    "conmebol.sudamericana": { competitionKey: "sul_americana", competitionName: "CONMEBOL Sudamericana", competitionShort: "Sul-Americana" }
  };
  const LIVE_REFRESH_MS = 10000;
  const IDLE_REFRESH_MS = 30000;
  const SUMMARY_REFRESH_MS = 30000;
  const MISSING_SCORER_REFRESH_MS = 5000;
  const TZ = "America/Sao_Paulo";
  const FINAL_RETENTION_BR_MS = 5 * 60000;
  const FINAL_RETENTION_OTHER_MS = 60 * 60000;
  const PRE_GAME_WINDOW_BEFORE_MS = 30 * 60000;
  const PRE_GAME_WINDOW_AFTER_MS = 90 * 60000;
  const FETCH_TIMEOUT_MS = 12000;
  const STALE_DATA_MS = 35000;
  const FRESHNESS_CHECK_MS = 5000;
  const IMMEDIATE_REFRESH_DEBOUNCE_MS = 750;

  const $ = (sel) => document.querySelector(sel);
  const app = $("#live-app");
  const switcher = $("#live-switcher");
  const badge = $("#live-update-badge");
  const alertBox = $("#live-alert");

  const CLUBES = {
    "athletico pr": "Athletico-PR", "athletico paranaense": "Athletico-PR", "atletico paranaense": "Athletico-PR",
    "atletico mg": "Atlético-MG", "atletico mineiro": "Atlético-MG", "clube atletico mineiro": "Atlético-MG",
    "bahia": "Bahia", "ec bahia": "Bahia", "esporte clube bahia": "Bahia",
    "botafogo": "Botafogo", "botafogo rj": "Botafogo", "botafogo de futebol e regatas": "Botafogo",
    "bragantino": "Bragantino", "rb bragantino": "Bragantino", "red bull bragantino": "Bragantino",
    "chapecoense": "Chapecoense", "associacao chapecoense de futebol": "Chapecoense",
    "corinthians": "Corinthians", "sc corinthians paulista": "Corinthians", "corinthians paulista": "Corinthians",
    "coritiba": "Coritiba", "coritiba fc": "Coritiba",
    "cruzeiro": "Cruzeiro", "cruzeiro ec": "Cruzeiro",
    "flamengo": "Flamengo", "cr flamengo": "Flamengo",
    "fluminense": "Fluminense", "fluminense fc": "Fluminense",
    "gremio": "Grêmio", "gremio fbpa": "Grêmio",
    "internacional": "Internacional", "sc internacional": "Internacional",
    "mirassol": "Mirassol", "mirassol fc": "Mirassol",
    "palmeiras": "Palmeiras", "se palmeiras": "Palmeiras",
    "remo": "Remo", "clube do remo": "Remo",
    "santos": "Santos", "santos fc": "Santos",
    "sao paulo": "São Paulo", "sao paulo fc": "São Paulo",
    "vasco": "Vasco da Gama", "vasco da gama": "Vasco da Gama", "cr vasco da gama": "Vasco da Gama",
    "vitoria": "Vitória", "ec vitoria": "Vitória"
  };

  const SIGLAS = {
    "Athletico-PR": "CAP", "Atlético-MG": "CAM", "Bahia": "BAH", "Botafogo": "BOT",
    "Bragantino": "RBB", "Chapecoense": "CHA", "Corinthians": "COR", "Coritiba": "CFC",
    "Cruzeiro": "CRU", "Flamengo": "FLA", "Fluminense": "FLU", "Grêmio": "GRE",
    "Internacional": "INT", "Mirassol": "MIR", "Palmeiras": "PAL", "Remo": "REM",
    "Santos": "SAN", "São Paulo": "SAO", "Vasco da Gama": "VAS", "Vitória": "VIT"
  };

  const PROVIDERS = {
    premiere: {
      label: "Premiere",
      aliases: ["premiere"],
      links: [
        { label: "Premiere", url: "https://globoplay.globo.com/categorias/premiere/" },
        { label: "Claro tv+", url: "https://www.clarotvmais.com.br/ao-vivo" },
        { label: "Prime Video", url: "https://www.primevideo.com/-/pt/channel/65837b7c-1c81-4f8a-80f5-d1bba5cde8f1" }
      ]
    },
    sportv: {
      label: "SporTV",
      aliases: ["sportv", "sport tv"],
      links: [
        { label: "Globoplay", url: "https://globoplay.globo.com/" },
        { label: "Claro tv+", url: "https://www.clarotvmais.com.br/ao-vivo" }
      ]
    },
    disney: {
      label: "Disney+ / ESPN",
      aliases: ["disney+", "disney plus", "espn"],
      links: [
        { label: "Disney+", url: "https://www.disneyplus.com/pt-br" }
      ]
    },
    prime: {
      label: "Prime Video",
      aliases: ["prime video", "amazon prime", "amazon prime video"],
      links: [
        { label: "Prime Video", url: "https://www.primevideo.com/-/pt/store" }
      ]
    },
    paramount: {
      label: "Paramount+",
      aliases: ["paramount+", "paramount plus", "paramount"],
      links: [
        { label: "Paramount+", url: "https://www.paramountplus.com/br/" }
      ]
    },
    globo: {
      label: "Globo",
      aliases: ["globo", "tv globo"],
      links: [
        { label: "Globoplay", url: "https://globoplay.globo.com/" }
      ]
    },
    record: {
      label: "Record",
      aliases: ["record", "record tv", "recordtv"],
      links: [
        { label: "Record", url: "https://record.r7.com/" }
      ]
    },
    getv: {
      label: "GE TV",
      aliases: ["ge tv", "getv"],
      links: [
        { label: "Canal GE TV", url: "https://www.youtube.com/@getv" }
      ]
    },
    sbt: {
      label: "SBT",
      aliases: ["sbt", "sbt sports", "sbt_sports", "+sbt"],
      links: [
        { label: "SBT no YouTube", url: "https://www.youtube.com/@sbt/streams" },
        { label: "SBT ao vivo", url: "https://www.sbt.com.br/ao-vivo" }
      ]
    },
    cazetv: {
      label: "CazéTV",
      aliases: ["cazetv", "caze tv"],
      links: [
        { label: "Canal CazéTV", url: "https://www.youtube.com/@CazeTV" }
      ]
    }
  };

  const OFFICIAL_HOSTS = new Set([
    "globoplay.globo.com", "www.globoplay.globo.com",
    "clarotvmais.com.br", "www.clarotvmais.com.br",
    "claro.com.br", "www.claro.com.br",
    "primevideo.com", "www.primevideo.com",
    "disneyplus.com", "www.disneyplus.com",
    "paramountplus.com", "www.paramountplus.com",
    "sbt.com.br", "www.sbt.com.br",
    "record.r7.com", "www.record.r7.com", "r7.com", "www.r7.com",
    "youtube.com", "www.youtube.com", "youtu.be", "www.youtu.be"
  ]);

  const FINAL_CACHE_KEY = archiveContext ? "br2026_finais_reais_v2" : "br2027_finais_reais_v2";
  const LIVE_STATS_CACHE_KEY = archiveContext ? "br2026_estatisticas_ao_vivo_v3" : "br2027_estatisticas_ao_vivo_v3";
  const LIVE_STATS_CACHE_MAX_AGE_MS = 6 * 3600000;
  const PARTIAL_STATS_THRESHOLD = 6;
  const CONTINENTAL_PARTIAL_STATS_THRESHOLD = 14;
  const PARTIAL_STATS_RETRY_DELAY_MS = 1200;
  const PARTIAL_STATS_RETRY_COOLDOWN_MS = 60000;

  function cachedFinalTimes() {
    try {
      const parsed = JSON.parse(localStorage.getItem(FINAL_CACHE_KEY) || "{}");
      const now = Date.now();
      const out = {};
      for (const [key, value] of Object.entries(parsed || {})) {
        const ts = Number(value || 0);
        if (ts > 0 && now - ts <= 12 * 3600000) out[key] = ts;
      }
      return out;
    } catch (_) {
      return {};
    }
  }

  function saveFinalTimes() {
    try { localStorage.setItem(FINAL_CACHE_KEY, JSON.stringify(state.finalizadosEm || {})); } catch (_) {}
  }

  function cachedLiveStats() {
    try {
      const parsed = JSON.parse(sessionStorage.getItem(LIVE_STATS_CACHE_KEY) || "{}");
      const now = Date.now();
      const out = {};
      for (const [eventId, entry] of Object.entries(parsed || {})) {
        const updatedAt = Number(entry && entry.updatedAt || 0);
        if (!updatedAt || now - updatedAt > LIVE_STATS_CACHE_MAX_AGE_MS) continue;
        if (!entry.metrics || typeof entry.metrics !== "object") continue;
        out[eventId] = entry;
      }
      return out;
    } catch (_) {
      return {};
    }
  }

  function saveLiveStats() {
    try { sessionStorage.setItem(LIVE_STATS_CACHE_KEY, JSON.stringify(state.statsPorId || {})); } catch (_) {}
  }

  const initialRequestedEvent = new URLSearchParams(window.location.search || "").get("event") || "";
  const state = {
    agenda: [],
    eventosLocais: [],
    diretos: [],
    transmissoes: {},
    transmissoesTv: {},
    selecionado: initialRequestedEvent,
    selectionOrigin: initialRequestedEvent ? "user" : "auto",
    resumoPorId: {},
    summaryFetchedAt: {},
    summaryScoreKey: {},
    summaryLoadingKey: {},
    statsPorId: cachedLiveStats(),
    statsRetryAt: {},
    summaryRequestSerial: 0,
    renderSerial: 0,
    summaryAbortController: null,
    scorerRetryTimer: null,
    ultimaAtualizacao: null,
    ultimaTentativa: null,
    ultimoSucessoEspn: null,
    ultimaFalha: "",
    timer: null,
    tickTimer: null,
    freshnessTimer: null,
    carregando: false,
    carregandoDesde: 0,
    primeiraCarga: true,
    refreshRequested: false,
    pendingRefreshReason: "",
    refreshGeneration: 0,
    immediateRefreshAt: 0,
    activeFetchControllers: new Set(),
    espnSuccessByLeague: {},
    espnFailureByLeague: {},
    finalizadosEm: cachedFinalTimes(),
    probabilidadesJogos: null
  };

  function esc(v) {
    return String(v == null ? "" : v).replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
    }[c]));
  }

  function norm(v) {
    return String(v || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "")
      .toLowerCase().replace(/[^a-z0-9 ]+/g, " ").replace(/\s+/g, " ").trim();
  }

  function canon(v) {
    const n = norm(v);
    if (!n) return "";
    if (CLUBES[n]) return CLUBES[n];
    for (const [k, nome] of Object.entries(CLUBES)) {
      if (n.includes(k) || k.includes(n)) return nome;
    }
    return String(v || "").trim();
  }

  function parseDate(v) {
    if (!v) return null;
    const s = String(v);
    const d = new Date(s.length <= 16 ? s + ":00-03:00" : s);
    return Number.isNaN(d.getTime()) ? null : d;
  }

  function numericScore(v) {
    if (v === null || v === undefined || v === "") return null;
    const n = Number(v);
    return Number.isFinite(n) ? n : null;
  }

  function interruptedStatusText(v) {
    return /postpon|adiad|suspend|cancel/i.test(String(v || ""));
  }

  // Validação única para o sinal de encerramento. A ESPN ocasionalmente envia
  // state=post/completed=false para partidas futuras; só tratamos como final se
  // a data já passou há pelo menos 90 minutos, houver placar e não houver sinal
  // de adiamento, suspensão ou cancelamento.
  function reliableFinalSignal({ state: rawState, completed, date, statusText, homeScore, awayScore }, referenceMs = Date.now()) {
    const stateValue = String(rawState || "").toLowerCase();
    if (stateValue !== "post" && completed !== true) return false;
    if (interruptedStatusText(statusText)) return false;
    if (!(date instanceof Date) || Number.isNaN(date.getTime())) return false;
    if (date.getTime() > referenceMs - 90 * 60000) return false;
    return numericScore(homeScore) !== null && numericScore(awayScore) !== null;
  }

  function isReliableFinalGame(game, referenceMs = Date.now()) {
    if (!game) return false;
    const rawType = game.raw && game.raw.status && game.raw.status.type;
    const statusText = [
      game.detail,
      game.clock,
      rawType && rawType.name,
      rawType && rawType.description,
      rawType && rawType.detail,
      rawType && rawType.shortDetail
    ].filter(Boolean).join(" ");
    return reliableFinalSignal({
      state: game.state,
      completed: game.completed === true || (rawType && rawType.completed === true),
      date: game.date,
      statusText,
      homeScore: game.home && game.home.score,
      awayScore: game.away && game.away.score
    }, referenceMs);
  }

  function isReliableFinalFlatEvent(item, referenceMs = Date.now()) {
    if (!item) return false;
    return reliableFinalSignal({
      state: item.estado,
      completed: item.concluido === true,
      date: parseDate(item.data_iso),
      statusText: String(item.status || ""),
      homeScore: item.placar_mandante,
      awayScore: item.placar_visitante
    }, referenceMs);
  }

  function dateKey(d) {
    const parts = new Intl.DateTimeFormat("en-US", {
      timeZone: TZ, year: "numeric", month: "2-digit", day: "2-digit"
    }).formatToParts(d);
    const obj = {};
    parts.forEach((p) => { if (p.type !== "literal") obj[p.type] = p.value; });
    return [obj.year, obj.month, obj.day].join("-");
  }

  function compactDate(d) {
    return dateKey(d).replace(/-/g, "");
  }

  function sharedBrasileiraoLiveDates(reference = new Date()) {
    const token = (date) => date.toISOString().slice(0, 10).replace(/-/g, "");
    return token(new Date(reference.getTime() - 86400000)) + "-" + token(new Date(reference.getTime() + 86400000));
  }

  function formatDateTime(d) {
    if (!d) return "Horário a definir";
    return new Intl.DateTimeFormat("pt-BR", {
      timeZone: TZ, weekday: "long", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"
    }).format(d).replace(/\s+às\s+/, ", ");
  }

  function formatShort(d) {
    if (!d) return "A definir";
    return new Intl.DateTimeFormat("pt-BR", {
      timeZone: TZ, day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"
    }).format(d);
  }

  function formatClockTime(d) {
    return d ? new Intl.DateTimeFormat("pt-BR", { timeZone: TZ, hour: "2-digit", minute: "2-digit", second: "2-digit" }).format(d) : "";
  }

  function teamKey(a, b) {
    return canon(a) + "|" + canon(b);
  }

  function localTeam(raw) {
    const t = raw || {};
    const nome = canon(t.nome || t.displayName || t.name || t.shortDisplayName || t.abbreviation);
    return {
      id: String(t.espn_id || t.id || ""),
      nome: nome || String(t.displayName || t.name || "Time"),
      sigla: t.sigla || t.abbreviation || SIGLAS[nome] || "",
      escudo: t.escudo || (Array.isArray(t.logos) && t.logos[0] && t.logos[0].href) || t.logo || "",
      serieA: t.serie_a_2026 === true || t.serieA === true,
      pais: String(t.pais || t.countryCode || "")
    };
  }

  function localGamesFromJson(data) {
    return (data && Array.isArray(data.jogos) ? data.jogos : []).map((j) => ({
      id: String(j.event_id || ""),
      rodada: Number(j.rodada || 0),
      date: parseDate(j.data_iso),
      dataIso: j.data_iso || "",
      state: String(j.estado || "pre"),
      completed: j.concluido === true || String(j.estado || "") === "post",
      detail: j.status || "",
      clock: "",
      venue: j.estadio || "",
      transmissao: j.transmissao || "",
      adiado: j.adiado === true,
      dataDefinir: j.data_definir === true,
      finalizadoEm: parseDate(j.finalizado_em),
      home: { ...localTeam(j.mandante), score: j.placar_mandante },
      away: { ...localTeam(j.visitante), score: j.placar_visitante },
      raw: null,
      source: "local",
      officialKickoff: /^CBF oficial/i.test(String(j.fonte_calendario || "")) && j.estado === "pre" && j.adiado !== true && Boolean(j.data_iso),
      competitionKey: String(j.competicao_chave || "brasileirao"),
      competitionName: String(j.competicao_nome || "Campeonato Brasileiro Série A"),
      competitionShort: String(j.competicao_nome_curto || "Brasileirão"),
      espnLeague: String(j.espn_league || DEFAULT_LEAGUE),
      fase: String(j.fase || ""),
      perna: Number(j.perna || 0),
      confronto_id: String(j.confronto_id || ""),
      partida_numero: Number(j.partida_numero || j.perna || 0),
      partidas_total: Number(j.partidas_total || 0),
      agregado_disponivel: j.agregado_disponivel === true,
      agregado_mandante: Number(j.agregado_mandante || 0),
      agregado_visitante: Number(j.agregado_visitante || 0),
      probabilitiesAvailable: j.probabilidades_disponiveis === true
    }));
  }

  function getCompetition(ev) {
    return (ev && Array.isArray(ev.competitions) && ev.competitions[0]) || {};
  }

  function statusFromEvent(ev, comp) {
    return (comp && comp.status) || (ev && ev.status) || {};
  }

  function venueFromCompetition(comp) {
    const v = (comp && comp.venue) || {};
    const addr = v.address || {};
    const cidade = [addr.city, addr.state].filter(Boolean).join(", ");
    return [v.fullName || v.displayName || v.name || "", cidade].filter(Boolean).join(" · ");
  }

  function roundFromEvent(ev, comp) {
    const nodes = [ev, comp, ev && ev.week, comp && comp.week, comp && comp.round];
    for (const node of nodes) {
      if (!node || typeof node !== "object") continue;
      for (const k of ["number", "week", "round", "value"]) {
        const n = Number(node[k]);
        if (n >= 1 && n <= 38) return n;
      }
      for (const k of ["displayName", "name", "description", "text"]) {
        const m = String(node[k] || "").match(/(?:rodada|round|week|matchday)?\s*([1-3]?\d)\b/i);
        if (m && Number(m[1]) >= 1 && Number(m[1]) <= 38) return Number(m[1]);
      }
    }
    return 0;
  }

  function broadcastNames(ev, comp) {
    const out = [];
    const add = (value) => {
      if (Array.isArray(value)) return value.forEach(add);
      const name = String(value || "").trim();
      if (!name || out.some((x) => norm(x) === norm(name))) return;
      out.push(name);
    };
    const walk = (node) => {
      if (!node) return;
      if (Array.isArray(node)) return node.forEach(walk);
      if (typeof node !== "object") return;
      if (Array.isArray(node.names)) node.names.forEach(add);
      for (const key of ["name", "shortName", "displayName", "network", "callLetters"]) add(node[key]);
      if (node.media) walk(node.media);
    };
    [
      comp && comp.broadcasts,
      comp && comp.geoBroadcasts,
      ev && ev.broadcasts,
      ev && ev.geoBroadcasts
    ].forEach(walk);
    return out;
  }

  function normalizeEvent(ev, meta) {
    const comp = getCompetition(ev);
    const competitors = comp.competitors || [];
    const h = competitors.find((c) => c.homeAway === "home") || competitors[0];
    const a = competitors.find((c) => c.homeAway === "away") || competitors[1];
    if (!h || !a) return null;
    const status = statusFromEvent(ev, comp);
    const type = status.type || {};
    const home = localTeam(h.team || {});
    const away = localTeam(a.team || {});
    home.score = h.score == null || h.score === "" ? null : Number(h.score);
    away.score = a.score == null || a.score === "" ? null : Number(a.score);
    const date = parseDate(ev.date || comp.date);
    const completed = type.completed === true;
    const statusText = [type.name, type.description, type.detail, type.shortDetail, status.displayClock].filter(Boolean).join(" ");
    const adiado = interruptedStatusText(statusText);
    let safeState = String(type.state || (completed ? "post" : "pre")).toLowerCase();
    if (safeState === "post" && !reliableFinalSignal({
      state: safeState,
      completed,
      date,
      statusText,
      homeScore: home.score,
      awayScore: away.score
    })) {
      safeState = "pre";
    }
    const info = meta || {};
    return {
      id: String(ev.id || comp.id || ""),
      rodada: roundFromEvent(ev, comp),
      date,
      dataIso: date ? date.toISOString() : "",
      state: safeState,
      completed,
      detail: type.shortDetail || type.detail || status.displayClock || (status.type && status.type.detail) || "",
      clock: status.displayClock || "",
      period: Number(status.period || comp.period || 0),
      venue: venueFromCompetition(comp),
      transmissao: broadcastNames(ev, comp).join(" / "),
      adiado,
      dataDefinir: false,
      finalizadoEm: parseDate(ev.finalizado_em || ev.finalizedAt || ev.completedAt),
      home,
      away,
      raw: ev,
      competition: comp,
      source: "espn",
      sourceFetchedAt: Number(info.sourceFetchedAt || 0),
      competitionKey: String(info.competitionKey || "brasileirao"),
      competitionName: String(info.competitionName || "Campeonato Brasileiro Série A"),
      competitionShort: String(info.competitionShort || "Brasileirão"),
      espnLeague: String(info.espnLeague || DEFAULT_LEAGUE),
      fase: String(info.fase || ""),
      perna: Number(info.perna || 0),
      probabilitiesAvailable: info.probabilitiesAvailable === true
    };
  }

  function findLocal(game) {
    if (!game) return null;
    if (game.id) {
      const byId = state.agenda.find((x) => x.id && x.id === game.id);
      if (byId) return byId;
    }
    const key = teamKey(game.home.nome, game.away.nome);
    return state.agenda.find((x) => teamKey(x.home.nome, x.away.nome) === key) || null;
  }

  // A agenda publicada (jogos.json) é a fonte canônica para partidas futuras.
  // O scoreboard direto da ESPN é usado para relógio, placar e eventos ao vivo,
  // mas às vezes devolve partidas-fantasma com horário genérico (por exemplo,
  // 15:00), state=post e completed=false. Uma partida futura que não exista na
  // agenda auditada não pode ser criada apenas pela resposta direta do browser.
  // Exceções: jogo realmente em andamento ou resultado final confiável, para não
  // ocultar uma atualização legítima durante eventual atraso de publicação.
  function directGameIsEligible(game, referenceMs = Date.now()) {
    if (!game || !game.home || !game.away) return false;
    const local = findLocal(game);
    if (local) return true;

    // COMPETIÇÕES COMPLEMENTARES: o scoreboard da ESPN devolve TODOS os jogos
    // da Libertadores/Sul-Americana/Copa do Brasil. A página Ao Vivo acompanha
    // somente as partidas já aprovadas pela agenda local (clubes do Brasileirão).
    // Portanto, um evento continental/copa sem correspondência na agenda nunca
    // pode entrar apenas porque está ao vivo ou acabou de terminar.
    if (String(game.espnLeague || DEFAULT_LEAGUE) !== DEFAULT_LEAGUE) return false;

    // No Brasileirão, a resposta direta continua autorizada como contingência
    // para um atraso pontual da agenda publicada.
    if (isReliableFinalGame(game, referenceMs)) return true;

    const statusType = game.raw && game.raw.status && game.raw.status.type;
    const sourceState = String((statusType && statusType.state) || game.state || '').toLowerCase();
    const kickoff = game.date instanceof Date ? game.date.getTime() : NaN;
    const nearKickoff = Number.isFinite(kickoff)
      && kickoff <= referenceMs + 30 * 60000
      && kickoff >= referenceMs - 4 * 3600000;
    return sourceState === 'in' && nearKickoff && !game.adiado;
  }

  function mergeLocal(game) {
    const loc = findLocal(game);
    if (!loc) return game;
    return {
      ...loc,
      ...game,
      rodada: loc.rodada || game.rodada,
      // Official CBF schedule wins over a stale ESPN PRE-game kickoff.
      // Live/FINAL status and score remain owned by the live sports feed.
      date: loc.officialKickoff && game.state !== "in" && game.state !== "post" ? loc.date : (game.date || loc.date),
      dataIso: loc.officialKickoff && game.state !== "in" && game.state !== "post" ? loc.dataIso : (game.dataIso || loc.dataIso),
      officialKickoff: loc.officialKickoff === true,
      venue: game.venue || loc.venue,
      transmissao: loc.transmissao || game.transmissao,
      adiado: loc.adiado || game.adiado,
      finalizadoEm: game.finalizadoEm || loc.finalizadoEm || null,
      home: { ...loc.home, ...game.home, nome: loc.home.nome || game.home.nome, escudo: loc.home.escudo || game.home.escudo },
      away: { ...loc.away, ...game.away, nome: loc.away.nome || game.away.nome, escudo: loc.away.escudo || game.away.escudo },
      competitionKey: loc.competitionKey || game.competitionKey || "brasileirao",
      competitionName: loc.competitionName || game.competitionName || "Campeonato Brasileiro Série A",
      competitionShort: loc.competitionShort || game.competitionShort || "Brasileirão",
      espnLeague: loc.espnLeague || game.espnLeague || DEFAULT_LEAGUE,
      fase: loc.fase || game.fase || "",
      perna: loc.perna || game.perna || 0,
      confronto_id: loc.confronto_id || game.confronto_id || "",
      partida_numero: loc.partida_numero || game.partida_numero || loc.perna || game.perna || 0,
      partidas_total: loc.partidas_total || game.partidas_total || 0,
      agregado_disponivel: loc.agregado_disponivel === true || game.agregado_disponivel === true,
      agregado_mandante: loc.agregado_disponivel === true ? Number(loc.agregado_mandante || 0) : Number(game.agregado_mandante || 0),
      agregado_visitante: loc.agregado_disponivel === true ? Number(loc.agregado_visitante || 0) : Number(game.agregado_visitante || 0),
      probabilitiesAvailable: loc.probabilitiesAvailable === true
    };
  }

  function isAbortError(error) {
    return Boolean(error && error.name === "AbortError");
  }

  function abortActiveFetches() {
    if (state.summaryAbortController) {
      try { state.summaryAbortController.abort(); } catch (_) {}
    }
    for (const controller of Array.from(state.activeFetchControllers)) {
      try { controller.abort(); } catch (_) {}
    }
  }

  async function fetchJson(url, options = {}) {
    const requestOptions = Object.assign({ cache: "no-store" }, options || {});
    const explicitTimeout = Number(requestOptions.timeoutMs);
    const timeoutMs = Number.isFinite(explicitTimeout) && explicitTimeout > 0 ? explicitTimeout : FETCH_TIMEOUT_MS;
    delete requestOptions.timeoutMs;

    const externalSignal = requestOptions.signal || null;
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    let timeoutId = null;
    let timedOut = false;
    let externalAbortHandler = null;

    if (controller) {
      if (externalSignal) {
        externalAbortHandler = () => controller.abort();
        if (externalSignal.aborted) controller.abort();
        else externalSignal.addEventListener("abort", externalAbortHandler, { once: true });
      }
      requestOptions.signal = controller.signal;
      state.activeFetchControllers.add(controller);
      timeoutId = setTimeout(() => {
        timedOut = true;
        try { controller.abort(); } catch (_) {}
      }, timeoutMs);
    }

    try {
      const r = await fetch(url, requestOptions);
      if (!r.ok) throw new Error("HTTP " + r.status);
      return await r.json();
    } catch (error) {
      if (timedOut) {
        const timeoutError = new Error("Tempo limite excedido ao consultar a fonte (" + Math.round(timeoutMs / 1000) + "s)");
        timeoutError.name = "TimeoutError";
        throw timeoutError;
      }
      throw error;
    } finally {
      if (timeoutId) clearTimeout(timeoutId);
      if (externalSignal && externalAbortHandler) externalSignal.removeEventListener("abort", externalAbortHandler);
      if (controller) state.activeFetchControllers.delete(controller);
    }
  }

  async function fetchScoreboardPayload(league, dates) {
    const resolvedLeague = String(league || DEFAULT_LEAGUE);
    const resolvedDates = resolvedLeague === DEFAULT_LEAGUE ? sharedBrasileiraoLiveDates(new Date()) : String(dates || "");
    const params = new URLSearchParams({ league: resolvedLeague, dates: resolvedDates });
    let gatewayError = null;

    try {
      const envelope = await fetchJson(LIVE_GATEWAY_ROOT + "/state?" + params.toString() + "&_=" + Date.now(), {
        timeoutMs: LIVE_GATEWAY_TIMEOUT_MS,
        mode: "cors"
      });
      if (!envelope || envelope.ok !== true || !envelope.data || !Array.isArray(envelope.data.events)) {
        throw new Error("Gateway ao vivo retornou payload inválido");
      }
      if (Number(envelope.stateContractVersion || 0) !== LIVE_STATE_CONTRACT_VERSION || envelope.transport !== "worker-espn") {
        throw new Error("Gateway ao vivo ainda não expõe o contrato LiveState esperado");
      }
      return {
        data: envelope.data,
        fetchedAt: Number(envelope.fetchedAt || Date.now()),
        stale: envelope.stale === true,
        source: String(envelope.source || "espn_gateway"),
        transport: "gateway",
        cacheStatus: String(envelope.cacheStatus || ""),
        detail: String(envelope.upstreamError || "")
      };
    } catch (error) {
      gatewayError = error;
    }

    try {
      const directUrl = ESPN_API_ROOT + "/" + encodeURIComponent(league) + "/scoreboard?dates=" + encodeURIComponent(dates) + "&limit=100&_=" + Date.now();
      const data = await fetchJson(directUrl, { timeoutMs: DIRECT_ESPN_FALLBACK_TIMEOUT_MS });
      if (!data || !Array.isArray(data.events)) throw new Error("ESPN direta retornou payload inválido");
      return {
        data,
        fetchedAt: Date.now(),
        stale: false,
        source: "espn_site_api_direct",
        transport: "direct",
        cacheStatus: "",
        detail: gatewayError && gatewayError.message ? gatewayError.message : ""
      };
    } catch (directError) {
      const parts = [];
      if (gatewayError) parts.push("gateway: " + (gatewayError.message || String(gatewayError)));
      parts.push("direta: " + (directError && directError.message ? directError.message : String(directError)));
      const combined = new Error("ESPN indisponível após gateway e fallback direto (" + parts.join(" | ") + ")");
      combined.gatewayError = gatewayError;
      combined.directError = directError;
      throw combined;
    }
  }

  async function fetchSummaryPayload(game, options = {}) {
    if (!game || !game.id) throw new Error("Jogo sem eventId para summary");
    const league = game.espnLeague || DEFAULT_LEAGUE;
    const eventId = String(game.id);
    const expectedHome = Math.max(0, Number(numericScore(game.home && game.home.score) || 0));
    const expectedAway = Math.max(0, Number(numericScore(game.away && game.away.score) || 0));
    const expectedGoals = expectedHome + expectedAway;
    const params = new URLSearchParams({
      league: String(league),
      event: eventId,
      expectedHome: String(expectedHome),
      expectedAway: String(expectedAway),
      expectedGoals: String(expectedGoals),
      state: String(game.state || "")
    });
    // Brasileirão ao vivo: sempre pede a camada ESPN multi-superfície fresca.
    // O hot-cache de poucos segundos continua útil para outros consumidores,
    // mas o painel visível não deve herdar os zeros do pré-jogo.
    // Qualquer liga em andamento com gol pendente precisa de facts novos.
    // Antes, a atualização forçada era exclusiva do Brasileirão.
    if (league !== "bra.1" && (options.forceFresh || (game.state === "in" && expectedGoals > 0))) params.set("fresh", "1");
    let gatewayError = null;

    try {
      const envelope = await fetchJson(LIVE_GATEWAY_ROOT + "/summary?" + params.toString() + "&_=" + Date.now(), {
        timeoutMs: LIVE_GATEWAY_TIMEOUT_MS,
        mode: "cors",
        signal: options.signal || undefined
      });
      if (!envelope || envelope.ok !== true || !envelope.data || typeof envelope.data !== "object") {
        throw new Error("Gateway de summary retornou payload inválido");
      }
      const incomingFacts = envelope.facts || null;
      const priorFacts = state.resumoPorId[eventId]?.__fdgLiveFacts || null;
      envelope.data.__fdgLiveFacts = window.FDGLiveGoalSync?.reconcile(priorFacts, incomingFacts) || incomingFacts;
      envelope.data.__fdgLiveFactsIntegrity = envelope.data.__fdgLiveFacts?.integrity || envelope.factsIntegrity || null;
      envelope.data.__fdgLiveMeta = {
        statsProvider: String(envelope.statsProvider || "espn"),
        statsCoverage: envelope.statsCoverage || null,
        statsQuality: envelope.statsQuality || null,
        statsTargetMinPerTeam: Number(envelope.statsTargetMinPerTeam || 0) || null,
        statsBestKnownApplied: envelope.statsBestKnownApplied === true,
        statsFallback: envelope.statsFallback || null,
        statsFallbacks: Array.isArray(envelope.statsFallbacks) ? envelope.statsFallbacks : [],
        apiFootballBudget: envelope.apiFootballBudget || null,
        cacheStatus: String(envelope.cacheStatus || ""),
        stale: envelope.stale === true,
        ageMs: Number(envelope.ageMs || 0) || 0,
        observedState: String(envelope.observedState || ""),
        statsObservedAt: Number(envelope.statsObservedAt || 0),
        statsHealth: envelope.statsHealth || null,
        espnOnly: envelope.espnOnly === true
      };

      // Segunda perna ESPN-only para o Brasileirão. Se o Worker recebeu uma
      // superfície atrasada (ou precisou servir cache), confrontamos com o
      // Site API que historicamente abastece esta página diretamente. Não há
      // API externa: escolhemos apenas a resposta ESPN com estatísticas mais
      // informativas para este mesmo eventId.
      if (league === "bra.1" && game.state === "in" && /^\d{5,15}$/.test(eventId)) {
        const gatewayRows = extractStatsRows(game, envelope.data);
        const gatewayScore = statsRowsFreshnessScore(gatewayRows);
        const meta = envelope.data.__fdgLiveMeta || {};
        const shouldConfirmDirect = gatewayRows.length <= PARTIAL_STATS_THRESHOLD || gatewayScore < 100 || meta.stale || /stale/i.test(meta.cacheStatus || "");
        if (shouldConfirmDirect && gatewayRows.length === 0 && !/api-football|thesportsdb/.test(meta.statsProvider || "")) {
          try {
            const directUrl = ESPN_API_ROOT + "/" + encodeURIComponent(league) + "/summary?event=" + encodeURIComponent(eventId) + "&_fdg_live=" + Date.now();
            const direct = await fetchJson(directUrl, {
              timeoutMs: DIRECT_ESPN_FALLBACK_TIMEOUT_MS,
              signal: options.signal || undefined,
              cache: "no-store"
            });
            const directRows = extractStatsRows(game, direct);
            const directScore = statsRowsFreshnessScore(directRows);
            if (directScore > gatewayScore) {
              // Nunca apagar fatos conciliados no navegador porque o fallback
              // ESPN ganhou apenas na qualidade das estatísticas.
              direct.__fdgLiveFacts = envelope.data.__fdgLiveFacts || null;
              direct.__fdgLiveFactsIntegrity = direct.__fdgLiveFacts?.integrity || null;
              direct.__fdgLiveMeta = {
                statsProvider: "espn-direct-fresh",
                statsCoverage: { minPerTeam: directRows.length, maxPerTeam: directRows.length },
                statsQuality: directRows.length >= 17 ? "COMPLETE" : directRows.length >= 14 ? "GOOD" : directRows.length >= 10 ? "DEGRADED" : "CRITICAL",
                statsTargetMinPerTeam: 10,
                statsBestKnownApplied: false,
                cacheStatus: "direct-fresh",
                stale: false,
                ageMs: 0,
                observedState: "in",
                espnOnly: true
              };
              return direct;
            }
          } catch (_) {
            // A camada multi-superfície do Worker permanece como fonte ESPN.
          }
        }
      }
      return envelope.data;
    } catch (error) {
      if (isAbortError(error)) throw error;
      gatewayError = error;
    }

    // Um ID documental só é válido no monitor; jamais consultar Summary ESPN com ele.
    if (!/^\d{5,15}$/.test(eventId)) throw gatewayError || new Error("Evento documental sem dados do monitor");
    try {
      const directUrl = ESPN_API_ROOT + "/" + encodeURIComponent(league) + "/summary?event=" + encodeURIComponent(eventId) + "&_=" + Date.now();
      const direct = await fetchJson(directUrl, {
        timeoutMs: DIRECT_ESPN_FALLBACK_TIMEOUT_MS,
        signal: options.signal || undefined
      });
      if (direct && typeof direct === "object") {
        const previousFacts = state.resumoPorId[eventId] && state.resumoPorId[eventId].__fdgLiveFacts;
        const previousIntegrity = previousFacts && previousFacts.integrity || {};
        const sameScore = Number(previousIntegrity.expectedHome) === expectedHome && Number(previousIntegrity.expectedAway) === expectedAway;
        if (sameScore && previousFacts?.integrity?.mathematicallyValid !== false) {
          direct.__fdgLiveFacts = previousFacts;
          direct.__fdgLiveFactsIntegrity = previousIntegrity;
        }
        direct.__fdgLiveMeta = { statsProvider: "espn-direct", canonicalFactsPreserved: sameScore };
      }
      return direct;
    } catch (directError) {
      if (isAbortError(directError)) throw directError;
      const parts = [];
      if (gatewayError) parts.push("gateway: " + (gatewayError.message || String(gatewayError)));
      parts.push("direta: " + (directError && directError.message ? directError.message : String(directError)));
      throw new Error("Summary ESPN indisponível após gateway e fallback direto (" + parts.join(" | ") + ")");
    }
  }

  function youtubeVideoId(value) {
    try {
      const raw = String(value || "").trim();
      if (/^[A-Za-z0-9_-]{11}$/.test(raw)) return raw;
      const url = new URL(raw, window.location.href);
      const host = url.hostname.toLowerCase();
      if (host === "youtu.be" || host === "www.youtu.be") {
        const id = url.pathname.replace(/^\//, "").split("/")[0];
        return /^[A-Za-z0-9_-]{11}$/.test(id) ? id : "";
      }
      if (host !== "youtube.com" && host !== "www.youtube.com" && !host.endsWith(".youtube.com")) return "";
      const parts = url.pathname.replace(/^\//, "").split("/").filter(Boolean);
      let id = url.searchParams.get("v") || "";
      if (!id && parts.length >= 2 && ["live", "embed", "shorts"].includes(parts[0])) id = parts[1];
      return /^[A-Za-z0-9_-]{11}$/.test(id) ? id : "";
    } catch (_) {
      return "";
    }
  }

  function safeYouTubeUrl(value) {
    const id = youtubeVideoId(value);
    return id ? "https://www.youtube.com/watch?v=" + id : "";
  }

  function sourceIsCaze(value) {
    const raw = String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    return raw.includes("cazetv") || raw.includes("caze tv") || raw === "caze" || raw === "cazetv";
  }

  function sourceIsSbt(value) {
    const raw = String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
    return raw === "sbt" || raw === "sbt_sports" || raw.includes("sbt sports") || raw === "+sbt";
  }

  function sourceDisplayName(principal) {
    if (!principal) return "YouTube";
    if (principal.nome) return String(principal.nome);
    if (sourceIsCaze(principal.fonte) || sourceIsCaze(principal.canal)) return "CazéTV";
    if (sourceIsSbt(principal.fonte) || sourceIsSbt(principal.canal)) return "SBT";
    if (String(principal.fonte || "").toLowerCase() === "getv") return "GE TV";
    return String(principal.canal || principal.fonte || "YouTube");
  }

  function normalizedTransmissionText(value) {
    return String(value || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  }

  function isRejectedTransmissionTitle(value) {
    const raw = normalizedTransmissionText(value);
    if (!raw) return true;
    const blockedFragments = [
      "aquecimento", "esquenta", "pre-jogo", "pre jogo", "pre-game", "pregame",
      "pos-jogo", "pos jogo", "post-game", "postgame", "melhores momentos", "highlights",
      "watchalong", "watch party", "react", "reaction", "coletiva", "podcast",
      "radio", "narracao", "narração", "sem imagens", "sem imagem", "audio apenas", "áudio apenas",
      "lances em tempo real", "lances ao vivo", "lance a lance", "tempo real sem imagens",
      "noche de copa", "programa esportivo", "compacto"
    ];
    return blockedFragments.some((term) => raw.includes(normalizedTransmissionText(term)))
      || /\blances?\s+(?:em\s+tempo\s+real|ao\s+vivo)\b/.test(raw)
      || /\blance\s+a\s+lance\b/.test(raw);
  }

  function providerKeyForPrincipal(principal) {
    if (!principal) return "";
    if (sourceIsCaze(principal.fonte) || sourceIsCaze(principal.nome) || sourceIsCaze(principal.canal)) return "cazetv";
    if (sourceIsSbt(principal.fonte) || sourceIsSbt(principal.nome) || sourceIsSbt(principal.canal)) return "sbt";
    if (String(principal.fonte || "").toLowerCase() === "getv" || normalizedTransmissionText(principal.nome || principal.canal).includes("ge tv")) return "getv";
    return "";
  }

  function canonicalTvAllowsPrincipal(game, principal) {
    const tvEntry = transmissionEntryForGame(game, state.transmissoesTv);
    const canais = tvEntry && Array.isArray(tvEntry.canais) ? tvEntry.canais.filter(Boolean) : [];
    // Uma grade confirmada é autoridade negativa também: se ela existe e lista
    // Premiere/SporTV, um player GE TV/Cazé/SBT preservado em cache não pode aparecer.
    const authoritative = !!(tvEntry && canais.length && (tvEntry.estavel === true || String(tvEntry.confianca || "").toLowerCase() === "confirmado"));
    if (!authoritative) return true;
    const providerKey = providerKeyForPrincipal(principal);
    if (!providerKey) return false;
    return canais.some((canal) => {
      const provider = providerForChannel(canal);
      return !!provider && provider.key === providerKey;
    });
  }

  function sanitizeLivePrincipal(principal, game) {
    if (!principal || typeof principal !== "object") return null;
    const title = principal.titulo || principal.title || "";
    if (String(principal.video_id || "") === "Co2aqgVd5qk" || isRejectedTransmissionTitle(title)) return null;
    const clean = Object.assign({}, principal);
    const providerKey = providerKeyForPrincipal(clean);
    const titleN = normalizedTransmissionText(title);
    // GE TV só é tratada como transmissão integral quando o título fala em
    // imagens/jogo completo OU a grade canônica confirmada lista GE TV.
    if (providerKey === "getv") {
      const explicitFullVideo = titleN.includes("com imagens") || titleN.includes("transmissao completa") || titleN.includes("jogo completo");
      if (!explicitFullVideo && !canonicalTvAllowsPrincipal(game, clean)) return null;
    }
    // CazéTV/SBT podem não usar "com imagens" no título, mas precisam ser uma
    // live da partida e jamais conteúdo editorial periférico.
    if ((providerKey === "cazetv" || providerKey === "sbt") && !titleN.includes("ao vivo") && !canonicalTvAllowsPrincipal(game, clean)) return null;
    if (game && !canonicalTvAllowsPrincipal(game, clean)) return null;
    if (sourceIsCaze(clean.fonte) || sourceIsCaze(clean.nome) || sourceIsCaze(clean.canal)) clean.embeddable = false;
    return clean;
  }

  function sanitizeTransmissionMap(source) {
    const out = {};
    for (const [key, entry] of Object.entries(source && typeof source === "object" ? source : {})) {
      if (!entry || typeof entry !== "object") continue;
      // Aqui ainda não há game normalizado; aplica apenas as travas textuais.
      const principal = sanitizeLivePrincipal(entry.principal, null);
      if (!principal) continue;
      out[key] = Object.assign({}, entry, { principal });
    }
    return out;
  }

  let liveMediaModal = null;
  let liveMediaFocus = null;
  let liveMediaOverflow = "";

  function closeLiveMedia() {
    if (!liveMediaModal) return;
    const iframe = liveMediaModal.querySelector("iframe");
    if (iframe) iframe.src = "about:blank";
    liveMediaModal.remove();
    liveMediaModal = null;
    document.body.style.overflow = liveMediaOverflow;
    if (liveMediaFocus && document.body.contains(liveMediaFocus)) liveMediaFocus.focus();
    liveMediaFocus = null;
  }

  function openLiveMedia(button) {
    const videoId = youtubeVideoId(button && button.dataset ? button.dataset.videoId : "");
    if (!videoId) return;
    closeLiveMedia();
    liveMediaFocus = button;
    liveMediaOverflow = document.body.style.overflow;
    const title = String(button.dataset.videoTitle || "Transmissão oficial").trim();
    const source = String(button.dataset.videoSource || "YouTube").trim();
    if (sourceIsCaze(source)) {
      window.open("https://www.youtube.com/watch?v=" + encodeURIComponent(videoId), "_blank", "noopener,noreferrer");
      return;
    }
    const modal = document.createElement("div");
    modal.className = "live-media-modal";
    modal.setAttribute("role", "dialog");
    modal.setAttribute("aria-modal", "true");
    modal.setAttribute("aria-labelledby", "live-media-title");
    modal.innerHTML = '<section class="live-media-card"><header class="live-media-header"><strong id="live-media-title"></strong><button type="button" class="live-media-close" aria-label="Fechar transmissão">×</button></header><div class="live-media-frame"><iframe loading="eager" allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share" referrerpolicy="strict-origin-when-cross-origin" allowfullscreen></iframe></div><footer class="live-media-footer"></footer></section>';
    modal.querySelector("#live-media-title").textContent = title;
    modal.querySelector(".live-media-footer").textContent = "Transmissão oficial: " + source + " · reproduzida dentro do Fórmula do Gol.";
    const iframe = modal.querySelector("iframe");
    iframe.title = title;
    iframe.src = "https://www.youtube-nocookie.com/embed/" + encodeURIComponent(videoId) + "?autoplay=1&rel=0&playsinline=1";
    modal.addEventListener("click", (event) => {
      if (event.target === modal || event.target.closest(".live-media-close")) closeLiveMedia();
    });
    liveMediaModal = modal;
    document.body.style.overflow = "hidden";
    document.body.appendChild(modal);
    modal.querySelector(".live-media-close").focus();
  }

  function safeOfficialUrl(value) {
    try {
      const url = new URL(String(value || ""), window.location.href);
      if (url.protocol !== "https:" || !OFFICIAL_HOSTS.has(url.hostname.toLowerCase())) return "";
      return url.href;
    } catch (_) {
      return "";
    }
  }

  const TRANSMISSION_CACHE_YT = archiveContext ? "br2026_transmissoes_youtube_v4" : "br2027_transmissoes_youtube_v4";
  const TRANSMISSION_CACHE_TV = archiveContext ? "br2026_transmissoes_tv_v1" : "br2027_transmissoes_tv_v1";

  function cachedTransmissionMap(key) {
    try {
      const raw = localStorage.getItem(key);
      const parsed = raw ? JSON.parse(raw) : null;
      return parsed && typeof parsed === "object" ? parsed : {};
    } catch (_) {
      return {};
    }
  }

  function saveTransmissionMap(key, value) {
    try {
      if (value && typeof value === "object") localStorage.setItem(key, JSON.stringify(value));
      else localStorage.removeItem(key);
    } catch (_) {}
  }

  async function loadTransmissions() {
    const previousYoutube = state.transmissoes && Object.keys(state.transmissoes).length
      ? state.transmissoes
      : cachedTransmissionMap(TRANSMISSION_CACHE_YT);
    const previousTv = state.transmissoesTv && Object.keys(state.transmissoesTv).length
      ? state.transmissoesTv
      : cachedTransmissionMap(TRANSMISSION_CACHE_TV);

    const [youtubeResult, manualResult, tvResult] = await Promise.allSettled([
      fetchJson("dados-br/transmissoes-aovivo.json?t=" + Date.now()),
      fetchJson("dados-br/transmissoes-aovivo-manual.json?t=" + Date.now()),
      fetchJson("dados-br/transmissoes-tv.json?t=" + Date.now())
    ]);

    const automatic = youtubeResult.status === "fulfilled" && youtubeResult.value && youtubeResult.value.jogos && typeof youtubeResult.value.jogos === "object"
      ? youtubeResult.value.jogos
      : {};
    const manual = manualResult.status === "fulfilled" && manualResult.value && manualResult.value.jogos && typeof manualResult.value.jogos === "object"
      ? manualResult.value.jogos
      : {};
    const tv = tvResult.status === "fulfilled" && tvResult.value && tvResult.value.jogos && typeof tvResult.value.jogos === "object"
      ? tvResult.value.jogos
      : {};

    // O arquivo publicado é autoritativo quando foi carregado com sucesso.
    // Não fazemos union com cache antigo: essa estratégia ressuscitava players
    // de aquecimento já removidos do JSON atual. Cache só é fallback de rede.
    const automaticLoaded = youtubeResult.status === "fulfilled" && youtubeResult.value && youtubeResult.value.jogos && typeof youtubeResult.value.jogos === "object";
    const manualLoaded = manualResult.status === "fulfilled" && manualResult.value && manualResult.value.jogos && typeof manualResult.value.jogos === "object";
    const baseYoutube = automaticLoaded ? automatic : previousYoutube;
    const mergedYoutube = Object.assign({}, baseYoutube, manualLoaded ? manual : {});
    state.transmissoes = sanitizeTransmissionMap(mergedYoutube);

    const tvLoaded = tvResult.status === "fulfilled" && tvResult.value && tvResult.value.jogos && typeof tvResult.value.jogos === "object";
    state.transmissoesTv = tvLoaded ? tv : previousTv;
    saveTransmissionMap(TRANSMISSION_CACHE_YT, state.transmissoes);
    saveTransmissionMap(TRANSMISSION_CACHE_TV, state.transmissoesTv);
  }

  function transmissionEntryForGame(game, source) {
    if (!game || !source) return null;
    const direct = game.id && source[String(game.id)];
    if (direct) return direct;
    if (game.id) {
      const byEventId = Object.values(source).find((item) => item && String(item.event_id || "") === String(game.id));
      if (byEventId) return byEventId;
    }
    const wanted = teamKey(game.home && game.home.nome, game.away && game.away.nome);
    const gameDate = game.date ? dateKey(game.date) : "";
    for (const item of Object.values(source)) {
      if (!item || typeof item !== "object") continue;
      if (teamKey(item.mandante, item.visitante) !== wanted) continue;
      const itemDate = parseDate(item.data_iso);
      if (!gameDate || !itemDate || dateKey(itemDate) === gameDate) return item;
    }
    return null;
  }

  function transmissionForGame(game) {
    const entry = transmissionEntryForGame(game, state.transmissoes);
    const principal = entry && sanitizeLivePrincipal(entry.principal, game);
    if (!entry || !principal) return null;
    return Object.assign({}, entry, { principal });
  }

  function providerForChannel(channel) {
    const wanted = norm(channel);
    if (!wanted) return null;
    for (const [key, provider] of Object.entries(PROVIDERS)) {
      if (provider.aliases.some((alias) => wanted.includes(norm(alias)) || norm(alias).includes(wanted))) {
        return { key, ...provider };
      }
    }
    return null;
  }

  function channelsFromText(value) {
    const text = String(value || "").trim();
    if (!text) return [];
    const found = [];
    for (const provider of Object.values(PROVIDERS)) {
      if (provider.aliases.some((alias) => norm(text).includes(norm(alias)))) found.push(provider.label);
    }
    if (found.length) return Array.from(new Set(found));
    return Array.from(new Set(text.split(/\s*(?:\/|,|;|\be\b)\s*/i).map((x) => x.trim()).filter(Boolean)));
  }

  function closedTransmissionForGame(game) {
    const manual = transmissionEntryForGame(game, state.transmissoesTv);
    if (manual) return manual;
    const canais = channelsFromText(game && game.transmissao);
    return canais.length ? { canais, origem: "ESPN" } : null;
  }

  function transmissionLabel(game) {
    const yt = transmissionForGame(game);
    const principal = yt && yt.principal;
    if (principal && safeYouTubeUrl(principal.url)) return sourceDisplayName(principal);
    const closed = closedTransmissionForGame(game);
    const canais = closed && Array.isArray(closed.canais) ? closed.canais.filter(Boolean) : [];
    return canais.join(" / ");
  }

  function renderClosedTransmission(game) {
    const entry = closedTransmissionForGame(game);
    if (!entry) return "";
    const canais = Array.isArray(entry.canais) ? entry.canais.filter(Boolean) : [];
    if (!canais.length) return "";

    const exact = transmissionForGame(game);
    const exactPrincipal = exact && exact.principal;
    const exactProvider = exactPrincipal
      ? (sourceIsCaze(exactPrincipal.fonte) || sourceIsCaze(exactPrincipal.nome)
          ? "cazetv"
          : (sourceIsSbt(exactPrincipal.fonte) || sourceIsSbt(exactPrincipal.nome)
              ? "sbt"
              : (String(exactPrincipal.fonte || "").toLowerCase() === "getv" ? "getv" : "")))
      : "";

    const links = [];
    const seen = new Set();
    const addLink = (label, value) => {
      const url = safeOfficialUrl(value);
      const key = norm(label) + "|" + url;
      if (!url || seen.has(key) || links.length >= 3) return;
      seen.add(key);
      links.push({ label: String(label || "Acessar"), url });
    };
    const isGenericDuplicateOfExact = (label) => {
      if (!exactProvider) return false;
      const provider = providerForChannel(label);
      return !!(provider && provider.key === exactProvider);
    };

    for (const item of (Array.isArray(entry.links) ? entry.links : [])) {
      if (!isGenericDuplicateOfExact(item.label || item.nome)) addLink(item.label, item.url);
    }
    // O backend publica acessos oficiais em `acessos` (ex.: Paramount+).
    // Quando já existe o vídeo EXATO da GE TV/SBT/CazéTV, omitimos o link genérico
    // do canal para não competir com o player/link específico mostrado acima.
    for (const item of (Array.isArray(entry.acessos) ? entry.acessos : [])) {
      const label = item.nome || item.label || "Acessar";
      if (!isGenericDuplicateOfExact(label)) addLink(label, item.url);
    }
    for (const canal of canais) {
      const provider = providerForChannel(canal);
      if (provider && provider.key === exactProvider) continue;
      for (const item of ((provider && provider.links) || [])) addLink(item.label, item.url);
    }

    const buttons = links.length
      ? '<div class="live-provider-actions">' + links.map((item) => '<a class="live-provider-button" href="' + esc(item.url) + '" target="_blank" rel="noopener noreferrer">' + esc(item.label) + '</a>').join("") + '</div>'
      : '<div class="live-provider-no-link">Consulte o aplicativo ou a operadora da sua assinatura.</div>';

    return '<aside class="live-provider-card" aria-label="Onde assistir"><div class="live-provider-heading"><span class="live-provider-icon">📺</span><div><span class="live-provider-kicker">Onde assistir</span><strong>' + esc(canais.join(" / ")) + '</strong></div></div>' +
      '<p>Acesso sujeito à assinatura do serviço escolhido.</p>' + buttons + '</aside>';
  }

  function renderTransmission(game) {
    const entry = transmissionForGame(game);
    const principal = entry && entry.principal;
    const rawVideoId = principal ? youtubeVideoId(principal.video_id || principal.url) : "";
    const principalUrl = principal && principal.url ? safeOfficialUrl(principal.url) : "";
    const url = rawVideoId
      ? (principalUrl && youtubeVideoId(principalUrl) === rawVideoId ? principalUrl : "https://www.youtube.com/watch?v=" + rawVideoId)
      : "";
    let youtube = "";
    if (rawVideoId && principal) {
      const sourceName = sourceDisplayName(principal);
      const liveNow = String(principal.status || "").toLowerCase() === "live";
      const kickoff = game.date instanceof Date ? game.date.getTime() : NaN;
      const preLive = !liveNow && String(principal.status || "").toLowerCase() === "upcoming" && isFinite(kickoff) && Date.now() < kickoff && Date.now() >= kickoff - 60 * 60000;
      const liveStyle = liveNow || preLive;
      const finished = gameState(game).key === "post";
      const isCaze = sourceIsCaze(principal.fonte) || sourceIsCaze(sourceName);
      const label = finished
        ? "▶ Rever na " + sourceName
        : (isCaze
            ? (liveNow ? "▶ Assistir ao vivo na CazéTV" : (preLive ? "▶ Assistir em breve na CazéTV" : "▶ Assistir na CazéTV"))
            : (liveNow ? "AO VIVO na " + sourceName : (preLive ? "AO VIVO em breve na " + sourceName : "▶ Assistir na " + sourceName)));
      const note = finished
        ? "Transmissão oficial encerrada no YouTube"
        : (liveNow ? "Transmissão oficial ao vivo no YouTube" : (preLive ? "A bola rola em breve — transmissão oficial no YouTube" : "Transmissão oficial programada no YouTube"));
      // Só abre iframe quando o backend confirmou explicitamente status.embeddable=true.
      // Isso evita inventar suporte a embed para SBT (ou qualquer outro canal).
      const externalOnly = isCaze || principal.embeddable !== true;
      if (externalOnly) {
        youtube = '<div class="live-stream-area"><a class="live-stream-button ' + (liveStyle ? "is-live" : "") + '" href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + esc(label) + '</a><div class="live-stream-note">' + esc(note) + ' · link oficial exato</div></div>';
      } else {
        youtube = '<div class="live-stream-area"><button type="button" class="live-stream-button live-embed-open ' + (liveStyle ? "is-live" : "") + '" data-video-id="' + esc(rawVideoId) + '" data-video-title="' + esc((game.home && game.home.nome || "") + " x " + (game.away && game.away.nome || "")) + '" data-video-source="' + esc(sourceName) + '">' + esc(label) + '</button><div class="live-stream-note">' + esc(note) + ' · abre aqui no site</div></div>';
      }
    }
    const closed = renderClosedTransmission(game);
    // CazéTV nunca é embed. GE TV e SBT só abrem player interno quando
    // status.embeddable=true foi confirmado pelo YouTube; caso contrário usam o link exato externo.
    if (principal && (sourceIsCaze(principal.fonte) || sourceIsCaze(principal.nome))) return closed + youtube;
    return youtube + closed;
  }

  async function loadProbabilityDataset() {
    // Fonte canônica da Execução 1: contém V/E/D e taxas de gols por partida.
    const primary = await fetchJson("dados-br/probabilidades-jogos.json?t=" + Date.now()).catch(() => null);
    if (primary && primary.temporada === currentSeason && selectedDivision === "A" && primary.status === "ok" && Array.isArray(primary.jogos)) return primary;

    // Fallback operacional: evita perder a informação durante uma publicação
    // parcial, usando o arquivo geral do AF-Previsão no mesmo formato básico.
    const fallback = await fetchJson("dados-br/probabilidades-brasileirao.json?t=" + Date.now()).catch(() => null);
    if (fallback && fallback.temporada === currentSeason && selectedDivision === "A" && Array.isArray(fallback.partidas_restantes)) {
      return { status: "ok", jogos: fallback.partidas_restantes };
    }
    return null;
  }

  async function loadLocal() {
    const [agenda, eventos] = await Promise.all([
      fetchJson("dados-br/agenda-clubes-br.json?t=" + Date.now()),
      fetchJson("espn_eventos.json?t=" + Date.now()).catch(() => ({ eventos: [] }))
    ]);
    state.agenda = localGamesFromJson(agenda).filter((g) => !g.dataDefinir && g.date && visibleInSeason(g));
    state.eventosLocais = (eventos.eventos || []).slice();
    if (!state.probabilidadesJogos) {
      loadProbabilityDataset().then((probabilidades) => {
        state.probabilidadesJogos = probabilidades;
        const selected = currentSelectedGame();
        if (selected) renderMain(selected, state.resumoPorId[String(selected.id)] || null, allGames());
      }).catch(() => {});
    }
    for (const item of state.eventosLocais) {
      const key = String(item && item.event_id || "");
      const finalizado = parseDate(item && item.finalizado_em);
      if (key && finalizado && isReliableFinalFlatEvent(item)) state.finalizadosEm[key] = finalizado.getTime();
      else if (key) delete state.finalizadosEm[key];
    }
    saveFinalTimes();
  }

  function finalizadoLocalParaJogo(game) {
    if (!game) return 0;
    const direct = state.eventosLocais.find((item) => String(item && item.event_id || "") === String(game.id || ""));
    if (direct && isReliableFinalFlatEvent(direct)) {
      const parsed = parseDate(direct.finalizado_em);
      if (parsed) return parsed.getTime();
    }
    return game.finalizadoEm instanceof Date ? game.finalizadoEm.getTime() : 0;
  }

  function estimarFinalizadoEm(game, now) {
    const inicio = game && game.date instanceof Date ? game.date.getTime() : NaN;
    if (!Number.isFinite(inicio)) return now;
    const raw = String((game && (game.detail || game.clock)) || "");
    const m = raw.match(/(\d{1,3})\s*['’]?\s*(?:\+\s*(\d+))?/);
    const duracaoMin = m
      ? Math.max(90, Number(m[1] || 90)) + Number(m[2] || 0) + 18
      : 115;
    // Tempo jogado + intervalo + pequena margem operacional. É estável entre
    // reloads e impede que um deploy dê nova sobrevida a uma partida antiga.
    return Math.min(now, inicio + duracaoMin * 60000);
  }

  async function loadScoreboard() {
    const now = new Date();
    const ini = compactDate(new Date(now.getTime() - 24 * 3600 * 1000));
    const fim = compactDate(new Date(now.getTime() + 2 * 24 * 3600 * 1000));
    const leagues = new Map();
    const windowStart = now.getTime() - 24 * 3600 * 1000;
    const windowEnd = now.getTime() + 2 * 24 * 3600 * 1000;
    state.agenda.forEach((game) => {
      const kickoff = game.date instanceof Date ? game.date.getTime() : NaN;
      const isRequested = Boolean(state.selecionado && String(game.id || "") === String(state.selecionado));
      if (!isRequested && (!Number.isFinite(kickoff) || kickoff < windowStart || kickoff > windowEnd)) return;
      const league = game.espnLeague || DEFAULT_LEAGUE;
      if (!leagues.has(league)) leagues.set(league, []);
      leagues.get(league).push(game);
    });

    const leagueEntries = Array.from(leagues.entries());
    const requests = leagueEntries.map(async ([league, localGames]) => {
      const result = await fetchScoreboardPayload(league, ini + "-" + fim);
      const data = result.data || { events: [] };
      const fetchedAt = Number(result.fetchedAt || Date.now());
      const games = (data.events || []).map((event) => {
        const eventId = String(event && event.id || "");
        const local = localGames.find((game) => String(game.id || "") === eventId) || null;
        const leagueMeta = LEAGUE_META[league] || {};
        const baseMeta = local || {
          espnLeague: league,
          competitionKey: leagueMeta.competitionKey || "",
          competitionName: leagueMeta.competitionName || "",
          competitionShort: leagueMeta.competitionShort || "",
          probabilitiesAvailable: league === DEFAULT_LEAGUE
        };
        return normalizeEvent(event, Object.assign({}, baseMeta, { sourceFetchedAt: fetchedAt }));
      }).filter(Boolean);
      return {
        league,
        fetchedAt,
        games,
        degraded: result.stale === true,
        source: result.source || "",
        transport: result.transport || "",
        cacheStatus: result.cacheStatus || "",
        detail: result.detail || ""
      };
    });

    const settled = await Promise.allSettled(requests);
    const successfulLeagues = new Set();
    const failedLeagues = new Set();
    const freshNormalized = [];
    let latestSuccessAt = 0;
    let firstFailure = null;

    settled.forEach((result, index) => {
      const league = leagueEntries[index] && leagueEntries[index][0];
      if (!league) return;
      if (result.status === "fulfilled") {
        successfulLeagues.add(league);
        latestSuccessAt = Math.max(latestSuccessAt, Number(result.value.fetchedAt || 0));
        state.espnSuccessByLeague[league] = Number(result.value.fetchedAt || Date.now());
        if (result.value.degraded) {
          state.espnFailureByLeague[league] = {
            at: Date.now(),
            message: result.value.detail || "Gateway ESPN usando último snapshot válido",
            stale: true,
            transport: result.value.transport || "gateway"
          };
        } else {
          delete state.espnFailureByLeague[league];
        }
        freshNormalized.push(...(result.value.games || []));
      } else {
        failedLeagues.add(league);
        const reason = result.reason && result.reason.message ? result.reason.message : String(result.reason || "Falha ESPN");
        state.espnFailureByLeague[league] = { at: Date.now(), message: reason };
        if (!firstFailure) firstFailure = result.reason;
      }
    });

    if (leagueEntries.length && !successfulLeagues.size) {
      if (firstFailure && isAbortError(firstFailure)) throw firstFailure;
      throw firstFailure || new Error("ESPN indisponível para as competições consultadas");
    }

    const normalized = freshNormalized
      .filter((game) => directGameIsEligible(game))
      .map(mergeLocal);

    // Uma falha isolada de uma competição não pode apagar o último placar válido
    // dessa mesma competição. Preservamos apenas esses registros e marcamos a fonte
    // como defasada na interface até a ESPN responder novamente.
    const preserved = state.diretos.filter((game) => failedLeagues.has(String(game.espnLeague || DEFAULT_LEAGUE)));
    const nextDiretos = normalized.slice();
    for (const oldGame of preserved) {
      if (!nextDiretos.some((game) => sameFixture(game, oldGame))) nextDiretos.push(oldGame);
    }

    for (const game of normalized) {
      const key = String(game.id || teamKey(game.home && game.home.nome, game.away && game.away.nome));
      if (!key) continue;
      if (isReliableFinalGame(game)) {
        const stable = finalizadoLocalParaJogo(game);
        if (stable > 0) state.finalizadosEm[key] = stable;
        else if (!state.finalizadosEm[key]) state.finalizadosEm[key] = estimarFinalizadoEm(game, Date.now());
      } else {
        delete state.finalizadosEm[key];
      }
    }
    for (const key of Object.keys(state.finalizadosEm)) {
      if (Date.now() - state.finalizadosEm[key] > 12 * 3600000) delete state.finalizadosEm[key];
    }
    saveFinalTimes();
    state.diretos = nextDiretos;
    if (latestSuccessAt > 0) state.ultimoSucessoEspn = new Date(latestSuccessAt);

    return {
      requestedLeagues: leagueEntries.map(([league]) => league),
      successfulLeagues: Array.from(successfulLeagues),
      failedLeagues: Array.from(failedLeagues),
      latestSuccessAt
    };
  }

  function sameFixture(a, b) {
    if (!a || !b || !a.home || !a.away || !b.home || !b.away) return false;
    if (a.id && b.id && String(a.id) === String(b.id)) return true;
    if (teamKey(a.home.nome, a.away.nome) !== teamKey(b.home.nome, b.away.nome)) return false;

    // A ESPN e a agenda local podem usar IDs diferentes para o mesmo jogo,
    // especialmente em partidas adiadas/remarcadas. Nesses casos, a combinação
    // clubes + data/rodada é a identidade mais confiável.
    if (a.date instanceof Date && b.date instanceof Date) {
      const diff = Math.abs(a.date.getTime() - b.date.getTime());
      if (dateKey(a.date) === dateKey(b.date) || diff <= 12 * 3600000) return true;
    }
    if (a.rodada && b.rodada && Number(a.rodada) === Number(b.rodada)) return true;
    return false;
  }

  function mergeGameRecords(a, b) {
    const espn = a && a.source === "espn" ? a : (b && b.source === "espn" ? b : null);
    const primary = espn || b || a;
    const secondary = primary === a ? b : a;
    if (!secondary) return primary;

    return {
      ...secondary,
      ...primary,
      id: primary.id || secondary.id,
      rodada: primary.rodada || secondary.rodada,
      date: (a?.officialKickoff || b?.officialKickoff) && primary.state !== "in" && primary.state !== "post"
        ? (a?.officialKickoff ? a.date : b.date) : (primary.date || secondary.date),
      dataIso: (a?.officialKickoff || b?.officialKickoff) && primary.state !== "in" && primary.state !== "post"
        ? (a?.officialKickoff ? a.dataIso : b.dataIso) : (primary.dataIso || secondary.dataIso),
      officialKickoff: a?.officialKickoff === true || b?.officialKickoff === true,
      detail: primary.detail || secondary.detail,
      clock: primary.clock || secondary.clock,
      venue: primary.venue || secondary.venue,
      transmissao: primary.transmissao || secondary.transmissao,
      finalizadoEm: primary.finalizadoEm || secondary.finalizadoEm || null,
      home: { ...secondary.home, ...primary.home, escudo: primary.home.escudo || secondary.home.escudo },
      away: { ...secondary.away, ...primary.away, escudo: primary.away.escudo || secondary.away.escudo },
      competitionKey: primary.competitionKey || secondary.competitionKey || "brasileirao",
      competitionName: primary.competitionName || secondary.competitionName || "Campeonato Brasileiro Série A",
      competitionShort: primary.competitionShort || secondary.competitionShort || "Brasileirão",
      espnLeague: primary.espnLeague || secondary.espnLeague || DEFAULT_LEAGUE,
      fase: primary.fase || secondary.fase || "",
      perna: primary.perna || secondary.perna || 0,
      confronto_id: primary.confronto_id || secondary.confronto_id || "",
      partida_numero: primary.partida_numero || secondary.partida_numero || primary.perna || secondary.perna || 0,
      partidas_total: primary.partidas_total || secondary.partidas_total || 0,
      agregado_disponivel: primary.agregado_disponivel === true || secondary.agregado_disponivel === true,
      agregado_mandante: primary.agregado_disponivel === true ? Number(primary.agregado_mandante || 0) : Number(secondary.agregado_mandante || 0),
      agregado_visitante: primary.agregado_disponivel === true ? Number(primary.agregado_visitante || 0) : Number(secondary.agregado_visitante || 0),
      probabilitiesAvailable: primary.probabilitiesAvailable === true || secondary.probabilitiesAvailable === true
    };
  }

  function allGames() {
    const merged = [];
    const upsert = (game) => {
      if (!game || !game.home || !game.away || !visibleInSeason(game)) return;
      const index = merged.findIndex((item) => sameFixture(item, game));
      if (index < 0) merged.push(game);
      else merged[index] = mergeGameRecords(merged[index], game);
    };

    state.agenda.forEach(upsert);
    state.diretos.filter(visibleInSeason).forEach((g) => upsert(mergeLocal(g)));
    return merged;
  }

  function isPostponed(g) {
    return g.adiado && (!g.date || /adiad|postpon|data a definir/i.test(g.detail || ""));
  }

  function finalRetentionMs(game) {
    return game && game.competitionKey === "brasileirao"
      ? FINAL_RETENTION_BR_MS
      : FINAL_RETENTION_OTHER_MS;
  }

  function finalTimestamp(game) {
    if (!game) return 0;
    const key = String(game.id || teamKey(game.home && game.home.nome, game.away && game.away.nome));
    return Number(state.finalizadosEm[key] || 0);
  }

  function isRecentlyFinished(game, now = Date.now()) {
    if (!isReliableFinalGame(game, now)) return false;
    const endedAt = finalTimestamp(game);
    if (!(endedAt > 0)) return false;
    const age = now - endedAt;
    return age >= 0 && age <= finalRetentionMs(game);
  }

  function isStartingWindow(game, now = Date.now()) {
    if (!game || gameState(game).key !== "pre" || isPostponed(game) || !(game.date instanceof Date)) return false;
    const kickoff = game.date.getTime();
    return kickoff >= now - PRE_GAME_WINDOW_BEFORE_MS && kickoff <= now + PRE_GAME_WINDOW_AFTER_MS;
  }

  function priorityGames(games) {
    const now = Date.now();
    const live = games
      .filter((g) => gameState(g).key === "live")
      .sort((a, b) => (a.date || 0) - (b.date || 0));

    const starting = games
      .filter((g) => isStartingWindow(g, now))
      .sort((a, b) => a.date - b.date);

    const recent = games
      .filter((g) => isRecentlyFinished(g, now))
      .sort((a, b) => finalTimestamp(b) - finalTimestamp(a));

    // A faixa superior representa uma janela única de acompanhamento: jogos
    // em andamento, partidas prestes a começar (inclusive pequenos atrasos da
    // ESPN) e jogos recém-encerrados. No Brasileirão, o pós-jogo permanece por
    // 5 minutos; Copa do Brasil, Libertadores e Sul-Americana ficam por 1 hora,
    // pois esses resultados não possuem uma página própria no site.
    const activeWindow = [];
    const addUnique = (game) => {
      if (!game || activeWindow.some((item) => sameFixture(item, game))) return;
      activeWindow.push(game);
    };
    live.forEach(addUnique);
    starting.forEach(addUnique);
    recent.forEach(addUnique);
    if (activeWindow.length) return activeWindow.slice(0, 8);

    // Fora da janela ativa, mantém o comportamento anterior: apresenta apenas
    // o próximo horário disponível, sem poluir o seletor com toda a agenda.
    const future = games
      .filter((g) => gameState(g).key === "pre" && !isPostponed(g) && g.date && g.date.getTime() >= now - PRE_GAME_WINDOW_BEFORE_MS)
      .sort((a, b) => a.date - b.date);
    if (!future.length) return [];
    const first = future[0].date.getTime();
    return future.filter((g) => Math.abs(g.date.getTime() - first) <= 2 * 60000).slice(0, 8);
  }

  function chooseGame(games) {
    let priorities = priorityGames(games);
    const requested = state.selecionado
      ? games.find((g) => g.id && g.id === state.selecionado)
      : null;
    const requestedState = requested ? gameState(requested).key : "";
    const requestedEligible = requested && !isPostponed(requested) && (
      requestedState === "live" ||
      requestedState === "pre" ||
      (requestedState === "post" && isRecentlyFinished(requested))
    );
    const userPinned = state.selectionOrigin === "user" && requestedEligible;
    // Seleção automática nunca fica presa ao jogo futuro escolhido antes do
    // primeiro scoreboard. Assim que existem jogos IN, o primeiro deles é a
    // tela principal; apenas um clique/URL explícito fixa outra partida.
    let selected = userPinned ? requested : priorities[0] || (requestedEligible ? requested : null);
    if (selected && !priorities.some((g) => sameFixture(g, selected))) {
      priorities = [selected].concat(priorities).slice(0, 8);
    }
    if (selected && selected.id) state.selecionado = selected.id;
    else { state.selecionado = null; state.selectionOrigin = "auto"; }
    return { selected, priorities };
  }

  function clubHref(name) {
    const canonical = canon(name) || String(name || "").trim();
    const clubSlug = norm(canonical).replace(/\s+/g, "-");
    return "clubes.html#" + encodeURIComponent(clubSlug);
  }

  function teamLink(team, inner) {
    if (!team || team.serieA !== true) return '<div class="live-team-link is-static">' + inner + '</div>';
    return '<a class="live-team-link" href="' + esc(clubHref(team.nome)) + '" aria-label="Abrir página de ' + esc(team.nome) + '">' + inner + '</a>';
  }

  function teamLogo(team) {
    const fallback = "img/escudo-neutro.svg";
    const src = String(team && team.escudo || "");
    return '<img class="' + (src ? '' : 'is-neutral-shield') + '" src="' + esc(src || fallback) + '" alt="" loading="eager" onerror="this.onerror=null; this.src=\'img/escudo-neutro.svg\'; this.classList.add(\'is-neutral-shield\')">';
  }

  function clockMinute(g) {
    const raw = String((g && (g.clock || g.detail)) || "").trim();
    const match = raw.match(/^(\d{1,3})(?::\d{2})?(?:\+\d+)?(?:['’])?$/);
    return match ? Number(match[1]) : NaN;
  }

  // Detecta intervalo APENAS quando a ESPN confirma isso pelo shortDetail
  // ("HT"/"Halftime"/"Intervalo"), que é o campo canônico. STATUS_HALFTIME no
  // type.name só é aceito quando o shortDetail é vazio/genérico — assim um
  // STATUS_HALFTIME residual da ESPN não sobrescreve um minuto de jogo válido.
  function isHalftime(statusType, shortDetail) {
    const sd = String(shortDetail || "").trim();
    if (/^HT$/i.test(sd)) return true;
    if (/^half\s*time$/i.test(sd)) return true;
    if (/^intervalo$/i.test(sd)) return true;
    const name = String((statusType && statusType.name) || "").toUpperCase();
    if (name === "STATUS_HALFTIME") {
      // Aceita STATUS_HALFTIME só se o shortDetail não indica jogo rolando.
      // Se o shortDetail tem um minuto ("30'", "45+2'"), o jogo está andando.
      if (!sd) return true;
      if (/^\d+/.test(sd)) return false;
      return true;
    }
    return false;
  }

  // O estado pós-jogo só vale depois da validação temporal e do placar.
  function isFinished(g, statusType, shortDetail) {
    if (isReliableFinalGame(g)) return true;
    const name = String((statusType && statusType.name) || "").toUpperCase();
    const sd = String(shortDetail || "").trim();
    const explicitFinal = statusType && statusType.completed === true ||
      name === "STATUS_FULL_TIME" || name === "STATUS_FINAL" ||
      /^FT$/i.test(sd) || /^full\s*time$/i.test(sd);
    if (!explicitFinal || !g) return false;
    return reliableFinalSignal({
      state: "post",
      completed: statusType && statusType.completed === true,
      date: g.date,
      statusText: [name, sd, g.detail, g.clock].filter(Boolean).join(" "),
      homeScore: g.home && g.home.score,
      awayScore: g.away && g.away.score
    });
  }

  function gameState(g) {
    const statusType = g && g.raw && g.raw.status && g.raw.status.type;
    const shortDetail = statusType && statusType.shortDetail;
    const text = [g && g.detail, statusType && statusType.name, statusType && statusType.description, statusType && statusType.detail, shortDetail].join(" ");
    if (/postpon|adiad/i.test(text)) return { key: "postponed", label: "Adiado" };
    if (/suspend/i.test(text)) return { key: "postponed", label: "Suspenso" };
    if (/cancel/i.test(text)) return { key: "postponed", label: "Cancelado" };
    // Fim de jogo tem prioridade sobre qualquer outra classificação.
    if (isFinished(g, statusType, shortDetail)) return { key: "post", label: "Encerrado" };
    if (g.state === "in") {
      if (isHalftime(statusType, shortDetail)) return { key: "live", label: "Intervalo" };
      return { key: "live", label: "Ao vivo" };
    }
    return { key: "pre", label: "Próximo jogo" };
  }

  // Igual ao Copa2026: confia no shortDetail da ESPN, que já entrega "30'",
  // "45+2'", "HT", "FT" prontos. g.detail = displayClock || shortDetail (ver
  // normalizeEvent), então já é a fonte certa para exibir.
  function statusText(g) {
    const s = gameState(g);
    if (s.key === "live") {
      if (s.label === "Intervalo") return "Intervalo";
      return g.detail || g.clock || "Ao vivo";
    }
    if (s.key === "post") return "Fim de jogo";
    if (s.key === "postponed") return s.label;
    return g.date ? formatDateTime(g.date) : "Horário a definir";
  }

  function probabilityRowForGame(game) {
    if (!game || game.competitionKey !== "brasileirao" || game.probabilitiesAvailable !== true) return null;
    const data = state.probabilidadesJogos;
    const rows = data && Array.isArray(data.jogos) ? data.jogos : [];
    if (!game || !rows.length) return null;

    const id = String(game.id || "");
    let row = id ? rows.find((item) => String(item && item.event_id || "") === id) : null;
    if (!row) {
      const key = teamKey(game.home && game.home.nome, game.away && game.away.nome);
      const day = game.date instanceof Date ? dateKey(game.date) : "";
      row = rows.find((item) => {
        if (!item || teamKey(item.mandante, item.visitante) !== key) return false;
        const itemDate = parseDate(item.data_iso);
        const itemDay = itemDate ? dateKey(itemDate) : "";
        return !day || !itemDay || day === itemDay;
      }) || null;
    }
    return row;
  }

  function probabilityForGame(game) {
    const row = probabilityRowForGame(game);
    if (!row) return null;
    const display = row.exibicao || {};
    const values = row.probabilidades_exibicao_pct || row.probabilidades_pct || {};
    const text = (field) => {
      const ready = String(display[field] || "").trim();
      if (ready) return ready;
      const n = Number(values[field]);
      return Number.isFinite(n)
        ? n.toLocaleString("pt-BR", { minimumFractionDigits: 1, maximumFractionDigits: 1 }) + "%"
        : "";
    };
    const home = text("mandante");
    const draw = text("empate");
    const away = text("visitante");
    return home && draw && away ? { home, draw, away } : null;
  }

  function renderPregameProbability(game, mode) {
    const p = probabilityForGame(game);
    if (!p) return "";
    const home = String(game.home && game.home.nome || "Mandante");
    const away = String(game.away && game.away.nome || "Visitante");
    if (mode === "mobile") {
      return '<div class="live-prob-mobile" aria-label="Probabilidades pré-jogo: ' + esc(home) + ' ' + esc(p.home) + ', empate ' + esc(p.draw) + ', ' + esc(away) + ' ' + esc(p.away) + '">' +
        '<span><small>' + esc(home) + '</small><strong>' + esc(p.home) + '</strong></span>' +
        '<span class="draw"><small>Empate</small><strong>' + esc(p.draw) + '</strong></span>' +
        '<span><small>' + esc(away) + '</small><strong>' + esc(p.away) + '</strong></span></div>';
    }
    return {
      home: '<span class="live-prob-badge" title="Chance pré-jogo de vitória do ' + esc(home) + '"><small>Vitória</small><strong>' + esc(p.home) + '</strong></span>',
      draw: '<span class="live-prob-badge draw" title="Chance pré-jogo de empate"><small>Empate</small><strong>' + esc(p.draw) + '</strong></span>',
      away: '<span class="live-prob-badge" title="Chance pré-jogo de vitória do ' + esc(away) + '"><small>Vitória</small><strong>' + esc(p.away) + '</strong></span>'
    };
  }

  // ===== Probabilidade dinâmica (Poisson condicional) =====
  // Recalcula P(vitória mandante / empate / vitória visitante) DURANTE o jogo,
  // a partir de: placar atual, minutos restantes, taxas de gol pré-jogo do
  // modelo AF-Previsão, e expulsões. É estatística pura (não é odd/aposta).
  //
  // Fundamento: gols em futebol seguem Poisson. Os gols do RESTANTE do jogo
  // são independentes do que já aconteceu e têm média = taxa_por_minuto ×
  // minutos_restantes. Somando o placar atual às simulações do restante,
  // obtém-se a probabilidade de cada desfecho. Um placar de 4×0 aos 85' dá
  // ~100% para quem vence, exatamente como esperado.

  function contarVermelhos(g, summary) {
    try {
      const rows = eventRows(g, summary).filter(r => r.type && r.type.key === "red");
      let vh = 0, va = 0;
      const homeNome = norm((g.home && g.home.nome) || "");
      const awayNome = norm((g.away && g.away.nome) || "");
      for (const r of rows) {
        const t = norm(r.team || "");
        if (t && t === homeNome) vh++;
        else if (t && t === awayNome) va++;
      }
      if (g.home) g.home.vermelhos = vh;
      if (g.away) g.away.vermelhos = va;
    } catch (e) {
      if (g.home) g.home.vermelhos = g.home.vermelhos || 0;
      if (g.away) g.away.vermelhos = g.away.vermelhos || 0;
    }
  }

  function poissonPMF(k, lambda) {
    if (lambda <= 0) return k === 0 ? 1 : 0;
    // P(X=k) = e^-λ * λ^k / k!
    let p = Math.exp(-lambda);
    for (let i = 1; i <= k; i++) p *= lambda / i;
    return p;
  }

  function minutoAtual(g) {
    // Minuto decorrido; robusto a "45+2", intervalo e 2º tempo.
    const raw = String((g && (g.clock || g.detail)) || "").trim();
    const m = raw.match(/^(\d{1,3})(?:\+(\d+))?/);
    let base = m ? Number(m[1]) : NaN;
    const acr = m && m[2] ? Number(m[2]) : 0;
    if (!isFinite(base)) {
      // Sem relógio: usa o período (1=1ºT, 2=2ºT) como aproximação grosseira.
      if (g.period >= 2) return 60;
      if (g.period === 1) return 25;
      return 0;
    }
    // Enquanto a partida estiver em curso, o relógio nunca pode transformar
    // o placar atual em resultado definitivo. A ESPN informa 90+N como tempo
    // decorrido, mas não publica de forma confiável quanto o árbitro ainda
    // deixará jogar. Preservamos uma janela mínima de 30 segundos; somente o
    // estado oficial de pós-jogo encerra as possibilidades estatísticas.
    return Math.min(base + acr, 89.5);
  }

  function taxasAoVivo(g) {
    const row = probabilityRowForGame(g);
    const ge = row && row.gols_esperados;
    const home = Number(ge && ge.mandante);
    const away = Number(ge && ge.visitante);
    return home > 0 && away > 0 ? { home, away } : null;
  }

  // Distribuição de probabilidade do nº de gols restantes de um time (0..8),
  // com massa da cauda agregada no último índice.
  function distribuicaoGolsRestantes(lambda, maxGols) {
    const dist = [];
    let acumulado = 0;
    for (let k = 0; k < maxGols; k++) {
      const p = poissonPMF(k, lambda);
      dist.push(p);
      acumulado += p;
    }
    dist.push(Math.max(0, 1 - acumulado)); // cauda: >= maxGols
    return dist;
  }

  function probabilidadeDinamica(g) {
    const s = gameState(g);
    const emJogo = s.key === "live";
    if (!emJogo && s.key !== "post") return null;
    const taxas = taxasAoVivo(g);
    if (!taxas) return null;

    const golsHome = Number(g.home && g.home.score);
    const golsAway = Number(g.away && g.away.score);
    if (!isFinite(golsHome) || !isFinite(golsAway)) return null;

    // 100% só existe depois que a fonte oficial confirma o encerramento.
    if (!emJogo) {
      if (golsHome > golsAway) return { home: 100, empate: 0, away: 0, minuto: 90, restanteMin: 0 };
      if (golsHome < golsAway) return { home: 0, empate: 0, away: 100, minuto: 90, restanteMin: 0 };
      return { home: 0, empate: 100, away: 0, minuto: 90, restanteMin: 0 };
    }

    const DURACAO = 90;
    const minuto = minutoAtual(g);
    const restanteMin = Math.max(0.5, DURACAO - minuto);
    const fracao = restanteMin / DURACAO;

    // Ajuste por expulsão: um time com um jogador a menos perde força
    // ofensiva e concede mais. Fatores conservadores da literatura.
    let fatorHome = 1, fatorAway = 1;
    const vermelhosHome = Number(g.home && g.home.vermelhos) || 0;
    const vermelhosAway = Number(g.away && g.away.vermelhos) || 0;
    if (vermelhosHome > 0) { fatorHome *= Math.pow(0.75, vermelhosHome); fatorAway *= Math.pow(1.15, vermelhosHome); }
    if (vermelhosAway > 0) { fatorAway *= Math.pow(0.75, vermelhosAway); fatorHome *= Math.pow(1.15, vermelhosAway); }

    // Taxa esperada de gols no tempo restante.
    const lambdaHome = taxas.home * fracao * fatorHome;
    const lambdaAway = taxas.away * fracao * fatorAway;

    const MAXG = 8;
    const distH = distribuicaoGolsRestantes(lambdaHome, MAXG);
    const distA = distribuicaoGolsRestantes(lambdaAway, MAXG);

    let pHome = 0, pEmpate = 0, pAway = 0;
    for (let gh = 0; gh <= MAXG; gh++) {
      for (let ga = 0; ga <= MAXG; ga++) {
        const prob = distH[gh] * distA[ga];
        const finalH = golsHome + gh;
        const finalA = golsAway + ga;
        if (finalH > finalA) pHome += prob;
        else if (finalH < finalA) pAway += prob;
        else pEmpate += prob;
      }
    }
    const total = pHome + pEmpate + pAway || 1;
    let home = (pHome / total) * 100;
    let empate = (pEmpate / total) * 100;
    let away = (pAway / total) * 100;

    // Enquanto a partida estiver ao vivo, nenhum dos três desfechos é
    // impossível. O piso evita que o arredondamento visual publique 0%/100%
    // antes do apito, mantendo a soma exatamente normalizada em 100%.
    const PISO_AO_VIVO = 0.01;
    const comPiso = [home, empate, away].map((valor) => Math.max(valor, PISO_AO_VIVO));
    const somaComPiso = comPiso.reduce((soma, valor) => soma + valor, 0) || 1;
    home = comPiso[0] * 100 / somaComPiso;
    empate = comPiso[1] * 100 / somaComPiso;
    away = comPiso[2] * 100 / somaComPiso;

    return { home, empate, away, minuto, restanteMin };
  }

  function renderProbabilidadeDinamica(g) {
    const pd = probabilidadeDinamica(g);
    if (!pd) return "";
    // Duas casas nas caudas impedem que 99,99% apareça como 100,0% e que
    // 0,01% apareça como 0,0% durante a partida.
    const fmt = (v) => {
      const casas = (v >= 99 || v <= 1) ? 2 : 1;
      return v.toLocaleString("pt-BR", { minimumFractionDigits: casas, maximumFractionDigits: casas }) + "%";
    };
    const homeNome = esc((g.home && g.home.nome) || "Mandante");
    const awayNome = esc((g.away && g.away.nome) || "Visitante");
    return '<div class="live-winprob" aria-label="Probabilidade dinâmica do resultado da partida">' +
      '<div class="live-winprob-title">Chance de resultado</div>' +
      '<div class="live-winprob-bar">' +
        '<span class="live-winprob-seg home" style="width:' + pd.home.toFixed(3) + '%"></span>' +
        '<span class="live-winprob-seg draw" style="width:' + pd.empate.toFixed(3) + '%"></span>' +
        '<span class="live-winprob-seg away" style="width:' + pd.away.toFixed(3) + '%"></span>' +
      '</div>' +
      '<div class="live-winprob-legend">' +
        '<span><strong>' + fmt(pd.home) + '</strong> ' + homeNome + '</span>' +
        '<span><strong>' + fmt(pd.empate) + '</strong> Empate</span>' +
        '<span><strong>' + fmt(pd.away) + '</strong> ' + awayNome + '</span>' +
      '</div>' +
      '<div class="live-winprob-note">Estimativa estatística do nosso modelo · não é aposta</div>' +
    '</div>';
  }

  function competitionPhrase(g) {
    const competition = String(g.competitionShort || "competição").trim();
    const key = String(g.competitionKey || "").toLowerCase().replace(/[^a-z0-9]+/g, "_");
    if (key === "brasileirao" || /brasileir[aã]o/i.test(competition)) return { label: competition, inCompetition: `pelo ${competition}` };
    if (["copa_brasil", "copa_do_brasil"].includes(key) || /copa do brasil/i.test(competition)) return { label: competition, inCompetition: `pela ${competition}` };
    if (key === "libertadores" || /libertadores/i.test(competition)) return { label: competition, inCompetition: `pela ${competition}` };
    if (["sul_americana", "sulamericana"].includes(key) || /sul[- ]?americana/i.test(competition)) return { label: competition, inCompetition: `pela ${competition}` };
    return { label: competition, inCompetition: competition === "competição" ? "na competição" : `em ${competition}` };
  }

  function simpleMessage(g) {
    const s = gameState(g);
    const competition = competitionPhrase(g);
    if (s.key === "live") return `Bola rolando ${competition.inCompetition}!`;
    if (s.key === "post") return `Fim de jogo ${competition.inCompetition}.`;
    if (s.key === "postponed") return "A partida aguarda nova definição oficial.";
    if (!g.date) return "Data e horário ainda serão confirmados.";
    const diff = g.date.getTime() - Date.now();
    if (diff <= 20 * 60000 && diff > 0) return "Contagem regressiva: falta pouco para a bola rolar!";
    const today = dateKey(g.date) === dateKey(new Date());
    return today ? `Hoje tem ${competition.label}!` : `Próximo compromisso ${competition.inCompetition}.`;
  }

  function countdownText(g) {
    if (!g || !g.date || ["live", "post", "postponed"].includes(gameState(g).key)) return "";
    let diff = g.date.getTime() - Date.now();
    if (diff <= 0) return "Aguardando início oficial";
    const days = Math.floor(diff / 86400000); diff %= 86400000;
    const hours = Math.floor(diff / 3600000); diff %= 3600000;
    const mins = Math.floor(diff / 60000);
    const secs = Math.floor((diff % 60000) / 1000);
    if (days > 0) return "Faltam " + days + "d " + hours + "h " + mins + "min";
    if (hours > 0) return "Faltam " + hours + "h " + mins + "min";
    return "Faltam " + mins + "min " + String(secs).padStart(2, "0") + "s";
  }

  function teamIdMap(g) {
    const map = {};
    if (g.home.id) map[String(g.home.id)] = g.home;
    if (g.away.id) map[String(g.away.id)] = g.away;
    return map;
  }

  function eventType(obj) {
    const text = norm([
      obj && obj.type && (obj.type.text || obj.type.name || obj.type.description),
      obj && obj.text, obj && obj.description
    ].filter(Boolean).join(" "));
    if (obj && obj.scoringPlay === true || /\bgoal\b|\bgol\b/.test(text)) return { key: "goal", label: "Gol", icon: "⚽" };
    if (obj && obj.redCard === true || /red card|cartao vermelho|expuls/.test(text)) return { key: "red", label: "Cartão vermelho", icon: "🟥" };
    if (obj && obj.yellowCard === true || /yellow card|cartao amarelo/.test(text)) return { key: "yellow", label: "Cartão amarelo", icon: "🟨" };
    return null;
  }

  function eventMinute(obj) {
    return String((obj && obj.clock && obj.clock.displayValue) || (obj && obj.displayClock) || "").trim();
  }

  function compactPlayerName(raw) {
    let s = String(raw || "").trim().replace(/\s+/g, " ");
    if (!s) return "";
    // Remove sufixos geracionais e partículas que não ajudam no nome esportivo.
    const parts = s.split(" ").filter(Boolean);
    const suffixes = new Set(["junior", "júnior", "neto", "filho", "sobrinho", "ii", "iii", "iv"]);
    while (parts.length > 1 && suffixes.has(norm(parts[parts.length - 1]))) parts.pop();
    if (parts.length <= 2) return parts.join(" ");
    // Para nomes extensos, mantém o primeiro nome e o último sobrenome útil.
    const particles = new Set(["da", "de", "do", "das", "dos", "e"]);
    const genericSurnames = new Set(["silva", "santos", "souza", "sousa", "oliveira", "pereira", "costa", "lima", "alves", "rocha", "nascimento", "ferreira", "gomes", "ribeiro", "martins", "carvalho"]);
    let last = parts.length - 1;
    while (last > 1 && (particles.has(norm(parts[last])) || genericSurnames.has(norm(parts[last])))) last--;
    while (last > 1 && particles.has(norm(parts[last]))) last--;
    return parts[0] + " " + parts[last];
  }

  function rosterNameMap(summary) {
    const out = {};
    const add = (athlete) => {
      if (!athlete) return;
      const id = athlete.id != null ? String(athlete.id) : "";
      const short = athlete.shortName || athlete.displayName || athlete.fullName || athlete.name || "";
      if (id && short) out[id] = compactPlayerName(short);
    };
    for (const roster of ((summary && summary.rosters) || [])) {
      for (const entry of (roster.roster || roster.athletes || [])) add(entry.athlete || entry);
    }
    for (const team of (((summary || {}).boxscore || {}).players || [])) {
      for (const statGroup of (team.statistics || [])) {
        for (const athlete of (statGroup.athletes || [])) add(athlete.athlete || athlete);
      }
    }
    return out;
  }

  function eventAthlete(obj, summary) {
    const roster = rosterNameMap(summary);
    const involved = obj && obj.athletesInvolved;
    const athlete = Array.isArray(involved) && involved[0] ? involved[0] : (obj && obj.athlete) || null;
    if (!athlete) return "";
    const id = athlete.id != null ? String(athlete.id) : "";
    const raw = (id && roster[id]) || athlete.shortName || athlete.displayName || athlete.fullName || athlete.name || "";
    return compactPlayerName(raw);
  }

  function eventRows(g, summary) {
    const candidates = [];
    const comp = g.competition || getCompetition(g.raw || {});
    for (const d of (comp.details || [])) candidates.push(d);
    for (const d of ((summary && summary.scoringPlays) || [])) candidates.push(d);
    for (const p of ((summary && summary.plays) || [])) candidates.push(p);
    const teamMap = teamIdMap(g);
    const out = [];
    const seen = new Set();
    for (const item of candidates) {
      const type = eventType(item);
      if (!type) continue;
      const min = eventMinute(item);
      const athlete = eventAthlete(item, summary);
      const teamId = String((item.team && item.team.id) || item.teamId || "");
      const team = teamMap[teamId];
      const fallbackText = String(item.text || item.description || type.label);
      const text = athlete ? type.label + " — " + athlete : fallbackText;
      const identity = athlete ? norm(athlete) : norm(fallbackText);
      const key = [type.key, min, identity, teamId].join("|");
      if (seen.has(key)) continue;
      seen.add(key);
      out.push({ type, min, athlete, text, teamId, team: team ? team.nome : "", sort: Number((min.match(/\d+/) || [999])[0]) });
    }
    out.sort((a, b) => a.sort - b.sort || a.text.localeCompare(b.text, "pt-BR"));
    return out;
  }


  function firstArray() {
    let fallback = [];
    for (const value of arguments) {
      if (!Array.isArray(value)) continue;
      if (!fallback.length) fallback = value;
      if (value.length) return value;
    }
    return fallback;
  }

  function personName(value) {
    const person = value && (value.athlete || value.player || value.person || value);
    const ready = person && (person.shortName || person.displayName || person.fullName || person.name);
    const composed = person && [person.firstName, person.lastName].filter(Boolean).join(" ");
    return String(ready || composed || "").trim();
  }

  function teamReference(value) {
    return value && (value.team || value.competitor || value.club || value.franchise || value) || {};
  }

  function teamMatches(reference, team) {
    const ref = teamReference(reference);
    const refId = String(ref.id || ref.teamId || reference && reference.teamId || "");
    const teamId = String(team && team.id || "");
    if (refId && teamId && refId === teamId) return true;
    const refName = canon(ref.displayName || ref.shortDisplayName || ref.name || ref.location || ref.abbreviation || "");
    return Boolean(refName && team && norm(refName) === norm(team.nome));
  }

  function lineupGroupType(group) {
    const label = norm([group && group.name, group && group.displayName, group && group.label, group && group.type].filter(Boolean).join(" "));
    if (/starter|starting|titular|lineup/.test(label)) return "starter";
    if (/substitute|bench|reserve|reserva|suplente/.test(label)) return "reserve";
    return "";
  }

  function entryStarter(entry, hint) {
    for (const value of [entry && entry.starter, entry && entry.isStarter, entry && entry.starting, entry && entry.started]) {
      if (value === true) return true;
      if (value === false) return false;
    }
    const status = norm([
      entry && entry.status && (entry.status.name || entry.status.type || entry.status.description),
      entry && entry.role && (entry.role.name || entry.role.type || entry.role.description),
      entry && entry.type && (entry.type.name || entry.type.text || entry.type.description)
    ].filter(Boolean).join(" "));
    if (/starter|starting|titular/.test(status)) return true;
    if (/substitute|bench|reserve|reserva|suplente/.test(status)) return false;
    return hint === "starter" ? true : hint === "reserve" ? false : null;
  }

  function lineupEntry(entry, hint, index) {
    const athlete = entry && (entry.athlete || entry.player || entry.person || entry);
    const name = personName(athlete);
    if (!name) return null;
    const id = String(athlete.id || entry && entry.id || "");
    const jersey = String(entry && (entry.jersey || entry.jerseyNumber || entry.uniformNumber) || athlete.jersey || athlete.jerseyNumber || "").trim();
    const position = entry && entry.position || athlete.position || {};
    const positionText = String(position.abbreviation || position.shortName || position.displayName || position.name || entry && entry.positionAbbreviation || "").trim();
    const starter = entryStarter(entry, hint);
    const captain = Boolean(entry && (entry.captain === true || entry.isCaptain === true) || athlete.captain === true);
    const order = Number(entry && (entry.order || entry.sortOrder || entry.lineupOrder || entry.formationPlace));
    return {
      id,
      name,
      shortName: compactPlayerName(name),
      jersey,
      position: positionText,
      starter,
      captain,
      order: Number.isFinite(order) ? order : index + 1000
    };
  }

  function dedupePlayers(players) {
    const byKey = new Map();
    for (const player of players) {
      const key = player.id ? "id:" + player.id : "name:" + norm(player.name);
      const current = byKey.get(key);
      if (!current || (current.starter !== true && player.starter === true)) byKey.set(key, player);
    }
    return Array.from(byKey.values());
  }

  function sortPlayers(players) {
    const positionOrder = { G: 0, GK: 0, D: 1, DF: 1, M: 2, MF: 2, F: 3, FW: 3, A: 3 };
    return players.slice().sort((a, b) => {
      const poA = positionOrder[String(a.position || "").toUpperCase()] ?? 9;
      const poB = positionOrder[String(b.position || "").toUpperCase()] ?? 9;
      return a.order - b.order || poA - poB || (Number(a.jersey) || 999) - (Number(b.jersey) || 999) || a.name.localeCompare(b.name, "pt-BR");
    });
  }

  function rosterEntries(container) {
    const direct = firstArray(container && container.roster, container && container.athletes, container && container.players, container && container.entries);
    if (direct.length) return direct.map((entry, index) => lineupEntry(entry, "", index)).filter(Boolean);
    const output = [];
    for (const group of firstArray(container && container.statistics, container && container.groups, container && container.sections)) {
      const hint = lineupGroupType(group);
      const rows = firstArray(group && group.athletes, group && group.players, group && group.roster, group && group.entries);
      rows.forEach((entry, index) => {
        const parsed = lineupEntry(entry, hint, output.length + index);
        if (parsed) output.push(parsed);
      });
    }
    return output;
  }

  function formationText(container) {
    const value = container && (container.formation || container.formationName || container.tacticalFormation || container.scheme);
    if (!value) return "";
    return String(typeof value === "object" ? value.displayName || value.name || value.text || value.abbreviation || "" : value).trim();
  }

  function coachNameFrom(value) {
    const candidates = firstArray(value && value.coaches, value && value.coach ? [value.coach] : [], value && value.headCoach ? [value.headCoach] : []);
    for (const candidate of candidates) {
      const name = personName(candidate);
      if (name) return name;
    }
    return "";
  }

  function coachForTeam(summary, team, roster) {
    const direct = coachNameFrom(roster);
    if (direct) return direct;
    const pools = [
      summary && summary.coaches,
      summary && summary.gameInfo && summary.gameInfo.coaches,
      summary && summary.boxscore && summary.boxscore.teams,
      summary && summary.header && summary.header.competitions && summary.header.competitions[0] && summary.header.competitions[0].competitors
    ];
    for (const pool of pools) {
      for (const item of (Array.isArray(pool) ? pool : [])) {
        if (!teamMatches(item, team)) continue;
        const name = coachNameFrom(item);
        if (name) return name;
      }
    }
    return "";
  }

  function lineupContainers(summary) {
    const out = [];
    const addAll = (rows, source) => {
      for (const row of (Array.isArray(rows) ? rows : [])) if (row && typeof row === "object") out.push({ ...row, _lineupSource: source });
    };
    addAll(summary && summary.rosters, "rosters");
    addAll(summary && summary.lineups, "lineups");
    addAll(summary && summary.boxscore && summary.boxscore.players, "boxscore");
    return out;
  }

  function stripSubstitutionReason(value) {
    return String(value || "")
      .replace(/\s+/g, " ")
      .replace(/\s*\((?:injury|injured|tactical|concussion|illness|medical|les[aã]o|lesionado|contus[aã]o|op[cç][aã]o t[eé]cnica|problema f[ií]sico)\)\s*$/i, "")
      .replace(/\s+(?:because of|due to)\s+(?:an?\s+)?(?:injury|concussion|illness)\s*$/i, "")
      .replace(/\s+(?:injury|injured|tactical|concussion|illness|medical|les[aã]o|lesionado|contus[aã]o|op[cç][aã]o t[eé]cnica|problema f[ií]sico)\s*$/i, "")
      .trim();
  }

  function cleanSubstitutionText(value) {
    const cleaned = String(value || "").replace(/\s+/g, " ").replace(/^Substitution[,.:]?\s*/i, "").replace(/^Substitui[cç][aã]o[,.:]?\s*/i, "").trim();
    return stripSubstitutionReason(cleaned);
  }

  function substitutionNames(item) {
    const raw = String(item && (item.text || item.shortText || item.description) || "").trim();
    let match = raw.match(/(?:Substitution[,.:]?\s*[^.]*\.\s*)?(.+?)\s+replaces\s+(.+?)(?:\.|$)/i);
    if (!match) match = raw.match(/(?:Substitui[cç][aã]o[,.:]?\s*[^.]*\.\s*)?(.+?)\s+entra\s+(?:no\s+lugar\s+de|por)\s+(.+?)(?:\.|$)/i);
    if (match) return { entered: compactPlayerName(stripSubstitutionReason(match[1])), left: compactPlayerName(stripSubstitutionReason(match[2])), raw };
    const involved = firstArray(item && item.athletesInvolved, item && item.participants, item && item.athletes);
    const names = involved.map(personName).filter(Boolean).map(compactPlayerName);
    if (names.length >= 2) return { entered: names[0], left: names[1], raw };
    return { entered: names[0] || "", left: "", raw };
  }

  function substitutionRows(g, summary) {
    const out = { home: [], away: [] };
    const seen = new Set();
    const candidates = [];
    for (const item of firstArray(summary && summary.plays)) candidates.push(item);
    for (const item of firstArray(summary && summary.commentary)) candidates.push(item);
    const homeId = String(g && g.home && g.home.id || "");
    const awayId = String(g && g.away && g.away.id || "");
    for (const item of candidates) {
      const text = String(item && (item.text || item.shortText || item.description) || "");
      const typeText = norm([item && item.type && (item.type.text || item.type.name || item.type.description), text].filter(Boolean).join(" "));
      if (!/substitution|substituicao|substituição|replaces|entra no lugar/.test(typeText)) continue;
      const teamId = String(item && item.team && item.team.id || item && item.teamId || "");
      let side = teamId && teamId === homeId ? "home" : teamId && teamId === awayId ? "away" : "";
      if (!side) {
        const normalizedText = norm(text);
        if (normalizedText.includes(norm(g.home.nome))) side = "home";
        else if (normalizedText.includes(norm(g.away.nome))) side = "away";
      }
      if (!side) continue;
      const names = substitutionNames(item);
      const minute = eventMinute(item);
      const label = names.entered && names.left
        ? "Entrou " + names.entered + " · saiu " + names.left
        : names.entered
          ? "Entrou " + names.entered
          : cleanSubstitutionText(text);
      if (!label) continue;
      const key = [side, minute, norm(label)].join("|");
      if (seen.has(key)) continue;
      seen.add(key);
      out[side].push({ minute, label, sort: Number((minute.match(/\d+/) || [999])[0]) });
    }
    out.home.sort((a, b) => a.sort - b.sort || a.label.localeCompare(b.label, "pt-BR"));
    out.away.sort((a, b) => a.sort - b.sort || a.label.localeCompare(b.label, "pt-BR"));
    return out;
  }

  function lineupsForGame(g, summary) {
    const containers = lineupContainers(summary);
    const changes = substitutionRows(g, summary || {});
    const side = (team, key) => {
      const container = containers.find((item) => teamMatches(item, team)) || null;
      const parsed = dedupePlayers(rosterEntries(container || {}));
      const hasStarterMetadata = parsed.some((player) => player.starter !== null);
      const starters = sortPlayers(parsed.filter((player) => player.starter === true));
      const reserves = sortPlayers(parsed.filter((player) => player.starter === false));
      const related = hasStarterMetadata ? [] : sortPlayers(parsed);
      return {
        team,
        formation: formationText(container),
        coach: coachForTeam(summary || {}, team, container || {}),
        starters,
        reserves,
        related,
        changes: changes[key]
      };
    };
    const home = side(g.home, "home");
    const away = side(g.away, "away");
    const totalPlayers = home.starters.length + home.reserves.length + home.related.length + away.starters.length + away.reserves.length + away.related.length;
    const startersReady = home.starters.length >= 10 && away.starters.length >= 10;
    return { home, away, totalPlayers, startersReady, partial: totalPlayers > 0 && !startersReady };
  }

  function renderLineupPlayer(player) {
    const meta = [player.position, player.captain ? "capitão" : ""].filter(Boolean).join(" · ");
    return '<div class="live-lineup-player">' +
      '<span class="live-lineup-number">' + esc(player.jersey || "—") + '</span>' +
      '<span class="live-lineup-player-name">' + esc(player.shortName || player.name) + (meta ? '<small>' + esc(meta) + '</small>' : '') + '</span>' +
    '</div>';
  }

  function renderLineupChanges(rows) {
    if (!rows.length) return "";
    return '<div class="live-lineup-changes"><h4>Substituições</h4>' + rows.map((row) =>
      '<div class="live-lineup-change"><span>' + esc(row.minute || "—") + '</span><strong>' + esc(row.label) + '</strong></div>'
    ).join("") + '</div>';
  }

  function renderLineupTeam(data) {
    const team = data.team || {};
    const starters = data.starters.length ? data.starters : data.related;
    const startersTitle = data.starters.length ? "Titulares" : data.related.length ? "Jogadores relacionados" : "Titulares";
    const lineupBody = starters.length
      ? '<div class="live-lineup-list"><h4>' + startersTitle + '<span>' + starters.length + '</span></h4>' + starters.map(renderLineupPlayer).join("") + '</div>'
      : '<div class="live-lineup-team-empty">Aguardando a ESPN divulgar os titulares.</div>';
    const reserves = data.reserves.length
      ? '<details class="live-lineup-reserves"><summary>Reservas <span>' + data.reserves.length + '</span></summary><div class="live-lineup-reserve-list">' + data.reserves.map(renderLineupPlayer).join("") + '</div></details>'
      : "";
    return '<article class="live-lineup-team-card">' +
      '<header class="live-lineup-team-head">' +
        '<a class="live-lineup-team-link" href="' + clubHref(team.nome) + '" aria-label="Abrir página do ' + esc(team.nome) + '">' +
          (team.escudo ? '<img src="' + esc(team.escudo) + '" alt="Escudo do ' + esc(team.nome) + '">' : '') +
          '<div><h3>' + esc(team.nome) + '</h3>' +
            (data.formation ? '<span>Formação ' + esc(data.formation) + '</span>' : '<span>Formação não informada</span>') +
          '</div>' +
        '</a>' +
      '</header>' +
      '<div class="live-lineup-coach"><span>Técnico</span><strong>' + esc(data.coach || "Não informado pela ESPN") + '</strong></div>' +
      lineupBody + reserves + renderLineupChanges(data.changes) +
    '</article>';
  }

  function renderLineups(g, summary) {
    const data = lineupsForGame(g, summary || {});
    let note = "Aguardando divulgação pela ESPN.";
    let stateClass = "waiting";
    if (data.startersReady) {
      note = "Escalações confirmadas pela ESPN.";
      stateClass = "confirmed";
    } else if (data.partial) {
      note = "Informações parciais: o card será completado automaticamente.";
      stateClass = "partial";
    } else if (data.home.changes.length || data.away.changes.length) {
      note = "Substituições disponíveis; escalações iniciais ainda não foram informadas.";
      stateClass = "partial";
    }
    return '<section class="panel live-subpanel live-lineups-panel"><div class="panel-inner">' +
      '<div class="live-section-head"><h2>👥 Escalações</h2><span class="live-section-note">ESPN summary · atualização 30s</span></div>' +
      '<div class="live-lineups-status ' + stateClass + '"><span aria-hidden="true"></span>' + esc(note) + '</div>' +
      '<div class="live-lineups-grid">' + renderLineupTeam(data.home) + renderLineupTeam(data.away) + '</div>' +
      '<p class="live-lineups-footnote">Exibimos apenas informações presentes no resumo da ESPN; dados ausentes não são estimados.</p>' +
    '</div></section>';
  }

  const LIVE_METRIC_RULES = [
    { keys:["possession pct","possession percent","possession percentage","possessionpct","possession","posse"], label:"Posse", order:1, percent:true },
    { keys:["total shots","totalshots","shots total","shots","shot attempts","finalizacoes","finalizações"], label:"Finalizações", order:2 },
    { keys:["shots on goal","shots on target","shotsongoal","shotsontarget","chutes no gol"], label:"Chutes no gol", order:3 },
    { keys:["blocked shots","blockedshots"], label:"Chutes bloqueados", order:4 },
    { keys:["shot pct","shot percent","shot percentage","shotpct","shooting percentage","aproveitamento dos chutes"], label:"Aproveitamento dos chutes", order:5, percent01:true, derived:"shotPct" },
    { keys:["fouls committed","foulscommitted","fouls"], label:"Faltas", order:6 },
    { keys:["saves","goalkeeper saves"], label:"Defesas", order:7 },
    { keys:["total passes","totalpasses","passes"], label:"Passes", order:8 },
    { keys:["accurate passes","accuratepasses","completed passes","passes completed"], label:"Passes certos", order:9 },
    { keys:["pass pct","pass percent","pass percentage","pass accuracy","passpct","passaccuracy","pass completion pct","passcompletionpct"], label:"Precisão de passe", order:10, percent01:true },
    { keys:["tackles won","tackleswon","tackles"], label:"Desarmes", order:11 },
    { keys:["interceptions"], label:"Interceptações", order:12 },
    { keys:["crosses","total crosses","totalcrosses"], label:"Cruzamentos", order:13 },
    { keys:["clearances","clearance"], label:"Cortes", order:14 },
    { keys:["corner kicks","cornerkicks","won corners","woncorners","corners"], label:"Escanteios", order:15 },
    { keys:["yellow cards","yellowcards"], label:"Amarelos", order:16 },
    { keys:["red cards","redcards"], label:"Vermelhos", order:17 },
    { keys:["offsides","offside"], label:"Impedimentos", order:18 },
    { keys:["expected goals","expectedgoals","xg"], label:"Gols esperados (xG)", order:19 }
  ];

  function metricKey(s) {
    return norm(String(s || "").replace(/([a-z])([A-Z])/g, "$1 $2")).replace(/\s+/g, " ").trim();
  }
  function ruleForMetric(name) {
    const key = metricKey(name), compact = key.replace(/\s+/g, "");
    for (const r of LIVE_METRIC_RULES) {
      const label = norm(r.label), lc = label.replace(/\s+/g, "");
      if (key === label || compact === lc) return r;
      if (r.keys.some(k => key === norm(k) || compact === norm(k).replace(/\s+/g, ""))) return r;
    }
    for (const r of LIVE_METRIC_RULES) {
      if (r.label === "Finalizações") continue;
      if (r.keys.some(k => key.includes(norm(k)) || compact.includes(norm(k).replace(/\s+/g, "")))) return r;
    }
    return null;
  }
  function rawStatValue(s) {
    return s && s.displayValue != null ? String(s.displayValue) : String(s && s.value != null ? s.value : s && s.rawValue != null ? s.rawValue : "");
  }
  function numericStat(v) {
    const m = String(v == null ? "" : v).replace(",", ".").replace("%", "").match(/-?\d+(?:\.\d+)?/);
    return m ? Number(m[0]) : NaN;
  }
  function statsRowsFreshnessScore(rows) {
    const list = Array.isArray(rows) ? rows : [];
    let meaningful = 0;
    for (const row of list) {
      const h = numericStat(row && row.home), a = numericStat(row && row.away);
      if ((Number.isFinite(h) && h !== 0) || (Number.isFinite(a) && a !== 0)) meaningful += 1;
    }
    // Um único valor não-zero vale mais que uma coleção inteira de placeholders
    // 0/0; a cardinalidade desempata duas respostas ESPN já efetivamente vivas.
    return meaningful * 100 + list.length;
  }
  function formatStatValue(rule, raw) {
    if (raw == null || raw === "") return "";
    const s = String(raw).trim();
    const n = numericStat(s);
    if ((rule.percent || rule.percent01) && !/%/.test(s) && Number.isFinite(n)) {
      const value = rule.percent01 && n >= 0 && n <= 1 ? n * 100 : n;
      return (Math.round(value * 10) / 10).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + "%";
    }
    return s;
  }

  function extractStatsRows(g, summary) {
    const byTeam = {};
    const add = (team, stats) => {
      if (!team) return;
      const id = String(team.id || "");
      const name = canon(team.displayName || team.name || team.shortDisplayName || team.abbreviation);
      const key = id || name;
      if (!key) return;
      const current = byTeam[key] || {};
      for (const stat of (stats || [])) {
        const rule = ruleForMetric(stat.displayName || stat.shortDisplayName || stat.name || stat.label || stat.abbreviation || "");
        if (!rule) continue;
        const value = formatStatValue(rule, rawStatValue(stat));
        if (value !== "" && Number.isFinite(numericStat(value))) { if (!(numericStat(value) === 0 && numericStat(current[rule.label]) > 0)) current[rule.label] = value; }
      }
      byTeam[key] = current;
    };

    const comp = g.competition || getCompetition(g.raw || {});
    for (const c of (comp.competitors || [])) add(c.team || {}, c.statistics || []);
    for (const c of ((summary?.header?.competitions?.[0] || summary?.competitions?.[0] || summary?.competition || {}).competitors || [])) add(c.team || {}, c.statistics || c.stats || []);
    for (const t of (((summary || {}).boxscore || {}).teams || [])) add(t.team || t, t.statistics || t.stats || []);

    const side = (which) => {
      const team = g[which];
      return byTeam[String(team.id || "")] || byTeam[canon(team.nome)] || {};
    };
    const home = side("home"), away = side("away");

    // Se a ESPN não trouxer aproveitamento, calcula chutes no gol ÷ finalizações.
    const deriveShotPct = (obj) => {
      if (obj["Aproveitamento dos chutes"] != null) return;
      const shots = numericStat(obj["Finalizações"]), on = numericStat(obj["Chutes no gol"]);
      if (Number.isFinite(shots) && shots > 0 && Number.isFinite(on)) obj["Aproveitamento dos chutes"] = (Math.round((on / shots) * 1000) / 10).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + "%";
    };
    deriveShotPct(home); deriveShotPct(away);

    const rows = [];
    for (const rule of LIVE_METRIC_RULES) {
      const hv = home[rule.label] != null ? home[rule.label] : "";
      const av = away[rule.label] != null ? away[rule.label] : "";
      // Só exibe quando a fonte trouxe a métrica para os dois lados.
      if (hv === "" || av === "") continue;
      const hn = numericStat(hv), an = numericStat(av);
      let pct = 50;
      if (Number.isFinite(hn) && Number.isFinite(an) && hn + an > 0) pct = Math.max(4, Math.min(96, hn / (hn + an) * 100));
      rows.push({ label: rule.label, home: hv, away: av, pct, order: rule.order });
    }
    return rows.sort((a,b) => a.order - b.order);
  }

  function statsEventKey(g) {
    return String(g && g.id || teamKey(g && g.home && g.home.nome, g && g.away && g.away.nome) || "");
  }

  function statsFixtureKey(g) {
    return [statsEventKey(g), teamKey(g && g.home && g.home.nome, g && g.away && g.away.nome)].join("|");
  }

  function cachedStatsCount(g) {
    const key = statsEventKey(g);
    const entry = key && state.statsPorId[key];
    if (!entry || entry.fixtureKey !== statsFixtureKey(g) || !entry.metrics) return 0;
    return Object.keys(entry.metrics).length;
  }

  function mergeStatsRows(g, currentRows) {
    const key = statsEventKey(g);
    if (!key) return currentRows;
    const fixtureKey = statsFixtureKey(g);

    // Estatística pré-jogo 0/0 é placeholder da ESPN, não observação esportiva.
    // Não a persistimos no sessionStorage. Assim ela não contamina o primeiro
    // minuto quando o estado muda de PRE para IN.
    if (g && g.state === "pre") return currentRows || [];

    let entry = state.statsPorId[key];
    if (!entry || entry.fixtureKey !== fixtureKey || !entry.metrics || typeof entry.metrics !== "object" || (g && g.state === "in" && entry.gameState === "pre")) {
      entry = { fixtureKey, updatedAt: 0, gameState: String(g && g.state || ""), metrics: {} };
    }
    entry.gameState = String(g && g.state || entry.gameState || "");

    // A ESPN pode entregar primeiro um conjunto resumido e, segundos depois,
    // o boxscore completo. Atualizamos toda métrica presente, mas preservamos
    // temporariamente as ausentes para que uma resposta parcial não faça linhas
    // já válidas desaparecerem da tela.
    const meaningfulSnapshot = statsRowsFreshnessScore(currentRows) >= 100;
    for (const row of (currentRows || [])) {
      if (!meaningfulSnapshot && entry.metrics[row.label]) continue;
      entry.metrics[row.label] = {
        label: row.label, home: row.home, away: row.away, order: row.order
      };
    }
    if (meaningfulSnapshot) entry.updatedAt = Date.now();
    state.statsPorId[key] = entry;

    const now = Date.now();
    for (const [eventId, cached] of Object.entries(state.statsPorId)) {
      if (!cached || now - Number(cached.updatedAt || 0) > LIVE_STATS_CACHE_MAX_AGE_MS) delete state.statsPorId[eventId];
    }
    saveLiveStats();

    return Object.values(entry.metrics).map((row) => {
      const hn = numericStat(row.home), an = numericStat(row.away);
      let pct = 50;
      if (Number.isFinite(hn) && Number.isFinite(an) && hn + an > 0) pct = Math.max(4, Math.min(96, hn / (hn + an) * 100));
      return Object.assign({}, row, { pct });
    }).sort((a, b) => a.order - b.order);
  }

  function collectStats(g, summary) {
    const rows = mergeStatsRows(g, extractStatsRows(g, summary));
    const sorter = window.BREstatisticasOrdem;
    return sorter ? sorter.sortStats(rows.map((row) => ({ ...row, nome: row.label }))).map(({ nome, ...row }) => row) : rows;
  }

  function goalsBySide(g, summary) {
    // R36-R3: o placar determina APENAS a quantidade por equipe. O autor e o
    // minuto continuam exclusivos dos Live Facts validados pelo Worker.
    // Nunca deixar uma partida com gols sem sequer uma indicação de autoria
    // pendente — mesmo se o gateway cair, o fallback perder facts ou houver VAR.
    const expectedHome=Math.max(0,Number(numericScore(g.home&&g.home.score)||0));
    const expectedAway=Math.max(0,Number(numericScore(g.away&&g.away.score)||0));
    const home=[], away=[];
    const completeWithPending=(items,total)=>{
      const safe=items.slice(0,total);
      while(safe.length<total) safe.push({min:"⚽",athlete:"Autor sendo confirmado"});
      return safe;
    };
    const unresolved=()=>({
      home:completeWithPending([],expectedHome),
      away:completeWithPending([],expectedAway)
    });
    const canonical=summary&&summary.__fdgLiveFacts;
    if (!canonical || !Array.isArray(canonical.goals)) return unresolved();
    const integrity=canonical.integrity||{};
    if (Number(integrity.expectedHome)!==expectedHome ||
        Number(integrity.expectedAway)!==expectedAway ||
        integrity.mathematicallyValid===false) return unresolved();
    const homeId=String(g.home.id||""),awayId=String(g.away.id||"");
    for (const goal of canonical.goals) {
      const item={min:String(goal.minute||""),athlete:compactPlayerName(goal.scorer||"")||(goal.ownGoal?"Gol contra":"Autor sendo confirmado")};
      const teamId=String(goal.teamId||"");
      if (teamId && teamId===homeId) home.push(item);
      else if (teamId && teamId===awayId) away.push(item);
      else if (goal.team===g.home.nome) home.push(item);
      else if (goal.team===g.away.nome) away.push(item);
      else if (goal.side==="home") home.push(item);
      else if (goal.side==="away") away.push(item);
    }
    // Sem o identificador do atleta, nunca inferir quem marcou a partir do
    // placar. As linhas restantes avisam que a reconciliação está em andamento.
    return {home:completeWithPending(home,expectedHome),away:completeWithPending(away,expectedAway)};
  }

  function renderGoalsUnderTeams(g, summary) {
    const goals = goalsBySide(g, summary);
    const side = (items) => items.length ? '<div class="live-team-goals">' + items.map(x => '<div><span>' + esc(x.min || "") + '</span> ' + esc(x.athlete) + '</div>').join("") + '</div>' : '';
    return { home: side(goals.home), away: side(goals.away) };
  }

  function waitWithSignal(ms, signal) {
    return new Promise((resolve, reject) => {
      let settled = false;
      const finish = (callback, value) => {
        if (settled) return;
        settled = true;
        clearTimeout(timer);
        if (signal) signal.removeEventListener("abort", onAbort);
        callback(value);
      };
      const onAbort = () => {
        const error = new Error("AbortError");
        error.name = "AbortError";
        finish(reject, error);
      };
      const timer = setTimeout(() => finish(resolve), ms);
      if (!signal) return;
      if (signal.aborted) { onAbort(); return; }
      signal.addEventListener("abort", onAbort, { once: true });
    });
  }

  async function loadSummary(g) {
    // A identidade ESPN é o ID numérico reconciliado, não a origem visual do card.
    // A agenda local pode continuar como fonte do card continental.
    if (!g || !String(g.id || '') || !g.espnLeague) return null;
    const eventId = String(g.id);
    const requestSerial = ++state.summaryRequestSerial;
    if (state.summaryAbortController) state.summaryAbortController.abort();
    const controller = typeof AbortController !== "undefined" ? new AbortController() : null;
    state.summaryAbortController = controller;
    const signal = controller && controller.signal;

    try {
      let data = await fetchSummaryPayload(g, { signal });
      // R10R17.3: a identidade do goleador não espera a segunda rodada de
      // recuperação de estatísticas. Publica os facts seguros imediatamente.
      if (requestSerial === state.summaryRequestSerial && data?.__fdgLiveFacts &&
          String(currentSelectedGame()?.id || "") === eventId) {
        state.resumoPorId[eventId] = data;
        state.summaryFetchedAt[eventId] = Date.now();
        state.summaryScoreKey[eventId] = `${numericScore(g.home && g.home.score) ?? ""}:${numericScore(g.away && g.away.score) ?? ""}`;
        renderMain(currentSelectedGame(), data, allGames());
      }
      let rows = extractStatsRows(g, data);
      const previousCount = cachedStatsCount(g);
      const now = Date.now();
      const lastRetry = Number(state.statsRetryAt[eventId] || 0);
      const partialThreshold = String(g.espnLeague || "").startsWith("conmebol.")
        ? CONTINENTAL_PARTIAL_STATS_THRESHOLD
        : PARTIAL_STATS_THRESHOLD;
      const looksPartial = rows.length < previousCount || (rows.length > 0 && rows.length <= partialThreshold);

      // Uma segunda leitura curta resolve a janela em que o scoreboard já está
      // atualizado, mas o summary da ESPN ainda chegou apenas com as métricas
      // básicas. O cooldown impede excesso de chamadas em competições cuja fonte
      // realmente ofereça somente um conjunto reduzido.
      if (/^\d{5,15}$/.test(eventId) && looksPartial && now - lastRetry >= PARTIAL_STATS_RETRY_COOLDOWN_MS) {
        state.statsRetryAt[eventId] = now;
        try {
          await waitWithSignal(PARTIAL_STATS_RETRY_DELAY_MS, signal);
          const retryData = await fetchSummaryPayload(g, { signal, forceFresh: true });
          const retryRows = extractStatsRows(g, retryData);
          if (retryRows.length >= rows.length) {
            data = retryData;
            rows = retryRows;
          }
        } catch (retryError) {
          if (retryError && retryError.name === "AbortError") throw retryError;
          // A primeira resposta continua válida; falhar apenas a leitura extra
          // não deve apagar nem interromper o conteúdo já recebido.
        }
      }

      if (requestSerial !== state.summaryRequestSerial) return state.resumoPorId[eventId] || null;
      state.resumoPorId[eventId] = data;
      state.summaryFetchedAt[eventId] = Date.now();
      state.summaryScoreKey[eventId] = `${numericScore(g.home && g.home.score) ?? ""}:${numericScore(g.away && g.away.score) ?? ""}`;
      return data;
    } catch (e) {
      if (e && e.name !== "AbortError") console.warn("Summary ESPN indisponível para " + eventId + ":", e);
      return state.resumoPorId[eventId] || null;
    } finally {
      if (requestSerial === state.summaryRequestSerial) state.summaryAbortController = null;
    }
  }

  function renderSwitcher(games, selected) {
    if (!games || games.length <= 1) {
      switcher.hidden = true;
      switcher.innerHTML = "";
      return;
    }
    switcher.hidden = false;
    switcher.innerHTML = games.map((g) => {
      const active = selected && g.id === selected.id;
      const live = g.state === "in";
      return '<button type="button" class="live-game-tab ' + (active ? "active" : "") + '" data-game-id="' + esc(g.id) + '">' +
        (live ? '<span class="dot-live"></span>' : "") +
        (g.home.escudo ? '<img src="' + esc(g.home.escudo) + '" alt="">' : "") +
        esc(g.home.sigla || SIGLAS[g.home.nome] || g.home.nome.slice(0, 3)) + " " +
        (g.state === "pre" ? "×" : esc(g.home.score == null ? "-" : g.home.score) + "×" + esc(g.away.score == null ? "-" : g.away.score)) + " " +
        esc(g.away.sigla || SIGLAS[g.away.nome] || g.away.nome.slice(0, 3)) +
        (g.away.escudo ? '<img src="' + esc(g.away.escudo) + '" alt="">' : "") + "</button>";
    }).join("");
    switcher.querySelectorAll("[data-game-id]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        state.selecionado = btn.getAttribute("data-game-id") || "";
        state.selectionOrigin = "user";
        await renderPage();
        setTimeout(() => btn.scrollIntoView({ behavior: "smooth", inline: "center", block: "nearest" }), 30);
      });
    });
  }

  function statsSourceMeta(summary) {
    const provider = String(summary && summary.__fdgLiveMeta && summary.__fdgLiveMeta.statsProvider || "espn");
    const hasSportsDb = provider.includes("thesportsdb");
    const hasApiFootball = provider.includes("api-football");
    if (hasSportsDb || hasApiFootball) {
      const parts = ["ESPN"];
      if (hasApiFootball) parts.push("API-FOOTBALL");
      if (hasSportsDb) parts.push("THESPORTSDB");
      const complements = [];
      if (hasApiFootball) complements.push("API-Football");
      if (hasSportsDb) complements.push("TheSportsDB");
      const meta = summary && summary.__fdgLiveMeta || {};
      const preserved = meta.statsBestKnownApplied ? " O melhor estado factual já observado para a partida foi preservado para evitar regressão temporária da fonte." : "";
      return {
        badge: parts.join(" + "),
        note: "A ESPN é a fonte principal. Quando o feed ao vivo vem incompleto, métricas factuais são complementadas por " + complements.join(" e ") + "." + preserved + " O site não estima dados ausentes."
      };
    }
    return {
      badge: "ESPN",
      note: "Mostramos somente métricas disponibilizadas pela ESPN. O site não inventa dados ausentes."
    };
  }

  function renderStats(g, summary) {
    if (g && g.state === "pre") return '<div class="live-empty">As estatísticas serão exibidas após o início da partida.</div>';
    const rows = collectStats(g, summary);
    const allZeroPlaceholder = g && (g.state === "in" || g.state === "post") && rows.length > 0 && statsRowsFreshnessScore(rows) < 100;
    if (!rows.length || allZeroPlaceholder) return '<div class="live-empty">Estatísticas ainda indisponíveis nas fontes consultadas. O painel será atualizado quando houver dados confirmados.</div>';
    const names = '<div class="live-stats-head"><div>' + esc(g.home.nome) + '</div><div>comparativo</div><div>' + esc(g.away.nome) + '</div></div>';
    const sourceMeta = statsSourceMeta(summary);
    const essential = new Set(['Posse','Finalizações','Chutes no gol','Escanteios','Faltas','Amarelos','Vermelhos']);
    const main = rows.filter(r=>essential.has(r.label));
    const extra = rows.filter(r=>!essential.has(r.label));
    const previousDetails = document.querySelector('.live-stats-extra');
    const fixtureKey = statsFixtureKey(g);
    const expanded = previousDetails?.dataset.fixture===fixtureKey ? previousDetails.open : window.matchMedia('(min-width: 768px)').matches;
    const rowHtml = (r) => '<div class="live-stat-row">' +
      '<div class="live-stat-value"><strong>' + esc(r.home) + '</strong><div class="live-stat-mini"><span style="width:' + r.pct.toFixed(1) + '%"></span></div></div>' +
      '<div class="live-stat-label">' + esc(r.label) + (r.label === "Aproveitamento dos chutes" ? ' <small title="Chutes no gol ÷ finalizações">ⓘ</small>' : '') + '</div>' +
      '<div class="live-stat-value right"><strong>' + esc(r.away) + '</strong><div class="live-stat-mini"><span style="width:' + (100-r.pct).toFixed(1) + '%"></span></div></div>' +
      '</div>';
    const meta = summary?.__fdgLiveMeta || {};
    const observedAt=Number(meta.statsObservedAt||0);
    const time = observedAt>0 ? ' · leitura válida mais antiga: '+new Date(observedAt).toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'}) : '';
    return '<div class="live-stats live-stats-complete">'+names+main.map(rowHtml).join('')+(extra.length?'<details class="live-stats-extra" data-fixture="'+esc(fixtureKey)+'"'+(expanded?' open':'')+'><summary>Estatísticas complementares ('+extra.length+')</summary>'+extra.map(rowHtml).join('')+'</details>':'')+'<div class="live-stats-note">'+esc(sourceMeta.note+time)+'</div></div>';
  }

  function renderNextList(all, selected) {
    const now = Date.now();
    const next = all.filter((g) => g.date && g.date.getTime() > now && (!selected || !sameFixture(g, selected)))
      .sort((a, b) => a.date - b.date).slice(0, 6);
    if (!next.length) return "";
    return '<section class="panel live-subpanel"><div class="panel-inner"><div class="live-section-head"><h2>Próximos jogos</h2></div>' +
      '<div class="live-next-list">' + next.map((g) => {
        const canal = transmissionLabel(g);
        return '<div class="live-next-item"><div><div class="live-next-teams">' + esc(g.home.nome) + ' × ' + esc(g.away.nome) + '</div>' +
          (canal ? '<span class="live-next-channel">📺 ' + esc(canal) + '</span>' : '') + '</div><div class="live-next-meta">' + esc(competitionRoundText(g)) + '<br>' + esc(formatShort(g.date)) + '</div></div>';
      }).join("") + '</div></div></section>';
  }

  function competitionRoundText(g) {
    if (!g) return "";
    if (g.competitionKey === "brasileirao") return g.rodada ? "Rodada " + g.rodada : "Brasileirão";
    const parts = [g.competitionShort || g.competitionName || "Competição"];
    if (g.fase) parts.push(g.fase);
    if (Number(g.perna) === 1) parts.push("Partida 1 de 2");
    if (Number(g.perna) === 2) parts.push("Partida 2 de 2");
    if (Number(g.perna) === 2 && g.agregado_disponivel) parts.push("Agregado " + Number(g.agregado_mandante || 0) + "–" + Number(g.agregado_visitante || 0));
    return parts.join(" · ");
  }

  function renderMain(g, summary, all) {
    if (!g) {
      delete app.dataset.eventId;
      document.dispatchEvent(new CustomEvent('fdg:live-game-changed', { detail: { eventId: '' } }));
      app.innerHTML = '<div class="panel"><div class="panel-inner"><div class="live-empty">Nenhuma partida futura elegível foi encontrada no recorte selecionado. A agenda depende de dados publicados.</div></div></div>';
      return;
    }
    const s = gameState(g);
    const scoreVisible = s.key === "live" || s.key === "post";
    const score = scoreVisible
      ? '<div class="live-score">' + esc(g.home.score == null ? 0 : g.home.score) + ' × ' + esc(g.away.score == null ? 0 : g.away.score) + '</div>'
      : '<div class="live-vs">×</div>';
    const roundText = competitionRoundText(g);
    const delayed = g.adiado ? " · jogo adiado" : "";
    const countdown = countdownText(g);
    const venue = g.venue ? '<span>🏟️ <strong>' + esc(g.venue) + '</strong></span>' : "";
    const transmission = "";
    const goalLines = renderGoalsUnderTeams(g, summary);
    // A previsão pré-jogo permanece visível até a bola rolar. Durante a partida,
    // o mesmo conjunto de taxas alimenta a atualização Poisson condicional.
    const hasProbabilities = g.competitionKey === "brasileirao" && g.probabilitiesAvailable === true;
    const probabilityDesktop = s.key === "pre" && hasProbabilities ? renderPregameProbability(g, "desktop") : "";
    const probabilityMobile = s.key === "pre" && hasProbabilities ? renderPregameProbability(g, "mobile") : "";
    const placaresPreJogo = s.key === "pre" && hasProbabilities && window.FDGScoreCards
      ? window.FDGScoreCards.render(probabilityRowForGame(g), { context: "aovivo" }) : "";
    const probabilityHome = probabilityDesktop && probabilityDesktop.home ? probabilityDesktop.home : "";
    const probabilityDraw = probabilityDesktop && probabilityDesktop.draw ? probabilityDesktop.draw : "";
    const probabilityAway = probabilityDesktop && probabilityDesktop.away ? probabilityDesktop.away : "";
    contarVermelhos(g, summary);
    app.dataset.eventId = String(g.id || '');

    app.innerHTML = '<section class="live-main-card"><div class="live-card-inner">' +
      '<div class="live-round-row"><span class="live-round-badge">' + esc(roundText + delayed) + '</span>' +
      '<span class="live-state-badge ' + esc(s.key) + '">' + esc(s.label) + '</span></div>' +
      (probabilityDesktop ? '<div class="live-prob-kicker">Probabilidades pré-jogo · AF-Previsão</div>' : '') +
      '<div class="live-score-grid">' + teamLink(g.home, '<div class="live-team">' + probabilityHome + teamLogo(g.home) + '<div class="live-team-name">' + esc(g.home.nome) + '</div>' + goalLines.home + '<div class="live-team-abbr">' + esc(g.home.sigla || SIGLAS[g.home.nome] || "") + '</div></div>') +
      '<div class="live-score-center">' + probabilityDraw + score + '<div class="live-clock">' + esc(statusText(g)) + '</div>' +
      (s.key === "pre" ? '<div class="live-kickoff">Horário de Brasília</div>' : "") +
      (countdown ? '<div class="live-countdown" data-countdown-game="' + esc(g.id) + '">' + esc(countdown) + '</div>' : "") + '</div>' +
      teamLink(g.away, '<div class="live-team">' + probabilityAway + teamLogo(g.away) + '<div class="live-team-name">' + esc(g.away.nome) + '</div>' + goalLines.away + '<div class="live-team-abbr">' + esc(g.away.sigla || SIGLAS[g.away.nome] || "") + '</div></div>') + '</div>' +
      probabilityMobile +
      placaresPreJogo +
      (hasProbabilities ? renderProbabilidadeDinamica(g) : "") +
      '<div class="live-meta">' + venue + transmission + '</div>' +
      renderTransmission(g) +
      '<div class="live-message">' + esc(simpleMessage(g)) + '</div></div></section>' +
      '<section class="panel live-subpanel live-stats-panel"><div class="panel-inner"><div class="live-section-head"><h2>📊 Estatísticas</h2><span class="live-section-note">' + esc(statsSourceMeta(summary).badge) + '</span></div>' + renderStats(g, summary) + '</div></section>' +
      renderLineups(g, summary) +
      renderNextList(all, g);
    document.dispatchEvent(new CustomEvent('fdg:live-game-changed', { detail: { eventId: app.dataset.eventId || '' } }));
  }

  function scheduleMissingScorerRetry(eventId, summary) {
    clearTimeout(state.scorerRetryTimer);
    state.scorerRetryTimer = null;
    const current = currentSelectedGame();
    const expected = Math.max(0, Number(numericScore(current?.home?.score) || 0)) + Math.max(0, Number(numericScore(current?.away?.score) || 0));
    const integrity = summary?.__fdgLiveFacts?.integrity;
    // Sem facts também há autoria pendente; não esperar que o contrato ausente
    // declare missingScorers para começar a recuperação.
    const missing = integrity && Number(integrity.expectedGoals) === expected
      ? Math.max(0, Number(integrity.missingScorers || 0))
      : expected;
    if (!(missing > 0) || document.hidden || current?.state !== "in") return;
    state.scorerRetryTimer = setTimeout(() => {
      const current = currentSelectedGame();
      if (String(current && current.id || "") !== String(eventId || "") || document.hidden) return;
      renderPage();
    }, MISSING_SCORER_REFRESH_MS + 50);
  }

  function renderPage(expectedRefreshGeneration = null) {
    const renderSerial=++state.renderSerial, all=allGames(), {selected,priorities}=chooseGame(all), switchGames=priorities.length?priorities:(selected?[selected]:[]);
    renderSwitcher(switchGames,selected);
    const eventId=String(selected?.id||""), cached=eventId?state.resumoPorId[eventId]||null:null;
    renderMain(selected,cached,all); updateCountdowns(); updateFreshnessUi(selected);
    // IDs documentais (fdg-conmebol-...) nunca podem ser enviados como ESPN.
    // Mas um evento continental reconciliado com ID ESPN deve consultar facts
    // mesmo se a agenda local foi a fonte primária do card.
    if(!selected||!eventId||!selected.espnLeague)return;
    const scoreKey=`${numericScore(selected.home&&selected.home.score)??""}:${numericScore(selected.away&&selected.away.score)??""}`;
    const age=Date.now()-Number(state.summaryFetchedAt[eventId]||0), scoreChanged=state.summaryScoreKey[eventId]!==scoreKey;
    const expectedGoals=Math.max(0,Number(numericScore(selected.home?.score)||0))+Math.max(0,Number(numericScore(selected.away?.score)||0));
    const integrity=cached?.__fdgLiveFacts?.integrity;
    const missingScorers=integrity&&Number(integrity.expectedGoals)===expectedGoals
      ? Math.max(0,Number(integrity.missingScorers||0)) : expectedGoals;
    const summaryRefreshMs=selected.state==="in"&&missingScorers>0?MISSING_SCORER_REFRESH_MS:SUMMARY_REFRESH_MS;
    if(cached&&!scoreChanged&&age<summaryRefreshMs)return;
    if(state.summaryLoadingKey[eventId]===scoreKey)return;
    state.summaryLoadingKey[eventId]=scoreKey;
    loadSummary(selected).then((summary)=>{
      const current=currentSelectedGame();
      if(String(current?.id||"")!==eventId)return;
      if(expectedRefreshGeneration!==null&&expectedRefreshGeneration!==state.refreshGeneration)return;
      renderMain(current,summary,allGames()); updateCountdowns(); updateFreshnessUi(current);
      scheduleMissingScorerRetry(eventId, summary);
    }).catch(()=>{}).finally(()=>{if(state.summaryLoadingKey[eventId]===scoreKey)delete state.summaryLoadingKey[eventId];});
  }

  function updateCountdowns() {
    const all = allGames();
    document.querySelectorAll("[data-countdown-game]").forEach((el) => {
      const id = el.getAttribute("data-countdown-game");
      const g = all.find((x) => x.id === id);
      if (g) el.textContent = countdownText(g);
    });
  }

  function showAlert(msg) {
    if (!alertBox) return;
    if (!msg) {
      alertBox.classList.remove("show");
      alertBox.textContent = "";
      return;
    }
    alertBox.textContent = msg;
    alertBox.classList.add("show");
  }

  function sourceTimestampForGame(game) {
    if (!game) return 0;
    const direct = Number(game.sourceFetchedAt || 0);
    if (direct > 0) return direct;
    const league = String(game.espnLeague || DEFAULT_LEAGUE);
    return Number(state.espnSuccessByLeague[league] || 0);
  }

  function sourceFailureForGame(game) {
    if (!game) return null;
    const league = String(game.espnLeague || DEFAULT_LEAGUE);
    return state.espnFailureByLeague[league] || null;
  }

  function isLiveGame(game) {
    return Boolean(game && gameState(game).key === "live");
  }

  function isDisplayedDataStale(game, referenceMs = Date.now()) {
    if (!isLiveGame(game)) return false;
    if (String(game.source || "") !== "espn") return true;
    const sourceTs = sourceTimestampForGame(game);
    return !sourceTs || referenceMs - sourceTs > STALE_DATA_MS;
  }

  // UX-R5: presentation metadata only, derived from the runtime's real receipt timestamp.
  function updateFreshnessUi(selected) {
    const live = isLiveGame(selected);
    const sourceTs = sourceTimestampForGame(selected);
    const stale = isDisplayedDataStale(selected);
    const sourceFailure = sourceFailureForGame(selected);

    if (badge) {
      badge.classList.toggle("is-live", live && !stale && !sourceFailure);
      badge.classList.toggle("is-stale", Boolean(live && (stale || sourceFailure)));
      badge.classList.toggle("is-error", Boolean(state.ultimaFalha));

      if (state.ultimaFalha) {
        badge.textContent = sourceTs
          ? "Dado preservado · ESPN " + formatClockTime(new Date(sourceTs))
          : "Fonte temporariamente indisponível";
      } else if (live && sourceFailure) {
        badge.textContent = sourceTs
          ? "Dado preservado · ESPN " + formatClockTime(new Date(sourceTs))
          : "Reconectando à ESPN…";
      } else if (stale) {
        badge.textContent = sourceTs
          ? "Atualização atrasada · ESPN " + formatClockTime(new Date(sourceTs))
          : "Reconectando à ESPN…";
      } else if (live && sourceTs) {
        badge.textContent = "ESPN · " + formatClockTime(new Date(sourceTs)) + " · 10s";
      } else if (state.ultimaAtualizacao) {
        badge.textContent = "Atualizado " + formatClockTime(state.ultimaAtualizacao) + " · 30s";
      } else {
        badge.textContent = "Conectando à ESPN…";
      }
      const receipt = sourceTs || (!live && state.ultimaAtualizacao instanceof Date ? state.ultimaAtualizacao.getTime() : 0);
      if (receipt && Number.isFinite(receipt) && receipt <= Date.now()+60000) {
        badge.dataset.fdgNativeAt = new Date(receipt).toISOString();
        badge.dataset.fdgNativePrefix = state.ultimaFalha || (live && sourceFailure) ? "Dado preservado · recebido" : stale ? "Atualização atrasada · recebido" : "Recebido";
        window.FDGReleaseShell?.tickNative?.();
      } else { delete badge.dataset.fdgNativeAt; delete badge.dataset.fdgNativePrefix; }
    }

    if (state.ultimaFalha) {
      const suffix = sourceTs ? " Último dado ESPN recebido às " + formatClockTime(new Date(sourceTs)) + "." : "";
      showAlert("A ESPN não respondeu nesta tentativa. O último dado válido permanece identificado na tela e uma nova tentativa ocorrerá automaticamente." + suffix);
    } else if (live && sourceFailure) {
      const suffix = sourceTs ? " O placar exibido foi recebido às " + formatClockTime(new Date(sourceTs)) + "." : "";
      showAlert("A ESPN não respondeu para esta partida na tentativa mais recente. O dado anterior foi preservado e o site já está tentando reconectar." + suffix);
    } else if (stale) {
      showAlert("A atualização desta partida está atrasada. O placar exibido está identificado como preservado e uma nova consulta à ESPN foi acionada.");
    } else {
      showAlert("");
    }
  }

  function currentSelectedGame() {
    try {
      return chooseGame(allGames()).selected || null;
    } catch (_) {
      return null;
    }
  }

  function scheduleNextRefresh(delay = IDLE_REFRESH_MS, reason = "timer") {
    clearTimeout(state.timer);
    state.timer = setTimeout(() => refresh(reason), Math.max(0, Number(delay) || 0));
  }

  function requestImmediateRefresh(reason) {
    if (document.hidden) {
      state.refreshRequested = true;
      state.pendingRefreshReason = reason || "visible";
      return;
    }

    const now = Date.now();
    if (now - state.immediateRefreshAt < IMMEDIATE_REFRESH_DEBOUNCE_MS) return;
    state.immediateRefreshAt = now;
    clearTimeout(state.timer);

    if (state.carregando) {
      state.refreshRequested = true;
      state.pendingRefreshReason = reason || "superseded";
      // Invalida a geração atual antes do abort para impedir que uma resposta
      // velha redesenhe a tela enquanto a atualização nova é preparada.
      state.refreshGeneration += 1;
      abortActiveFetches();
      return;
    }

    state.refreshRequested = false;
    state.pendingRefreshReason = "";
    refresh(reason || "immediate");
  }

  async function refresh(reason = "timer") {
    if (document.hidden) {
      state.refreshRequested = true;
      state.pendingRefreshReason = reason;
      return;
    }
    if (state.carregando) {
      state.refreshRequested = true;
      state.pendingRefreshReason = reason;
      return;
    }

    clearTimeout(state.timer);
    state.carregando = true;
    state.carregandoDesde = Date.now();
    state.ultimaTentativa = new Date();
    const generation = ++state.refreshGeneration;

    try {
      if (state.primeiraCarga) {
        await loadLocal();
        if (generation !== state.refreshGeneration) return;
        // Primeira pintura com o último snapshot local antes de qualquer chamada remota.
        renderPage(generation);
      }
      if (generation !== state.refreshGeneration) return;

      const transmissionPromise = loadTransmissions().catch((error) => { console.warn("Transmissões temporariamente indisponíveis:", error); });
      const scoreboardHealth = await loadScoreboard();
      if (generation !== state.refreshGeneration) return;

      state.ultimaAtualizacao = new Date();
      state.ultimaFalha = "";
      state.primeiraCarga = false;
      renderPage(generation);
      transmissionPromise.then(() => { if (generation === state.refreshGeneration) renderPage(generation); });

      // Se apenas outra competição falhou, a partida selecionada continua marcada
      // pela sua própria fonte/idade; não transformamos uma falha parcial em erro
      // global. O mapa por liga é consumido por updateFreshnessUi().
      if (scoreboardHealth && scoreboardHealth.failedLeagues && scoreboardHealth.failedLeagues.length) {
        updateFreshnessUi(currentSelectedGame());
      }
    } catch (e) {
      const superseded = generation !== state.refreshGeneration || (isAbortError(e) && state.refreshRequested);
      if (!superseded) {
        console.warn("Ao vivo indisponível:", e);
        state.ultimaFalha = e && e.message ? e.message : String(e);
        if (state.primeiraCarga) {
          try {
            await loadLocal();
            if (generation !== state.refreshGeneration) return;
            state.primeiraCarga = false;
            renderPage(generation);
            loadTransmissions().then(() => { if (generation === state.refreshGeneration) renderPage(generation); }).catch(() => {});
          } catch (_) {
            if (app) app.innerHTML = '<div class="panel"><div class="panel-inner"><div class="live-empty">Não foi possível carregar a agenda agora. Tente novamente em alguns instantes.</div></div></div>';
          }
        }
        updateFreshnessUi(currentSelectedGame());
      }
    } finally {
      state.carregando = false;
      state.carregandoDesde = 0;

      if (state.refreshRequested && !document.hidden) {
        const nextReason = state.pendingRefreshReason || "pending";
        state.refreshRequested = false;
        state.pendingRefreshReason = "";
        scheduleNextRefresh(0, nextReason);
      } else {
        const selected = currentSelectedGame();
        scheduleNextRefresh(isLiveGame(selected) ? LIVE_REFRESH_MS : IDLE_REFRESH_MS, "timer");
      }
    }
  }

  function freshnessWatchdog() {
    if (document.hidden) return;
    const selected = currentSelectedGame();
    if (!isLiveGame(selected)) return;

    const now = Date.now();
    const stale = isDisplayedDataStale(selected, now);
    if (!stale) return;

    updateFreshnessUi(selected);

    const lastAttemptAt = state.ultimaTentativa instanceof Date ? state.ultimaTentativa.getTime() : 0;
    const requestTooOld = state.carregando && state.carregandoDesde > 0 && now - state.carregandoDesde > FETCH_TIMEOUT_MS + 1500;
    const canRetry = !lastAttemptAt || now - lastAttemptAt >= Math.min(LIVE_REFRESH_MS, 10000);
    if (requestTooOld || canRetry) requestImmediateRefresh("freshness-watchdog");
  }

  document.addEventListener("click", (event) => {
    const button = event.target.closest(".live-embed-open");
    if (button) {
      event.preventDefault();
      openLiveMedia(button);
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && liveMediaModal) closeLiveMedia();
  });

  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) requestImmediateRefresh("visibilitychange");
  });

  window.addEventListener("pageshow", () => {
    requestImmediateRefresh("pageshow");
  });

  window.addEventListener("focus", () => {
    requestImmediateRefresh("focus");
  });

  window.addEventListener("online", () => {
    requestImmediateRefresh("online");
  });

  state.tickTimer = setInterval(updateCountdowns, 1000);
  state.freshnessTimer = setInterval(freshnessWatchdog, FRESHNESS_CHECK_MS);
  requestImmediateRefresh("initial");

})();
