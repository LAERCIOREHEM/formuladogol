import { dailyRecord, renderReport } from './health-report.js';
import { sendMail, mailConfig, maskAddress } from './mailer.js';
import { aiUsageSummary, providerUsageSummary, postgamePublicCostSummary } from './ai-usage.js';
import { readBillingUsage, nextMonthUtc, CF_BILLING_AUDIT_VERSION, billingTransition, verifiedPeriod } from './cloudflare-billing-audit.js';
import { fetchWorkersAnalyticsGraphQL, reconcileWorkersAnalytics } from './workers-graphql-reconciliation.js';
export { summarizeCloudflareWorkersUsage } from './cloudflare-billing-audit.js';
import { OPS_INTELLIGENCE_CONSTANTS, opsIntelligenceStatus } from './ops-intelligence.js';
import { buildActionCenter, healthActionMessage, healthActionDigestLines, healthYellowDecision, HEALTH_ACTION_CENTER_VERSION } from './health-action-center.js';

const SITE = 'https://formuladogol.com.br';
const ORCH = 'https://orchestrator.formuladogol.com.br';
const SNAPSHOT_TTL_MS = 5 * 60_000;
const DAILY_HOUR_BRT = 8;
const DAILY_RECOVERY_END_HOUR_BRT = 12; // exclusivo: recupera até 11:59 BRT
const DAILY_RETRY_MS = 15 * 60_000;
export const BILLING_TRANSITION_VERSION = 3;
const CF_WAIT_MS = 15 * 60_000;
const CF_BILLING_CACHE_MS = 60 * 60_000;
const CF_BILLING_COST_WARNING_USD = 50; // apenas alerta de observação, não limite de cobrança
export const HEALTH_POLICY_VERSION = 15;
export const HUNTER_DAILY_WARNING_USD = 5;
export const HUNTER_DAILY_CRITICAL_USD = 10;
const ONE_SHOT_REPORT_DATE = "2026-10-17";
const ONE_SHOT_REPORT_KEY = "health_digest_r10r17_9_once_2026_10_17";

function text(v) { return String(v ?? '').trim(); }
function n(v) { const x = Number(v); return Number.isFinite(x) ? x : 0; }
function iso(ms = Date.now()) { return new Date(ms).toISOString(); }
function safeJson(s, f = null) { try { return JSON.parse(s); } catch (_) { return f; } }
function clamp(v,min,max){ return Math.min(max,Math.max(min,v)); }
function pct(v,total){ return total>0?(n(v)/n(total))*100:0; }
function fmtNum(v){ return new Intl.NumberFormat('pt-BR',{maximumFractionDigits:0}).format(n(v)); }
function fmtPct(v){ return `${n(v).toFixed(2).replace('.',',')}%`; }
function fmtUsd(v){ return `US$ ${n(v).toFixed(2)}`; }
function fmtUsd4(v){ return `US$ ${n(v).toFixed(4)}`; }
function ageLabel(value,now=Date.now()){
  const ms=Date.parse(text(value)); if(!Number.isFinite(ms)) return '—';
  const mins=Math.max(0,Math.floor((now-ms)/60_000)); const h=Math.floor(mins/60); const m=mins%60;
  return h>0?`${h}h${String(m).padStart(2,'0')}`:`${m}min`;
}
function missingPublicLabel(row){
  const missing=[]; if(!(n(row?.publico)>0)) missing.push('público'); if(!(n(row?.renda)>0)) missing.push('renda');
  return missing.join(' + ')||'nenhum';
}
function brParts(now = Date.now()) {
  const parts = new Intl.DateTimeFormat('en-CA', { timeZone:'America/Sao_Paulo', year:'numeric', month:'2-digit', day:'2-digit', hour:'2-digit', minute:'2-digit', hourCycle:'h23' }).formatToParts(new Date(now));
  const g = (t) => parts.find((p) => p.type === t)?.value || '';
  return { date:`${g('year')}-${g('month')}-${g('day')}`, hour:Number(g('hour')), minute:Number(g('minute')) };
}
function fmtDate(v) {
  const ms = Date.parse(text(v)); if (!Number.isFinite(ms)) return text(v) || '—';
  return new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',dateStyle:'short',timeStyle:'short'}).format(new Date(ms));
}
function fmtDateOnly(v){
  const raw=text(v); const m=/^(\d{4})-(\d{2})-(\d{2})/.exec(raw); if(!m) return raw||'—';
  return `${m[3]}/${m[2]}/${m[1]}`;
}
function dateOnly(v){ return (/^(\d{4}-\d{2}-\d{2})/.exec(text(v))||[])[1]||''; }
async function metaGet(env,key){ const r=await env.DB.prepare('SELECT value FROM health_monitor_meta WHERE key=?').bind(key).first(); return text(r?.value); }
async function metaPut(env,key,value){ await env.DB.prepare(`INSERT INTO health_monitor_meta(key,value,updated_at) VALUES(?,?,CURRENT_TIMESTAMP) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=CURRENT_TIMESTAMP`).bind(key,String(value ?? '')).run(); }
async function fetchJson(url, timeout=10000) {
  const c=new AbortController(); const t=setTimeout(()=>c.abort(),timeout);
  try { const r=await fetch(url,{cache:'no-store',signal:c.signal}); const body=await r.json().catch(()=>null); return {ok:r.ok,status:r.status,body}; }
  catch(e){ return {ok:false,status:0,error:text(e?.message||e)}; } finally { clearTimeout(t); }
}

// Pages: falha isolada do fetch feito de dentro do Worker não equivale a
// queda confirmada no navegador público. Duas URLs HTML alternativas e dois
// ciclos independentes são exigidos antes de pedir ação manual.
// Não seguir redirects indiscriminados: valida HTTP 200 e content-type HTML.
export async function probePagesAvailability(base, request=fetch) {
  const origin=String(base||SITE).replace(/\/+$/,'');
  const checks=[];
  for(const path of ['/', '/index.html']) {
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),7000);
    try {
      const response=await request(origin+path,{
        method:'GET', cache:'no-store', redirect:'follow',
        headers:{Accept:'text/html'},
        signal:controller.signal
      });
      const contentType=String(response?.headers?.get?.('content-type')||'');
      const success=response?.status===200 && /text\/html/i.test(contentType);
      checks.push({path,status:Number(response?.status)||0,ok:success,
        reason:success?'ok':!contentType?'content_type_missing':'http_or_content_type'});
      if(success) return {ok:true,status:200,checks};
    } catch(error) {
      checks.push({path,status:0,ok:false,reason:String(error?.name||error?.message||'network_error').slice(0,100)});
    } finally {clearTimeout(timer);}
  }
  return {ok:false,status:checks.at(-1)?.status||0,checks};
}

export function classifyPagesAvailability(probe, previous=null, now=Date.now()) {
  if(probe?.ok===true) return {severity:'green',detail:'HTTP 200 · Pages acessível',failedCycles:0,firstFailureAt:null,checks:probe.checks||[]};
  const last=previous?.pagesAvailability||null;
  const lastAt=Date.parse(String(previous?.at||''));
  const firstAt=Date.parse(String(last?.firstFailureAt||''));
  const validPrevious=Number(last?.failedCycles)>0 &&
    Number.isFinite(lastAt) && now-lastAt>=4*60_000 && now-lastAt<=15*60_000 &&
    Number.isFinite(firstAt) && now-firstAt<=20*60_000;
  const failedCycles=validPrevious?Number(last.failedCycles)+1:1;
  const firstFailureAt=validPrevious?last.firstFailureAt:new Date(now).toISOString();
  const reasons=(probe?.checks||[]).map(c=>c.path+': '+(c.status?('HTTP '+c.status):c.reason)).join(' | ');
  return {
    severity:failedCycles>=2?'red':'yellow',
    detail:(failedCycles>=2?'indisponibilidade confirmada':'instabilidade em observação, sem intervenção manual')
      +' · '+reasons,
    failedCycles,firstFailureAt,checks:probe?.checks||[]
  };
}

// The health cron runs every five minutes. Never keep a cache entry across
// a UTC cycle boundary or a severity deadline, even with a fresh snapshot.
function reusableBilling(cf,now,observation){
  if(observation && (observation.error || observation.audit?.ok!==cf?.ok ||
     observation.audit?.workers?.status!==cf?.workers?.status ||
     observation.audit?.workers?.periodStart!==cf?.workers?.periodStart ||
     observation.audit?.workers?.cpuMs!==cf?.workers?.cpuMs ||
     observation.audit?.workers?.requests!==cf?.workers?.requests ||
     observation.audit?.billedCost!==(cf?.reportedSubtotal??cf?.billedCost) ||
     (cf?.workers?.status!=='verified' &&
       (observation.audit?.rowCount!==cf?.rowCount ||
        observation.audit?.inCycleRows!==cf?.inCycleRows ||
        observation.audit?.metricDiagnostics?.unrecognizedRows!==cf?.metricDiagnostics?.unrecognizedRows ||
        JSON.stringify(observation.audit?.excluded)!==JSON.stringify(cf?.excluded))))) return false;
  if(cf?.transitionVersion!==BILLING_TRANSITION_VERSION || cf.auditVersion!==CF_BILLING_AUDIT_VERSION ||
    cf.reconciliationVersion!==2 || !cf.workers) return false;
  const age=now-Date.parse(cf.at);
  const t=cf.transition;
  if(t){
    const deadline=t.phase==='pending'?Date.parse(t.firstDayClosedAt):t.phase==='delayed'?Date.parse(t.warningAt):Infinity;
    return age>=0 && age<CF_WAIT_MS && now<deadline;
  }
  return age>=0 && age<(cf.ok?CF_BILLING_CACHE_MS:CF_WAIT_MS) &&
    (!cf.workers.periodEnd || now<Date.parse(cf.workers.periodEnd));
}

export async function cloudflareBillingSummary(env, now=Date.now(),observation=null) {
  const token=text(env.CLOUDFLARE_BILLING_READ_TOKEN);
  const account=text(env.AI_GATEWAY_ACCOUNT_ID);
  if(!token||!account) return {configured:false,ok:false,reason:'not_configured'};
  const cache=safeJson(await metaGet(env,'cloudflare_billing_cache'),null);
  if(reusableBilling(cache,now,observation)) return cache;
  const prior=verifiedPeriod(cache) || cache?.lastVerified || null;
  const save=async out=>{
    out.transitionVersion=BILLING_TRANSITION_VERSION;
    out.lastVerified=verifiedPeriod(out) || out.transition?.history || prior;
    await metaPut(env,'cloudflare_billing_cache',JSON.stringify(out));
    return out;
  };
  try {
    const {error,rows,audit,range,history}=observation || await readBillingUsage(env,now,fetch,prior);
    if(error) return save({configured:true,ok:false,at:iso(now),reason:error,range});
    const out={...audit,range};
    out.transition=billingTransition(rows,out,prior || history,now);
    if(out.transition?.partial){
      // Keep published spend and individual readings visible without certifying a total.
      out.reportedSubtotal=out.billedCost;
      out.billedCost=null;
      out.workersBilledCost=null;
      out.workers={...out.workers,billedCost:null};
      const w=out.workers;
      out.transition.knownUsagePct=Math.max(w.cpuUsedPct??0,w.requestUsedPct??0);
      out.transition.costWarning=out.currency==='USD' && out.reportedSubtotal>=CF_BILLING_COST_WARNING_USD;
    }
    const start=out.workers?.periodStart || out.transition?.since;
    const end=out.workers?.periodEnd || (start && iso(nextMonthUtc(start)));
    let analytics={status:'unavailable',reason:'billing_cycle_unavailable'};
    if(start && end && Date.parse(start)<now && now<Date.parse(end)) {
      const through=new Date(Math.min(now,Date.parse(end)-1)).toISOString();
      analytics=await fetchWorkersAnalyticsGraphQL({
        token:text(env.CLOUDFLARE_ANALYTICS_READ_TOKEN),
        account,start,end:through,periodEnd:end
      });
    }
    out.analytics=analytics;
    if(out.transition && analytics.status==='estimated'){
      const peak=100*Math.max(analytics.cpuMs/out.workers.cpuIncludedMs,analytics.requests/out.workers.requestsIncluded);
      out.transition.usageWarning=peak>=80;
    }
    out.reconciliation=reconcileWorkersAnalytics(out,analytics);
    out.reconciliationVersion=2;
    return save(out);
  } catch {
    return save({configured:true,ok:false,at:iso(now),reason:'billing_read_failed'});
  }
}

function indicator(id,label,severity,detail=''){ return {id,label,severity,detail}; }
function worst(indicators){ return indicators.some(x=>x.severity==='red')?'red':indicators.some(x=>x.severity==='yellow')?'yellow':'green'; }

export function reliabilityIntelligenceIndicators({orchestratorHealth={},orchestratorStatus={},reliabilitySnapshot={},factualAudit={},ragManifest={},opsIntelligence={}}={}) {
  const reliabilityState=text(orchestratorStatus?.reliabilityState)||text(reliabilitySnapshot?.state);
  const sportingReady=orchestratorHealth?.sportingSnapshotIntegrityGuard===true && Number(orchestratorHealth?.sportingSnapshotIntegrityGuardVersion||0)>=1;
  let sportingSeverity='yellow';
  if(!sportingReady) sportingSeverity='red';
  else if(reliabilityState==='CRITICAL') sportingSeverity='red';
  else if(reliabilityState==='DEGRADED') sportingSeverity='yellow';
  else if(reliabilityState==='CORE_GREEN'||reliabilityState==='ENRICHMENT_PENDING') sportingSeverity='green';
  const sporting=indicator('sporting-integrity','Sporting Integrity / R10R16',sportingSeverity,
    `${sportingReady?'guard ativo':'guard indisponível'} · estado ${reliabilityState||'não reportado'} · FINAL monotônico + AF/snapshot`);

  const critical=n(factualAudit?.total_criticos), warnings=n(factualAudit?.total_avisos);
  const factualKnown=Number(factualAudit?.schema_version||0)>=2;
  const factual=indicator('factual-integrity','Integridade Factual / Público & Renda',
    !factualKnown?'yellow':critical>0?'red':warnings>0?'yellow':'green',
    !factualKnown?'auditoria R10R16.1 indisponível':`${critical} crítico(s) · ${warnings} aviso(s) · field quarantine ativo`);

  const collections=Array.isArray(ragManifest?.collections)?ragManifest.collections.length:0;
  const ragReady=Number(ragManifest?.schema_version||0)>=2 && collections>0;
  const ragRuntime=ragManifest?.production_rag_enabled===true;
  const runtimeReady=opsIntelligence?.rag?.ready===true && Number(opsIntelligence?.rag?.chunkCount||0)>0;
  const ragSeverity=!ragReady||!ragRuntime?'red':runtimeReady?'green':'yellow';
  const rag=indicator('rag-runtime','Knowledge Base / RAG Runtime',ragSeverity,
    !ragReady?'manifesto/corpus RAG indisponível':!ragRuntime?'manifesto desativou runtime':runtimeReady?`ATIVO · ${n(opsIntelligence?.rag?.sourceCount)} fonte(s) · ${n(opsIntelligence?.rag?.chunkCount)} chunk(s) · zero IA por retrieval`:`runtime aquecendo/índice indisponível · ${(opsIntelligence?.rag?.problems||[]).join(', ')||'sem detalhe'}`);

  const controlFlags=[
    orchestratorHealth?.reliabilityControlPlane===true,
    orchestratorHealth?.reliabilityDiagnosticArtifact===true,
    orchestratorHealth?.reliabilityIncidentRegressionSuite===true,
    orchestratorHealth?.reliabilityCorrelationId===true,
  ];
  const controlReady=controlFlags.every(Boolean);
  const control=indicator('ops-control-plane','Operational Diagnostics / Control Plane',controlReady?'green':'red',
    controlReady?'diagnóstico JSON + incident codes + correlation ID + regression suite ativos':'control plane incompleto');
  const mcpReady=opsIntelligence?.mcp?.enabled===true && opsIntelligence?.mcp?.readOnly===true && text(opsIntelligence?.mcp?.protocolVersion)===OPS_INTELLIGENCE_CONSTANTS.mcpProtocolVersion;
  const mcp=indicator('mcp-ops','MCP Ops / Read-only Gateway',mcpReady?'green':'yellow',
    mcpReady?`ATIVO · MCP ${text(opsIntelligence?.mcp?.protocolVersion)} · ${n(opsIntelligence?.mcp?.tools)} tools / ${n(opsIntelligence?.mcp?.resources)} resources · somente leitura`:'gateway MCP indisponível ou contrato read-only não comprovado');
  return [sporting,factual,rag,control,mcp];
}
function icon(s){ return s==='info'?'🔵':s==='red'?'🔴':s==='yellow'?'🟡':'🟢'; }
export function cloudflareSeverity(cf){
  if(['http_401','http_403'].includes(cf?.reason)) return 'red';
  if(cf?.transition) {
    const t=cf.transition;
    if(t.knownUsagePct>=100) return 'red';
    if(t.knownUsagePct>=80 || t.costWarning || t.usageWarning || t.phase==='overdue') return 'yellow';
    return ['pending','delayed'].includes(t.phase)?'info':'yellow';
  }
  if(!cf?.configured||!cf?.ok||!cf?.workers) return 'yellow';
  const w=cf.workers;
  if(w.status!=='verified') return 'yellow';
  const actual=Math.max(w.cpuUsedPct??0,w.requestUsedPct??0);
  const projected=Math.max(w.projectedCpuPct??0,w.projectedRequestPct??0);
  if(w.currentOverageUsd>0||actual>=100) return 'red';
  if(cf.billedCost==null||actual>=80||projected>=80) return 'yellow';
  if(cf.currency==='USD'&&cf.billedCost!=null&&cf.billedCost>=CF_BILLING_COST_WARNING_USD)
    return 'yellow'; // custo variável da conta, não consumo CPU
  return 'green';
}
function cloudflareDetail(cf){
  if(!cf?.configured) return 'Billing Read não configurado';
  if(cf.transition) {
    const t=cf.transition;
    const missing=(t.missing||[]).map(k=>k==='cpuMs'?'CPU':'requisições').join(' e ');
    const message=t.phase==='overdue'?'Há pelo menos 72h sem confirmação de '+missing+' no ciclo de ':
      'A Cloudflare ainda está consolidando '+missing+' do ciclo de ';
    const risk=t.knownUsagePct>=80?'Consumo já publicado · '+fmtPct(t.knownUsagePct)+' da franquia de '+
      (cf.workers.cpuMs!=null?'CPU':'requisições')+'. ':
      t.costWarning?'Custo já publicado na conta · USD '+cf.reportedSubtotal.toFixed(2)+'. ':
      t.usageWarning?'Uso estimado atingiu pelo menos 80% da franquia. ':'';
    const usage=cf.analytics?.status==='estimated'?
      ' Estimativa operacional da conta · CPU '+fmtNum(cf.analytics.cpuMs)+' ms · '+fmtNum(cf.analytics.requests)+' requisições.':'';
    return risk+message+fmtDate(t.since)+' BRT.'+usage;
  }
  if(!cf?.ok) return `faturamento sem validação (${text(cf?.reason)||'ciclo indisponível'})`;
  const w=cf.workers||{};
  if(w.reason==='missing_workers_standard_metrics')
    return 'A leitura de CPU e requisições não pôde ser validada. Verificar a integridade dos dados de Workers Standard.';
  if(w.status!=='verified')
    return `CPU/requests sem confirmação · ${text(w.reason)||'dados incompletos'} · conferir detalhamento`;
  const extra=cf.billedCost==null?' · custo agregado inconclusivo':'';
  const total=cf.currency==='USD'&&cf.billedCost!=null
    ?` · custo variável conta USD ${cf.billedCost.toFixed(2)} (todos os produtos)`:'';
  return `CPU ${fmtNum(w.cpuMs)} / ${fmtNum(w.cpuIncludedMs)} ms (${fmtPct(w.cpuUsedPct)}) · requests ${fmtNum(w.requests)} / ${fmtNum(w.requestsIncluded)} (${fmtPct(w.requestUsedPct)})${total}${extra}`;
}

export function githubActionsSeverity({ dormant=false, dispatches=0, previousDispatches=0, pendingPostgameTasks=0, hoursToNext=Infinity, hasPrevious=false } = {}) {
  const current=n(dispatches);
  const previous=n(previousDispatches);
  const increased=hasPrevious && current>previous;
  const quietWindow=dormant && n(pendingPostgameTasks)===0 && Number(hoursToNext)>72;
  if (quietWindow && increased) {
    const delta=current-previous;
    return {severity:'red',detail:`${current} dispatch(es) /24h · +${delta} novo(s) em modo dormant sem tarefa pendente`};
  }
  // R10R17.6: volume alto não é incidente sem falha, loop ou gasto anômalo comprovados.
  if (current>8) return {severity:'green',detail:`${current} dispatch(es) nas últimas 24h · atividade elevada (informativo; sem loop confirmado)`};
  if (quietWindow) return {severity:'green',detail:`${current} dispatch(es) nas últimas 24h · estável; nenhum novo dispatch anômalo em modo dormant`};
  return {severity:'green',detail:`${current} dispatch(es) nas últimas 24h`};
}

export function isDailyDigestDue(br,lastDate){
  const hour=Number(br?.hour);
  return hour>=DAILY_HOUR_BRT && hour<DAILY_RECOVERY_END_HOUR_BRT && text(lastDate)!==text(br?.date);
}

export function dailyDigestDecision(br,lastDate,{lastAttemptAt='',now=Date.now()}={}){
  if(text(lastDate)===text(br?.date)) return {state:'sent',due:false};
  const hour=Number(br?.hour);
  if(hour<DAILY_HOUR_BRT) return {state:'waiting',due:false};
  if(hour>=DAILY_RECOVERY_END_HOUR_BRT) return {state:'missed',due:false};
  const lastMs=Date.parse(text(lastAttemptAt));
  if(Number.isFinite(lastMs)&&now-lastMs<DAILY_RETRY_MS){
    return {state:'retry_wait',due:false,nextAttemptAt:iso(lastMs+DAILY_RETRY_MS)};
  }
  return {state:lastAttemptAt?'retrying':'pending',due:true};
}

export function continentalAgendaHealth(agenda = {}, now = Date.now()) {
  const integrity = agenda?.integridade_continental || {};
  const missing = Array.isArray(integrity?.faltantes) ? integrity.faltantes : [];
  const games = Array.isArray(agenda?.jogos) ? agenda.jogos : [];
  const continental = games.filter((g) => ['libertadores','sul_americana'].includes(String(g?.competicao_chave || '')));
  const next = continental
    .map((g) => ({...g, when: Date.parse(String(g?.data_iso || ''))}))
    .filter((g) => Number.isFinite(g.when) && g.when >= now - 6 * 3600000)
    .sort((a,b) => a.when - b.when)[0];
  if (missing.length) return { severity:'red', detail:`${missing.length} jogo(s) oficial(is) ausente(s) da agenda continental` };
  if (String(integrity?.status || '') !== 'ok') return { severity:'yellow', detail:'integridade continental ainda não confirmada pela agenda publicada' };
  const fallback = Number(integrity?.fallbacks_documentais_ativos || 0);
  const nextText = next ? `${text((next.mandante||{}).nome)} x ${text((next.visitante||{}).nome)} · ${fmtDate(next.data_iso)}` : 'nenhum jogo continental próximo no recorte';
  // Fallback documental oficial e agenda íntegra são defesa contra ausências, não falha.
  return { severity: 'green', detail:`${nextText}${fallback>0?` · ${fallback} fallback(s) CONMEBOL válido(s) (informativo)`:''}` };
}

export async function collectHealthSnapshot(env, monitor = null, now = Date.now(), force = false, billing=null) {
  const previous = safeJson(await metaGet(env,'snapshot'),null);
  if (!force && previous?.dailyDigestVersion===DAILY_DIGEST_VERSION && previous.billingTransitionVersion===BILLING_TRANSITION_VERSION &&
      ((!billing && !previous.cloudflareBilling?.workers) || reusableBilling(previous.cloudflareBilling,now,billing)) &&
      Number(previous.policyVersion) === HEALTH_POLICY_VERSION && now-(Date.parse(previous.at)||0)<SNAPSHOT_TTL_MS) return previous;
  const [site, publicAudit, factualAuditResponse, ragManifestResponse, reliabilitySnapshotResponse, continentalAgendaResponse, orchHealth, orchStatus, ai, providers, post, postRowsRaw, postCost, cfBilling, opsIntelligence] = await Promise.all([
    probePagesAvailability(text(env.SITE_BASE)||SITE),
    fetchJson(`${text(env.SITE_BASE)||SITE}/dados-br/auditoria-publicos.json`),
    fetchJson(`${text(env.SITE_BASE)||SITE}/dados-br/auditoria-publicos-identidade.json`),
    fetchJson(`${text(env.SITE_BASE)||SITE}/dados-br/rag-manifest.json`),
    fetchJson(`${text(env.SITE_BASE)||SITE}/dados-br/estado-confiabilidade.json`),
    fetchJson(`${text(env.SITE_BASE)||SITE}/dados-br/agenda-clubes-br.json`),
    fetchJson(`${ORCH}/health`), fetchJson(`${ORCH}/status`), aiUsageSummary(env,24), providerUsageSummary(env,24,now),
    env.DB.prepare(`SELECT COUNT(*) total,
      COALESCE(SUM(CASE WHEN league='bra.1' AND public_status='resolved' THEN 1 ELSE 0 END),0) public_resolved,
      COALESCE(SUM(CASE WHEN league='bra.1' AND public_status='pending' THEN 1 ELSE 0 END),0) public_searching,
      COALESCE(SUM(CASE WHEN league='bra.1' AND public_status='overdue' THEN 1 ELSE 0 END),0) public_overdue,
      COALESCE(SUM(CASE WHEN league='bra.1' AND public_status='budget_guard' THEN 1 ELSE 0 END),0) public_budget_guard,
      COALESCE(SUM(CASE WHEN league='bra.1' AND public_status NOT IN ('resolved','not_applicable','eligibility_pending') THEN 1 ELSE 0 END),0) public_pending,
      COALESCE(SUM(CASE WHEN league<>'bra.1' AND TRIM(league)<>'' THEN 1 ELSE 0 END),0) public_not_applicable,
      COALESCE(SUM(CASE WHEN TRIM(league)='' THEN 1 ELSE 0 END),0) public_eligibility_pending,
      COALESCE(SUM(CASE WHEN league='bra.1' AND highlight_status NOT IN ('resolved','not_applicable','eligibility_pending') THEN 1 ELSE 0 END),0) highlight_pending,
      COALESCE(SUM(CASE WHEN league='bra.1' AND highlight_status NOT IN ('resolved','not_applicable','eligibility_pending') AND (final_at IS NULL OR TRIM(final_at)='' OR datetime(final_at) IS NULL OR datetime(final_at)<=datetime(?,'-2 hours')) THEN 1 ELSE 0 END),0) highlight_overdue
      FROM postgame_fastlane`).bind(iso(now)).first(),
    env.DB.prepare(`SELECT p.event_id,p.home,p.away,p.home_score,p.away_score,p.kickoff,p.final_at,
      p.publico,p.publico_pagante,p.renda,p.public_status,p.public_attempts,p.public_last_at,p.public_next_at,p.public_last_error,
      c.round,c.stadium,a.deterministic_checks,a.mini_attempts,a.sol_attempts,a.last_model,a.last_phase,
      (SELECT COUNT(*) FROM postgame_source_cache sc WHERE sc.event_id=p.event_id) source_count
      FROM postgame_fastlane p
      LEFT JOIN postgame_public_ai a ON a.event_id=p.event_id
      LEFT JOIN postgame_match_context c ON c.event_id=p.event_id
      WHERE p.league='bra.1' AND p.public_status NOT IN ('resolved','not_applicable','eligibility_pending') ORDER BY p.final_at ASC LIMIT 20`).all(),
    postgamePublicCostSummary(env,now),
    cloudflareBillingSummary(env,now,billing),
    opsIntelligenceStatus(env)
  ]);
  // Observabilidade factual: identificamos partidas pendentes e falhas por provedor.
  // Erros de leitura aqui não podem derrubar o relatório das 08h.
  const failureCutoff=iso(now-24*3600_000);
  const [highlightRowsRaw,providerErrorsRaw,providerUnrecoveredRaw]=await Promise.all([
    env.DB.prepare(`SELECT event_id,league,home,away,final_at,highlight_status,highlight_attempts,highlight_last_at,highlight_next_at,highlight_last_error
      FROM postgame_fastlane WHERE league='bra.1' AND highlight_status NOT IN ('resolved','not_applicable','eligibility_pending') ORDER BY final_at ASC LIMIT 12`).all().catch(()=>({results:[]})),
    env.DB.prepare(`SELECT f.provider,f.purpose,f.event_id,f.phase,f.http_status,f.detail,f.created_at,
      EXISTS(SELECT 1 FROM ai_provider_ledger s WHERE s.id>f.id AND s.ok=1 AND s.purpose=f.purpose
        AND ((f.event_id<>'' AND s.event_id=f.event_id) OR (f.event_id='' AND s.event_id='' AND s.provider=f.provider))
      ) recovered
      FROM ai_provider_ledger f WHERE f.ok=0 AND datetime(f.created_at)>=datetime(?) ORDER BY f.id DESC LIMIT 12`).bind(failureCutoff).all().catch(()=>({results:[]})),
    env.DB.prepare(`WITH failures AS (
         SELECT f.event_id,
           NOT EXISTS(SELECT 1 FROM ai_provider_ledger s WHERE s.id>f.id AND s.ok=1 AND s.purpose=f.purpose
             AND ((f.event_id<>'' AND s.event_id=f.event_id) OR (f.event_id='' AND s.event_id='' AND s.provider=f.provider))) unresolved
         FROM ai_provider_ledger f WHERE f.ok=0 AND datetime(f.created_at)>=datetime(?)
       )
       SELECT COUNT(*) total,
         COALESCE(SUM(CASE WHEN unresolved THEN 1 ELSE 0 END),0) unresolved,
         COALESCE(SUM(CASE WHEN unresolved AND EXISTS(
           SELECT 1 FROM postgame_fastlane p WHERE p.event_id=failures.event_id
           AND p.public_status NOT IN ('resolved','not_applicable','eligibility_pending')
         ) THEN 1 ELSE 0 END),0) active_unresolved
       FROM failures`).bind(failureCutoff).first().catch(()=>null),
  ]);
  const cfg=mailConfig(env);
  let probe=null;
  if(cfg.transport==='cloudflare-email') {
    probe={ok:true,status:'binding_ready',transport:'cloudflare-email'};
  } else if(cfg.transport==='smtp') {
    try { const row=await env.DB.prepare("SELECT value FROM postgame_meta WHERE key='mailer_probe'").first(); probe=safeJson(row?.value,null); } catch(_) {}
  }
  const m=monitor||{};
  const os=orchStatus?.body||{};
  const dispatches=n(os.githubDispatchesLast24h);
  const dormant=text(os.workloadMode)==='dormant';
  const pendingOrchestrator=n(os.pendingPostgameTasks);
  const previousDispatches=n(previous?.orchestrator?.githubDispatchesLast24h);
  const nextRelevantMs=Date.parse(text(os.nextRelevantMatchAt));
  const hoursToNext=Number.isFinite(nextRelevantMs)?(nextRelevantMs-now)/3_600_000:Infinity;
  const githubSeverity=githubActionsSeverity({ dormant, dispatches, previousDispatches, pendingPostgameTasks:pendingOrchestrator, hoursToNext, hasPrevious:Boolean(previous) });
  const active=n(m.activeGames);
  const lastPoll=n(m.lastPollAt);
  const staleLive=active>0 && (!lastPoll || now-lastPoll>3*60_000);
  const postPending=n(post?.public_pending);
  const postSearching=n(post?.public_searching);
  const postOverdue=n(post?.public_overdue);
  const postBudget=n(post?.public_budget_guard);
  const postResolved=n(post?.public_resolved);
  const postExempt=n(post?.public_not_applicable);
  const postUnclassified=n(post?.public_eligibility_pending);
  const highlight=n(post?.highlight_pending);
  const highlightOverdue=n(post?.highlight_overdue);
  const highlightPendingRows=(highlightRowsRaw?.results||[]).map(r=>({
    eventId:text(r.event_id),league:text(r.league),home:text(r.home),away:text(r.away),finalAt:text(r.final_at),
    status:text(r.highlight_status),attempts:n(r.highlight_attempts),lastAt:text(r.highlight_last_at),nextAt:text(r.highlight_next_at),
    lastError:text(r.highlight_last_error).slice(0,220)
  }));
  const providerFailureRows=(providerErrorsRaw?.results||[]).map(r=>({
    provider:text(r.provider),purpose:text(r.purpose),eventId:text(r.event_id),phase:text(r.phase),
    httpStatus:r.http_status==null?null:Number(r.http_status),detail:text(r.detail).slice(0,240),
    at:text(r.created_at),recovered:Boolean(r.recovered)
  }));
  // Se a consulta do ledger falhar, manter a classificação conservadora, nunca mascarar falhas.
  const providerUnrecoveredFailures=providerUnrecoveredRaw==null?null:n(providerUnrecoveredRaw.unresolved);
  // Erros na janela de 24h não são automaticamente incidentes ativos.
  const providerFailureSummary=providerUnrecoveredRaw==null?null:{
    total:n(providerUnrecoveredRaw.total),
    recovered:Math.max(0,n(providerUnrecoveredRaw.total)-n(providerUnrecoveredRaw.unresolved)),
    unresolved:n(providerUnrecoveredRaw.unresolved),
    activeUnresolved:n(providerUnrecoveredRaw.active_unresolved)
  };
  const perEventAnomaly=(providers.byEvent||[]).find(r=>n(r.searches)>8);
  const providerFailures=n(providers.failures);
  const geminiReady=Boolean(text(env.GEMINI_API_KEY));
  const gatewayAuthReady=Boolean(text(env.AI_GATEWAY_TOKEN));
  const workersAiReady=Boolean(env.AI);
  const monthlyBudgetUsd=Number(env.POSTGAME_PUBLIC_MONTHLY_BUDGET_USD||50)||50;
  const eventBudgetUsd=Number(env.POSTGAME_PUBLIC_EVENT_BUDGET_USD||1)||1;
  const warningPct=Number(env.POSTGAME_PUBLIC_MONTHLY_WARNING_PCT||100)||100;
  const hunterMonthUsd=n(postCost?.month?.estimatedUsd);
  const hunterDayUsd=n(postCost?.last24h?.estimatedUsd);
  const hunterBudgetPct=monthlyBudgetUsd>0?hunterMonthUsd/monthlyBudgetUsd*100:0;
  const eventCosts=new Map((postCost?.events||[]).map((r)=>[text(r.eventId),r]));
  const auditBody=publicAudit?.ok&&publicAudit?.body&&typeof publicAudit.body==='object'?publicAudit.body:{};
  const factualAudit=factualAuditResponse?.ok&&factualAuditResponse?.body&&typeof factualAuditResponse.body==='object'?factualAuditResponse.body:{};
  const ragManifest=ragManifestResponse?.ok&&ragManifestResponse?.body&&typeof ragManifestResponse.body==='object'?ragManifestResponse.body:{};
  const reliabilitySnapshot=reliabilitySnapshotResponse?.ok&&reliabilitySnapshotResponse?.body&&typeof reliabilitySnapshotResponse.body==='object'?reliabilitySnapshotResponse.body:{};
  const continentalAgenda=continentalAgendaResponse?.ok&&continentalAgendaResponse?.body&&typeof continentalAgendaResponse.body==='object'?continentalAgendaResponse.body:{};
  const continentalAgendaIndicator=continentalAgendaHealth(continentalAgenda,now);
  const reliabilityIndicators=reliabilityIntelligenceIndicators({orchestratorHealth:orchHealth?.body||{},orchestratorStatus:os,reliabilitySnapshot,factualAudit,ragManifest,opsIntelligence});
  const seasonCoverage={
    finalizados:n(auditBody.total_jogos_finalizados),
    comPublico:n(auditBody.total_com_publico_ou_complemento),
    semPublico:n(auditBody.total_sem_publico),
    comRenda:n(auditBody.total_com_renda),
    semRenda:n(auditBody.total_sem_renda),
    atualizadoEm:text(auditBody.gerado_em)
  };
  const pendingRows=(postRowsRaw?.results||[]).map((r)=>({
    eventId:text(r.event_id),home:text(r.home),away:text(r.away),homeScore:r.home_score,awayScore:r.away_score,
    kickoff:text(r.kickoff),finalAt:text(r.final_at),round:r.round==null?null:Number(r.round),stadium:text(r.stadium),
    publico:r.publico==null?null:Number(r.publico),renda:r.renda==null?null:Number(r.renda),status:text(r.public_status)||'pending',
    attempts:Number(r.public_attempts||0),lastAt:text(r.public_last_at),nextAt:text(r.public_next_at),lastError:text(r.public_last_error),
    espnChecks:Number(r.deterministic_checks||0),geminiAttempts:Number(r.mini_attempts||0),openaiAttempts:Number(r.sol_attempts||0),
    lastModel:text(r.last_model),lastPhase:text(r.last_phase),sourcesFound:Number(r.source_count||0),
    estimatedUsd:n(eventCosts.get(text(r.event_id))?.estimatedUsd)
  }));
  const activePublicIds=new Set(pendingRows.map(r=>r.eventId));
  const activeProviderFailure=Boolean(providerFailureSummary?.activeUnresolved) || providerFailureRows.some(r=>!r.recovered &&
    ((r.eventId && activePublicIds.has(r.eventId)) || (!r.eventId && /auth|unauthoriz|invalid.key|forbidden|quota/i.test(r.detail))));
  for (const row of providerFailureRows) {
    row.impact=row.recovered?'recovered_later'
      : row.eventId && activePublicIds.has(row.eventId)?'active_pending'
      :'historical_without_later_success';
  }
  const activeSearchAnomaly=(providers.byEvent||[]).some(r=>activePublicIds.has(text(r.eventId||r.event_id)) && n(r.searches)>8);
  const pagesAvailability=classifyPagesAvailability(site,previous,now);
  // Query only the indexed health-key range; never call sports providers here.
  const statEvidence=await Promise.resolve().then(()=>env.DB.prepare(
    "SELECT payload_json FROM live_stats_cache WHERE cache_key>=? AND cache_key<? AND updated_at>=? ORDER BY updated_at DESC LIMIT 20"
  ).bind('health:bra.1:','health:bra.1;',now-24*3600_000).all()).catch(()=>null);
  const observedStats=(statEvidence?.results||[]).map(row=>safeJson(row.payload_json,null)).filter(Boolean);
  const redStats=observedStats.filter(row=>row.health==='RED');
  const yellowStats=observedStats.filter(row=>row.health==='YELLOW');
  const statsSeverity=redStats.length?'red':(!statEvidence||yellowStats.length||(!observedStats.length&&active>0))?'yellow':'green';
  const statsDetail=!statEvidence?'telemetria indisponível':!observedStats.length?'nenhuma partida observada pelo gateway nas últimas 24h':
    `${observedStats.length} partida(s) observada(s) · ${redStats.length} crítica(s) · ${yellowStats.length} parcial(is)`;
  const indicators=[
    indicator('site','Site / Pages',pagesAvailability.severity,pagesAvailability.detail),
    indicator('orchestrator','Orchestrator',orchHealth.ok&&orchStatus.ok?'green':'red',orchHealth.ok?`${text(os.workloadMode)||'modo desconhecido'} · próximo: ${fmtDate(os.nextRelevantMatchAt)}`:'health/status indisponível'),
    indicator('github','GitHub Actions',githubSeverity.severity,githubSeverity.detail),
    indicator('brasileirao','Brasileirão / ESPN',m.ok===false?'red':'green',m.ok===false?'Sports Monitor reportou falha':'monitor esportivo operacional'),
    indicator('continentais','Agenda continental',continentalAgendaIndicator.severity,continentalAgendaIndicator.detail),
    indicator('live-statistics','Estatísticas ao vivo',statsSeverity,statsDetail),
    // R10.1: readiness possui alerta dedicado por partida. O Health Monitor não
    // abre um segundo incidente CRÍTICO para a mesma causa. Só monitor ao vivo
    // realmente stale continua vermelho; readiness pendente aparece amarelo.
    indicator(
      'live','Ao Vivo',
      staleLive?'red':n(m.readinessRed)>0?'yellow':'green',
      staleLive
        ? `${active} jogo(s) ativo(s) · poll ao vivo stale`
        : n(m.readinessRed)>0
          ? `${active} jogo(s) ativo(s) · ${n(m.readinessRed)} partida(s) com readiness pendente · alerta dedicado ativo`
          : active?`${active} jogo(s) ativo(s) · readiness OK`:'nenhum jogo ativo'
    ),
    // OVERDUE é amarelo a partir de T+60min; busca continua sem e-mail redundante.
    // Vermelho fica reservado ao budget guard.
    indicator('postgame','Pós-jogo',postBudget>0&&postOverdue>0?'red':postBudget>0||postOverdue>0||postUnclassified>0?'yellow':'green',`${postPending} pendência(s) Brasileirão · ${postOverdue} ≥60 min · ${postBudget} budget guard · ${postExempt} dispensada(s) · ${postUnclassified} sem competição identificada`),
    ...reliabilityIndicators,
    indicator('highlights','Melhores Momentos',highlightOverdue>0?'yellow':'green',`${highlight} pendência(s) no total · ${highlightOverdue} com mais de 2h${highlightPendingRows[0]?` · mais antiga: ${highlightPendingRows[0].home} x ${highlightPendingRows[0].away}`:''}`),
    indicator('editorial','Editorial / Transmissões',Array.isArray(os.errors)&&os.errors.length?'yellow':'green',Array.isArray(os.errors)&&os.errors.length?`${os.errors.length} erro(s) no último ciclo`:'sem erro reportado pelo Orchestrator'),
    indicator('infra','Infraestrutura / E-mail',!cfg.configured||probe?.ok===false?'red':'green',`${cfg.transport} · ${maskAddress(cfg.to)}${probe?` · ${probe.status||`probe ${probe.ok?'OK':'FALHOU'}`}`:''}${cfg.fallbacks?.length?` · fallback ${cfg.fallbacks.join(' + ')}`:''}`),
    indicator('openai','IA / Custos',aiCostHealthSeverity({dayUsd:hunterDayUsd,activePending:postPending,providerFailures,unrecovered:activeProviderFailure?1:0,providersReady:geminiReady&&workersAiReady&&gatewayAuthReady,perEventAnomaly:activeSearchAnomaly}),`${providers.calls} chamada(s) multi-provider · ${providers.searches} busca(s) web · Hunter 24h ${fmtUsd(hunterDayUsd)} (alerta ${fmtUsd(HUNTER_DAILY_WARNING_USD)}) · mês ${fmtUsd(hunterMonthUsd)}/${fmtUsd(monthlyBudgetUsd)} · ${providerFailures} falha(s) históricas/24h${providerFailureSummary?` (${providerFailureSummary.recovered} recuperada(s), ${providerFailureSummary.unresolved} sem sucesso posterior, ${providerFailureSummary.activeUnresolved} em partidas pendentes)`:``}`),
    indicator('cloudflare','Cloudflare / CPU & Requests',cloudflareSeverity(cfBilling),cloudflareDetail(cfBilling)),
  ];
  const snapshot={billingTransitionVersion:BILLING_TRANSITION_VERSION,policyVersion:HEALTH_POLICY_VERSION,at:iso(now),state:worst(indicators),indicators,pagesAvailability,ai,providers,aiStack:{gateway:text(env.AI_GATEWAY_ID)||'default',gatewayAuthConfigured:gatewayAuthReady,geminiConfigured:geminiReady,workersAiConfigured:workersAiReady,openaiConfigured:Boolean(text(env.OPENAI_API_KEY)),fineTuning:'not_used_by_design'},orchestrator:{workloadMode:text(os.workloadMode),nextRelevantMatchAt:text(os.nextRelevantMatchAt),pendingPostgameTasks:pendingOrchestrator,githubDispatchesLast24h:dispatches,errors:Array.isArray(os.errors)?os.errors.slice(0,6).map(x=>text(x).slice(0,300)):[]},reliabilityIntelligence:{sportingState:text(os.reliabilityState)||text(reliabilitySnapshot.state),factualAuditSchema:n(factualAudit.schema_version),factualCritical:n(factualAudit.total_criticos),factualWarnings:n(factualAudit.total_avisos),ragKnowledgeBaseReady:Number(ragManifest.schema_version||0)>=2&&Array.isArray(ragManifest.collections)&&ragManifest.collections.length>0,ragRuntimeEnabled:opsIntelligence?.rag?.ready===true,ragRuntimeVersion:n(opsIntelligence?.rag?.version),ragSourceCount:n(opsIntelligence?.rag?.sourceCount),ragChunkCount:n(opsIntelligence?.rag?.chunkCount),ragSourceSha256:text(opsIntelligence?.rag?.sourceSha256),mcpOpsEnabled:opsIntelligence?.mcp?.enabled===true,mcpOpsReadOnly:opsIntelligence?.mcp?.readOnly===true,mcpProtocolVersion:text(opsIntelligence?.mcp?.protocolVersion),mcpTools:n(opsIntelligence?.mcp?.tools),mcpResources:n(opsIntelligence?.mcp?.resources),fineTuning:'not_used_by_design'},postgame:{pending:postPending,searching:postSearching,overdue:postOverdue,budgetGuard:postBudget,resolved:postResolved,notApplicable:postExempt,eligibilityPending:postUnclassified,requiredLeague:'bra.1',seasonCoverage,highlightPending:highlight,persistentUntilResolved:true,pendingRows,cost:{...postCost,budget:{monthlyBudgetUsd,eventBudgetUsd,warningPct,monthPct:hunterBudgetPct}}},mail:{transport:cfg.transport,configured:cfg.configured,destino:maskAddress(cfg.to),remetente:cfg.from,fallbacks:cfg.fallbacks||[]},cloudflareBilling:cfBilling};
  snapshot.lastLivePollAt=lastPoll>0 && lastPoll<=now ? iso(lastPoll) : null;
  snapshot.continentalAgenda={integrityOk:text(continentalAgenda?.integridade_continental?.status)==='ok' && !(continentalAgenda?.integridade_continental?.faltantes||[]).length,
    fallbacks:n(continentalAgenda?.integridade_continental?.fallbacks_documentais_ativos)};
  snapshot.liveStatistics={observations:observedStats,red:redStats.length,yellow:yellowStats.length,coverage:'gateway observations only'};
  // Reuse pending rows already read for the daily digest, without extra provider calls.
  snapshot.postgame.attendanceTargetMinutes=10;
  snapshot.postgame.attendanceOperationalSlaMinutes=60;
  snapshot.postgame.pendingBeyondTargetSample=pendingRows.filter(r=>Number.isFinite(Date.parse(r.finalAt))&&now-Date.parse(r.finalAt)>=10*60_000).length;
  snapshot.postgame.highlightOverdue=highlightOverdue;
  snapshot.postgame.highlightPendingRows=highlightPendingRows;
  snapshot.providerFailureRows=providerFailureRows;
  snapshot.providerUnrecoveredFailures=providerUnrecoveredFailures;
  snapshot.providerFailureSummary=providerFailureSummary;
  snapshot.actionCenter=buildActionCenter(snapshot,now);
  snapshot.dailyDigestVersion=DAILY_DIGEST_VERSION;
  snapshot.healthActionCenterVersion=HEALTH_ACTION_CENTER_VERSION;
  await metaPut(env,'snapshot',JSON.stringify(snapshot));
  return snapshot;
}

export function cloudflareDigestLines(cf){
  if(!cf?.configured) return ['CLOUDFLARE — AUDITORIA DE FATURAMENTO','Billing Read não configurado.'];
  if(cf.transition){
    const h=cf.transition.history;
    return ['CLOUDFLARE — TRANSIÇÃO MENSAL',cloudflareDetail(cf),
      'Histórico de '+fmtDateOnly(h.periodStart)+' a '+fmtDateOnly(h.periodEnd)+' (fim exclusivo, UTC)',
      'Última medição histórica em '+fmtDate(h.dataAsOf)+' BRT · CPU '+fmtNum(h.cpuMs)+' ms · '+fmtNum(h.requests)+' requisições.',
      'Nova consulta em 15 minutos. Os valores históricos não entram no ciclo atual.'];
  }
  if(!cf?.ok) return [
    'CLOUDFLARE — AUDITORIA DE FATURAMENTO',
    `Sem dado mensal verificável: ${text(cf?.reason)||'API indisponível'}.`,
    'Nenhum valor zero é presumido quando faltam dados da API.'
  ];
  const w=cf.workers||{},valid=w.status==='verified';
  const period=w.periodStart&&w.periodEnd?`${fmtDateOnly(w.periodStart)} → ${fmtDateOnly(w.periodEnd)} (fim exclusivo)`:'ciclo indisponível';
  const cpu=w.cpuMs==null?'indisponível':`${fmtNum(w.cpuMs)} / ${fmtNum(w.cpuIncludedMs)} ms · ${fmtPct(w.cpuUsedPct)}`;
  const req=w.requests==null?'indisponível':`${fmtNum(w.requests)} / ${fmtNum(w.requestsIncluded)} · ${fmtPct(w.requestUsedPct)}`;
  const todayCpu=w.todayCpuMs==null?'sem medição publicada para hoje':`${fmtNum(w.todayCpuMs)} ms`;
  const todayReq=w.todayRequests==null?'sem medição publicada para hoje':fmtNum(w.todayRequests);
  const enoughHistory=valid && Math.min(Date.parse(w.latestCpuAt),Date.parse(w.latestRequestsAt))-Date.parse(w.periodStart)>=3*86400000;
  const projectedCpu=enoughHistory&&w.projectedCpuMs!=null?`${fmtNum(w.projectedCpuMs)} ms (${fmtPct(w.projectedCpuPct)})`:'não estimável com segurança';
  const projectedReq=enoughHistory&&w.projectedRequests!=null?`${fmtNum(w.projectedRequests)} (${fmtPct(w.projectedRequestPct)})`:'não estimável com segurança';
  const money=(v)=>v==null?'não disponível':`${cf.currency||'moeda indefinida'} ${Number(v).toFixed(2)}`;
  const products=(cf.products||[]).map(p=>`- ${p.name}: ${money(p.costUsd)} (${p.rows} registro(s))`);
  const excluded=cf.excluded||{};
  const diagnostics=cf.metricDiagnostics||{};
  const diagnosticLines=diagnostics.schemaVersion===1?[
    `Diagnóstico Workers V1: ${diagnostics.candidateRows||0} registro(s) candidatos · CPU reconhecidos ${diagnostics.recognizedCpuRows||0} · requests reconhecidos ${diagnostics.recognizedRequestRows||0} · não reconhecidos ${diagnostics.unrecognizedRows||0}`,
    ...((diagnostics.inferredUnitRows||0)>0?[`- Recuperação V1: ${diagnostics.inferredUnitRows} unidade(s) derivada(s) de rótulos comerciais explícitos e PricingUnit=Count; sem presumir outras unidades`]:[]),
    ...Object.entries(diagnostics.reasons||{}).map(([reason,count])=>`- Motivo ${reason}: ${count} registro(s)`),
    ...((w.status!=='verified')?(diagnostics.examples||[]).slice(0,3).map((d,i)=>
      `- Exemplo ${i+1} (${d.reason}): família=${d.serviceFamily||'—'}; serviço=${d.serviceName||'—'}; métrica=${d.metricName||d.metricId||d.chargeDescription||'—'}; unidade=${d.consumedUnit||'—'}; pricing=${d.pricingUnit||'—'}`):[])
  ]:[];
  return [
    'CLOUDFLARE — AUDITORIA DE FATURAMENTO',
    `Qualidade da medição: ${String(w.status||'unavailable').toUpperCase()} · versão de auditoria ${cf.auditVersion}`,
    `Ciclo faturável: ${period}${w.periodEndEstimated?' · fim inferido pelo aniversário mensal':''}`,
    `CPU Workers Standard: ${cpu}`,
    `Requisições Workers Standard: ${req}`,
    `Últimos dados CPU: ${w.latestCpuAt?fmtDate(w.latestCpuAt):'—'} · requisições: ${w.latestRequestsAt?fmtDate(w.latestRequestsAt):'—'}`,
    `Hoje (API de faturamento): CPU ${todayCpu} · requests ${todayReq}`,
    !enoughHistory?'Projeção indisponível até três dias de medições confirmadas.':`Projeção linear até o fechamento: CPU ${projectedCpu} · requests ${projectedReq}`,
    `Excedente Workers estimado agora: ${w.currentOverageUsd==null?'indisponível':fmtUsd(w.currentOverageUsd)} · ao fechamento: ${!enoughHistory||w.projectedOverageUsd==null?'indisponível':fmtUsd(w.projectedOverageUsd)}`,
    `Custos variáveis registrados de toda a conta: ${money(cf.billedCost)} (NÃO é só CPU nem assinatura mensal)`,
    `Custo variável da família Workers: ${money(cf.workersBilledCost)}`,
    'Composição por família de produto:',
    ...(products.length?products:['- Nenhum produto validado no ciclo.']),
    `Registros: ${cf.inCycleRows||0} no ciclo · ${excluded.otherCycle||0} de outros ciclos ignorados · ${excluded.missingCycle||0} sem ciclo · ${excluded.invalidQuantity||0} com unidade inválida · ${excluded.missingCost||0} sem custo · ${excluded.missingCurrency||0} sem moeda · ${excluded.duplicateRows||0} duplicados`,
    ...diagnosticLines,
    ...((cf.reconciliationVersion===2)?[
      'WORKERS ANALYTICS GRAPHQL — RECONCILIAÇÃO OPERACIONAL',
      `Estado: ${cf.analytics?.status||'unavailable'} · origem: workersInvocationsAdaptive · ${cf.analytics?.reason||'sem detalhe'}`,
      ...(cf.analytics?.status==='estimated'?[
        `Janela observada até: ${fmtDate(cf.analytics.observedThrough)} · ${cf.analytics.windows||0} consulta(s) · ${cf.analytics.rows||0} linha(s)`,
        `CPU operacional estimada: ${fmtNum(cf.analytics.cpuMs)} ms · requisições operacionais estimadas: ${fmtNum(cf.analytics.requests)}`,
        `Workers distintos: ${cf.analytics.scriptCount||0} · divergência CPU: ${cf.reconciliation?.cpuDifferencePct==null?'não comparável':fmtPct(cf.reconciliation.cpuDifferencePct)} · requisições: ${cf.reconciliation?.requestDifferencePct==null?'não comparável':fmtPct(cf.reconciliation.requestDifferencePct)}`,
        ...((cf.analytics.scripts||[]).slice(0,5).map(x=>`- ${x.name}: CPU estimada ${fmtNum(x.cpuMs)} ms · ${fmtNum(x.requests)} requests`))
      ]:[]),
      'GraphQL: valores operacionais amostrados, NÃO substituem CPU/requisições faturáveis da Billing API.'
    ]:[]),
    'CPU por Worker individual: indisponível nesta API (requer Workers Analytics Read).',
    'A API publica custos com atraso. Ausência de registro de hoje não significa consumo zero.',
  ];
}

export function postgameDigestLines(postgame={}, now=Date.now()) {
  const pending=n(postgame.pending), searching=n(postgame.searching), overdue=n(postgame.overdue), guard=n(postgame.budgetGuard), resolved=n(postgame.resolved), exempt=n(postgame.notApplicable), unclassified=n(postgame.eligibilityPending);
  const cost=postgame.cost||{}; const budget=cost.budget||{}; const monthUsd=n(cost?.month?.estimatedUsd); const dayUsd=n(cost?.last24h?.estimatedUsd); const monthlyBudget=n(budget.monthlyBudgetUsd); const monthPct=monthlyBudget>0?monthUsd/monthlyBudget*100:0;
  const rows=Array.isArray(postgame.pendingRows)?postgame.pendingRows:[];
  const cov=postgame.seasonCoverage||{};
  const coverageLine=n(cov.finalizados)>0 && cov.comPublico!=null && cov.comRenda!=null?`Cobertura do Brasileirão: público ${n(cov.comPublico)}/${n(cov.finalizados)} · renda ${n(cov.comRenda)}/${n(cov.finalizados)}`:'Cobertura do Brasileirão: indisponível';
  const lines=[
    'PÓS-JOGO — PÚBLICO & RENDA',
    coverageLine,
    `✅ Resolvidos no Brasileirão: ${resolved}`,
    `ℹ️ Dispensados (Copa do Brasil/internacionais): ${exempt} · sem competição identificada: ${unclassified}`,
    `${searching?"🔵 ":""}Em busca (antes do SLA de 60 min): ${searching}`,
    `${overdue?"🟡 ":""}Atrasados (SLA de 60 min): ${overdue}`,
    `${guard?"🛑 ":""}Budget guard: ${guard}`,
    `Persistência: ${postgame.persistentUntilResolved?'ATIVA — não existe GAVE_UP':'—'}`,
  ];
  if(rows.length){
    lines.push('', 'PENDÊNCIAS ANALÍTICAS');
    for(const r of rows){
      const score=(r.homeScore!=null&&r.awayScore!=null)?`${r.homeScore} x ${r.awayScore}`:'x';
      lines.push(
        `${r.status==='budget_guard'?'🛑':r.status==='overdue'?'🔴':'🟡'} ${r.home} ${score} ${r.away}${r.round?` · R${r.round}`:''} · ${fmtDateOnly(r.finalAt||r.kickoff)}`,
        `   Faltando: ${missingPublicLabel(r)} · em busca há ${ageLabel(r.finalAt||r.kickoff,now)}`,
        `   ESPN/cache ${n(r.espnChecks)} · Gemini ${n(r.geminiAttempts)} · OpenAI ${n(r.openaiAttempts)} · fontes ${n(r.sourcesFound)}`,
        `   Custo estimado da partida no mês: ${fmtUsd4(r.estimatedUsd)} · última ${fmtDate(r.lastAt)} · próxima ${fmtDate(r.nextAt)}`
      );
    }
  }
  lines.push('', 'CUSTO ESTIMADO — ATTENDANCE/REVENUE HUNTER',
    `Últimas 24h: ${cost.last24h?.estimatedUsd==null?'—':fmtUsd4(dayUsd)} · mês: ${cost.month?.estimatedUsd==null?'—':fmtUsd4(monthUsd)}`+
      (monthlyBudget>0 && cost.month?.estimatedUsd!=null ? ` / ${fmtUsd(monthlyBudget)} (${fmtPct(monthPct)})` : ''),
    ...((cost?.month?.byProvider||[]).map((r)=>`- ${r.provider}${r.model?`/${r.model}`:''}: ${n(r.calls)} chamada(s), ${n(r.searches)} busca(s), ${r.estimatedUsd==null?'USD no billing Cloudflare':fmtUsd4(r.estimatedUsd)}`)),
    'Estimativa conservadora: não desconta franquia gratuita do Google Search; Workers AI é acompanhado pelo billing Cloudflare.'
  );
  return lines;
}

export function aiCostHealthSeverity({dayUsd=0,activePending=0,providerFailures=0,unrecovered=0,providersReady=true,perEventAnomaly=false}={}) {
  if (n(dayUsd)>=HUNTER_DAILY_CRITICAL_USD) return 'red';
  if (n(dayUsd)>=HUNTER_DAILY_WARNING_USD) return 'yellow';
  // Erros antigos não são falha operacional se os dados já foram entregues.
  if (n(activePending)>0 && !providersReady) return 'yellow';
  if (n(activePending)>0 && n(providerFailures)>3 && (unrecovered==null || n(unrecovered)>0)) return 'yellow';
  if (n(activePending)>0 && perEventAnomaly) return 'yellow';
  return 'green';
}

// FDG-HEALTH-R1. Delivery and incident confirmation remain independent.
export const DAILY_DIGEST_VERSION = 3;
const DAILY_RECORD_KEY = 'health_report_previous_v3';
function dailyView(snapshot,now){
  const plan=snapshot.actionCenter || buildActionCenter(snapshot,now);
  const alerts=(plan.requiresAttention||[]).filter(a=>a.severity==='yellow'||a.severity==='red')
    .sort((a,b)=>Number(b.severity==='red')-Number(a.severity==='red'));
  const cf=snapshot.cloudflareBilling;
  const showUsage=cf?.ok===true && cf.workers?.status==='verified' && !cf.transition;
  return {alerts,showUsage,plan};
}

export function digestMessage(snapshot, now=Date.now(), previous=null) {
  const {alerts,plan}=dailyView(snapshot,now);
  const date=brParts(now).date;
  return renderReport(snapshot,{
    date,dateLabel:fmtDateOnly(date),alerts,previous,formatDate:fmtDate,
    actions:healthActionDigestLines({actionCenter:{...plan,requiresAttention:alerts}}),
    postgame:snapshot.postgame ? postgameDigestLines(snapshot.postgame,now) : [],
    billing:cloudflareDigestLines(snapshot.cloudflareBilling)
  });
}

function incidentMessage(indicator,snapshot,recovered=false){
  return {
    subject: recovered?`[FDG][RECUPERADO] ✅ ${indicator.label}`:`[FDG][CRÍTICO] 🔴 ${indicator.label}`,
    body:[recovered?'Incidente normalizado.':'Problema confirmado pelo Health Monitor.', '', `Indicador: ${indicator.label}`, `Detalhe: ${indicator.detail}`, `Detectado/validado: ${fmtDate(snapshot.at)}`, '', `Estado geral: ${snapshot.state.toUpperCase()}`, `IA 24h: ${snapshot.providers?.calls||0} chamadas / ${snapshot.providers?.searches||0} buscas web`, '', recovered?'Nenhuma intervenção adicional é necessária se o estado permanecer verde.':'O Health Monitor não usa OpenAI para diagnosticar este alerta.'].join('\n')
  };
}

export function overallRecoveryDecision(previousSnapshot, currentSnapshot, { dailySentThisRun = false, pending = false } = {}) {
  if (dailySentThisRun) return false;
  if (currentSnapshot?.indicators?.some(i=>i.severity==='info')) return false;
  if (text(currentSnapshot?.state) !== 'green') return false;
  if (pending) return true;
  const previousState = text(previousSnapshot?.state);
  // Oscilação YELLOW é informada no digest; não gera recuperação geral extra.
  return previousState === 'red';
}

function overallRecoveryMessage(snapshot, now = Date.now()) {
  const total = Array.isArray(snapshot?.indicators) ? snapshot.indicators.length : 0;
  const green = Array.isArray(snapshot?.indicators) ? snapshot.indicators.filter((x) => x?.severity === 'green').length : 0;
  const lines = [
    'FÓRMULA DO GOL — RECUPERAÇÃO CONFIRMADA',
    `${fmtDate(now)} · Health Monitor`,
    '',
    `ESTADO GERAL: 🟢 GREEN — ${green}/${total} verdes`,
    '',
    ...(snapshot?.indicators || []).map((x) => `🟢 ${x.label}: ${x.detail}`),
    '',
    'A inconsistência anterior foi normalizada.',
    'Este aviso de recuperação não altera o ciclo do relatório diário.',
    'Próximo relatório diário: 08:00 BRT.'
  ];
  return {
    subject: '[Fórmula do GOL] ✅ RECUPERADO — tudo verde novamente',
    body: lines.join('\n')
  };
}

export async function syncOverallRecovery(env, previousSnapshot, snapshot, { dailySentThisRun = false, coveredByActionRecovery = false, now = Date.now() } = {}) {
  const pendingRaw = await metaGet(env, 'overall_recovery_pending');
  const pending = safeJson(pendingRaw, null);
  // Recuperação geral nunca antecipa as recuperações específicas ainda em confirmação.
  const unstable=await env.DB.prepare("SELECT incident_key FROM health_incidents WHERE status='recovering' LIMIT 1").first();
  if(unstable) return {sent:false,status:'awaiting_stable_recovery'};
  // Incidente específico já comunicou a recuperação; não enviar um segundo
  // aviso genérico no mesmo ciclo nem deixar o estado geral pendente para amanhã.
  if (coveredByActionRecovery && text(snapshot?.state) === 'green') {
    if (pendingRaw) await metaPut(env, 'overall_recovery_pending', '');
    return { sent:false, status:'covered_by_action_recovery' };
  }

  if (text(snapshot?.state) !== 'green') {
    if (pendingRaw) await metaPut(env, 'overall_recovery_pending', '');
    return { sent: false, status: 'not_green' };
  }

  if (!overallRecoveryDecision(previousSnapshot, snapshot, { dailySentThisRun, pending: Boolean(pending) })) {
    return { sent: false, status: dailySentThisRun ? 'covered_by_daily_digest' : 'no_transition' };
  }

  if (dailySentThisRun) {
    if (pendingRaw) await metaPut(env, 'overall_recovery_pending', '');
    return { sent: false, status: 'covered_by_daily_digest' };
  }

  const payload = pending || {
    detectedAt: iso(now),
    previousState: text(previousSnapshot?.state) || 'unknown',
    currentState: 'green'
  };
  if (!pendingRaw) await metaPut(env, 'overall_recovery_pending', JSON.stringify(payload));

  const status = await sendMail(env, overallRecoveryMessage(snapshot, now));
  await metaPut(env, 'last_overall_recovery_status', text(status));
  if (status === 'sent') {
    await Promise.all([
      metaPut(env, 'last_overall_recovery_at', iso(now)),
      metaPut(env, 'overall_recovery_pending', '')
    ]);
    return { sent: true, status: 'sent' };
  }
  return { sent: false, status: text(status) || 'failed' };
}

// FDG R35: recuperação somente após observações verdes consecutivas no cron.
// Reutiliza status/tempos existentes no D1; não exige migração nem novo serviço.
export const HEALTH_RECOVERY_STABLE_MS = 10 * 60_000;
export const HEALTH_RECOVERY_MAX_GAP_MS = 7 * 60_000;

function obsoleteBillingWarning(row,cf){
  if(row?.severity!=='yellow') return false;
  const since=cf?.transition?.since || cf?.workers?.periodStart || cf?.lastVerified?.periodEnd;
  const elapsed=Date.parse(row.opened_at)-Date.parse(since);
  const day=24*3_600_000;
  // Exact v2 label only. A different issue in the same window must survive.
  if(elapsed>=0 && elapsed<3*day && text(row.detail)==='CPU/requests sem confirmação · missing_workers_standard_metrics · conferir detalhamento')
    return Boolean(cf?.transition || cf?.workers?.status==='verified');
  if(elapsed>=0 && elapsed<day) return text(row.detail)==='faturamento sem validação (no_current_billing_cycle)';
  return elapsed>=day && elapsed<2*day &&
    text(row.detail)==='Sem medição há pelo menos 24h iniciado em '+fmtDate(since)+' BRT. Consumo atual ainda não verificado.';
}

// R10R17.6: amarelo confirmado após 15 minutos; vermelho imediato.
// Usa o D1 health_incidents já existente, sem migração, para deduplicar por indicador.
export async function syncIncidents(env,snapshot,now=Date.now(),{dailySentThisRun=false}={}){
  const activeActions=snapshot?.actionCenter?.requiresAttention||buildActionCenter(snapshot,now).requiresAttention;
  const active=new Set();
  // The absence of the first daily batch is not a recovery from a real incident.
  const waiting=snapshot.indicators?.some(i=>i.id==='cloudflare' && i.severity==='info');
  let recoveredSent=0;
  let alertsSent=0;
  let silentRecovery=0;
  for(const action of activeActions){
    // Hunter automático não deve gerar e-mail de ação humana apenas por atraso.
    // Falhas recuperadas de provedores permanecem no relatório diário, desde que
    // o consumo esteja abaixo do alerta e nenhuma pendência esteja afetada.
    const recoveredProvider = text(action.id)==='openai' &&
      snapshot?.providerFailureSummary != null &&
      Number(snapshot.providerFailureSummary.activeUnresolved||0)===0 &&
      Number(snapshot.postgame?.cost?.last24h?.estimatedUsd||0)<5;
    const nonActionablePostgame = text(action.id)==='postgame' && text(action.responsibility)==='AUTO';
    // IA amarela e de correção automática, abaixo do teto de US$ 5/24h,
    // fica no digest das 08h; não envia alerta/resolução a cada oscilação.
    const nonActionableAI = text(action.id)==='openai' && action.severity==='yellow' &&
      text(action.responsibility)==='AUTO' &&
      Number(snapshot.postgame?.cost?.last24h?.estimatedUsd||0)<5;
    const key=`health:${text(action.id)}`;
    if(nonActionablePostgame || nonActionableAI) {
      // Pendência controlada ainda está ATIVA: não declarar RECUPERADO.
      active.add(key);
      continue;
    }
    if(recoveredProvider)continue;
    active.add(key);
    let row=await env.DB.prepare('SELECT * FROM health_incidents WHERE incident_key=?').bind(key).first();
    // A genuine new yellow must not inherit "sent" from the old 24h warning.
    if(action.id==='cloudflare' && obsoleteBillingWarning(row,snapshot.cloudflareBilling)) row=null;
    if(row?.status==='recovering'){
      // Uma nova falha cancela a contagem verde sem recriar o incidente nem spam.
      await env.DB.prepare("UPDATE health_incidents SET status='open',resolved_at=NULL WHERE incident_key=?")
        .bind(key).run();
      row={...row,status:'open',resolved_at:null};
    }
    const detail=text(action.problem);
    if(action.severity==='yellow'){
      const decision=healthYellowDecision(row,now);
      if(decision==='observe'){
        const covered=dailySentThisRun;
        await env.DB.prepare(`INSERT INTO health_incidents(incident_key,indicator,severity,status,detail,opened_at,last_seen_at,resolved_at,first_email_at,recovery_email_at,email_status)
          VALUES (?,?,'yellow',?,?,?,?,NULL,?,NULL,?)
          ON CONFLICT(incident_key) DO UPDATE SET indicator=excluded.indicator,severity='yellow',status=excluded.status,detail=excluded.detail,
          opened_at=excluded.opened_at,last_seen_at=excluded.last_seen_at,resolved_at=NULL,first_email_at=excluded.first_email_at,
          recovery_email_at=NULL,email_status=excluded.email_status`)
          .bind(key,action.label,covered?'open':'observing',detail,iso(now),iso(now),covered?iso(now):null,covered?'covered_by_daily':'observing').run();
        continue;
      }
      if(decision==='wait'){
        await env.DB.prepare('UPDATE health_incidents SET detail=?,last_seen_at=? WHERE incident_key=?')
          .bind(detail,iso(now),key).run();
        continue;
      }
      // Uma falha crítica desagravada permanece registrada, mas passa a amarelo.
      const downgrade=row?.status==='open' && row?.severity==='red';
      const previousMail=text(row?.email_status);
      const retry=row?.status==='open' && row?.severity==='yellow' && !['sent','covered_by_daily'].includes(previousMail);
      const shouldSend=decision==='send'||downgrade||retry;
      let mailStatus=previousMail;
      if(shouldSend){
        mailStatus=dailySentThisRun?'covered_by_daily':await sendMail(env,healthActionMessage(action,snapshot,{now,downgraded:downgrade}));
        if(mailStatus==='sent') alertsSent += 1;
      }
      await env.DB.prepare(`UPDATE health_incidents SET indicator=?,severity='yellow',status='open',detail=?,last_seen_at=?,
        email_status=?,first_email_at=CASE WHEN ? IN ('sent','covered_by_daily') THEN COALESCE(first_email_at,?) ELSE first_email_at END WHERE incident_key=?`)
        .bind(action.label,detail,iso(now),mailStatus,mailStatus,iso(now),key).run();
      continue;
    }
    // RED: e-mail imediato; falha no transporte é reprocessada em novos ciclos.
    const previousMail=text(row?.email_status);
    const needSend=!row||row.status!=='open'||row.severity!=='red'||!['sent','covered_by_daily'].includes(previousMail);
    const mailStatus=needSend?await sendMail(env,healthActionMessage(action,snapshot,{now})):previousMail;
    if(needSend && mailStatus==='sent') alertsSent += 1;
    if(!row||row.status!=='open'||row.severity!=='red'){
      await env.DB.prepare(`INSERT INTO health_incidents(incident_key,indicator,severity,status,detail,opened_at,last_seen_at,resolved_at,first_email_at,recovery_email_at,email_status)
        VALUES (?,?,'red','open',?,?,?,NULL,?,NULL,?)
        ON CONFLICT(incident_key) DO UPDATE SET indicator=excluded.indicator,severity='red',status='open',detail=excluded.detail,
          opened_at=excluded.opened_at,last_seen_at=excluded.last_seen_at,resolved_at=NULL,first_email_at=excluded.first_email_at,
          recovery_email_at=NULL,email_status=excluded.email_status`)
        .bind(key,action.label,detail,iso(now),iso(now),mailStatus==='sent'?iso(now):null,text(mailStatus)).run();
    } else {
      await env.DB.prepare(`UPDATE health_incidents SET detail=?,last_seen_at=?,email_status=?,
        first_email_at=CASE WHEN ?='sent' THEN COALESCE(first_email_at,?) ELSE first_email_at END WHERE incident_key=?`)
        .bind(detail,iso(now),text(mailStatus),text(mailStatus),iso(now),key).run();
    }
  }
  const rows=await env.DB.prepare("SELECT * FROM health_incidents WHERE status IN ('open','observing','recovering')").all();
  for(const row of rows?.results||[]){
    if(active.has(text(row.incident_key))) continue;
    const id=text(row.incident_key).replace(/^health:/,'');
    if(id==='cloudflare'){
      const cf=snapshot.cloudflareBilling;
      if(obsoleteBillingWarning(row,cf) && (waiting || cf?.workers?.status==='verified')){
        await env.DB.prepare("UPDATE health_incidents SET status='resolved',resolved_at=?,email_status='resolved_silent' WHERE incident_key=? AND detail=? AND opened_at=?")
          .bind(iso(now),row.incident_key,row.detail,row.opened_at).run();
        silentRecovery++;
        continue;
      }
      if(waiting) continue;
    }
    // Não anunciar recuperação de pós-jogo se qualquer público/renda segue pendente,
    // mesmo quando a severidade baixou de RED para YELLOW/GREEN.
    if(id==='postgame' && Number(snapshot.postgame?.pending||0)>0) {
      if(row.status==='recovering') await env.DB.prepare(
        "UPDATE health_incidents SET status='open',resolved_at=NULL WHERE incident_key=?"
      ).bind(row.incident_key).run();
      continue;
    }
    const current=snapshot.indicators.find(x=>x.id===id)||{id,label:text(row.indicator),detail:'normalizado'};
    const hadAlert=['sent','covered_by_daily'].includes(text(row.email_status)) || text(row.email_status).startsWith('recovery_');
    if(!hadAlert||row.status==='observing'){
      silentRecovery += 1;
      await env.DB.prepare("UPDATE health_incidents SET status='resolved',resolved_at=?,email_status='resolved_silent' WHERE incident_key=?")
        .bind(iso(now),row.incident_key).run();
      continue;
    }
    // Registrar 1ª leitura saudável e exigir ao menos 3 ciclos consecutivos
    // (t0, t+5min, t+10min). Recomeçar se houver lacuna de polling.
    const started=Date.parse(text(row.resolved_at));
    const previousCheck=Date.parse(text(row.last_seen_at));
    const gap=now-previousCheck;
    if(row.status!=='recovering' || !Number.isFinite(started) ||
       !Number.isFinite(previousCheck) || gap<0 || gap>HEALTH_RECOVERY_MAX_GAP_MS){
      await env.DB.prepare(
        "UPDATE health_incidents SET status='recovering',resolved_at=?,last_seen_at=? WHERE incident_key=?"
      ).bind(iso(now),iso(now),row.incident_key).run();
      continue;
    }
    if(now-started<HEALTH_RECOVERY_STABLE_MS){
      await env.DB.prepare("UPDATE health_incidents SET last_seen_at=? WHERE incident_key=?")
        .bind(iso(now),row.incident_key).run();
      continue;
    }
    const action={id,label:text(current.label),severity:'green',problem:text(current.detail),impact:'Componente normalizado.',
      evidence:[],responsibility:'OBSERVE',recommendation:'Nenhuma ação adicional.',nextCheck:'No ciclo seguinte.',
      link:'https://push.formuladogol.com.br/v1/health-monitor/status'};
    // O relatório consolidado já comunica a recuperação: evitar segundo email no mesmo ciclo.
    if (dailySentThisRun) {
      await env.DB.prepare("UPDATE health_incidents SET status='resolved',resolved_at=?,email_status='recovered_covered_by_digest' WHERE incident_key=?")
        .bind(iso(now),row.incident_key).run();
      silentRecovery += 1;
      continue;
    }
    const status=await sendMail(env,healthActionMessage(action,snapshot,{recovered:true,now}));
    if(status==='sent'){
      recoveredSent += 1;
      await env.DB.prepare("UPDATE health_incidents SET status='resolved',resolved_at=?,recovery_email_at=?,email_status='recovered_sent' WHERE incident_key=?")
        .bind(iso(now),iso(now),row.incident_key).run();
    } else {
      await env.DB.prepare("UPDATE health_incidents SET email_status=? WHERE incident_key=?")
        .bind('recovery_'+text(status).slice(0,100),row.incident_key).run();
    }
  }
  return {alertsSent,recoveredSent,silentRecovery};
}

async function markDailyAttempt(env,br,attempts,status,error='',now=Date.now()){
  await Promise.all([
    metaPut(env,'daily_attempts_date',br.date),
    metaPut(env,'daily_attempts_today',attempts),
    metaPut(env,'last_daily_attempt_at',iso(now)),
    metaPut(env,'last_daily_attempt_status',status),
    metaPut(env,'last_daily_attempt_error',error)
  ]);
}

export async function runHealthMonitor(env, monitor=null, now=Date.now(),billing=null){
  const br=brParts(now);
  await Promise.all([metaPut(env,'last_health_started_at',iso(now)),metaPut(env,'daily_target_date',br.date)]);
  const [lastDigest,lastAttemptAt,attemptDate,attemptsRaw,lastAttemptStatus]=await Promise.all([
    metaGet(env,'daily_digest_date'),metaGet(env,'last_daily_attempt_at'),metaGet(env,'daily_attempts_date'),metaGet(env,'daily_attempts_today'),metaGet(env,'last_daily_attempt_status')
  ]);
  const decision=dailyDigestDecision(br,lastDigest,{lastAttemptAt:attemptDate===br.date?lastAttemptAt:'',now});
  let snapshot=null; let daily=decision.state; let dailySentThisRun=false; let correctedSentThisRun=false;
  try {
    const previousSnapshot=safeJson(await metaGet(env,'snapshot'),null);
    snapshot=await collectHealthSnapshot(env,monitor,now,false,billing);

    // O relatório diário tem prioridade sobre a sincronização de incidentes. Assim,
    // mesmo uma execução pressionada por CPU/I/O tenta entregar o digest primeiro.
    if(decision.due){
      const attempts=(attemptDate===br.date?n(attemptsRaw):0)+1;
      await markDailyAttempt(env,br,attempts,'SENDING','',now);
      // Only a successful daily delivery becomes the baseline. History is optional.
      const previous=safeJson(await metaGet(env,DAILY_RECORD_KEY).catch(()=>''),null);
      const status=await sendMail(env,digestMessage(snapshot,now,previous));
      if(status==='sent'){
        daily='sent';
        dailySentThisRun=true;
        await Promise.all([
          metaPut(env,'daily_digest_date',br.date),
          metaPut(env,'last_daily_sent_at',iso(now)),
          metaPut(env,'last_daily_attempt_status','SENT'),
          metaPut(env,'last_daily_attempt_error','')
        ]);
        await metaPut(env,DAILY_RECORD_KEY,JSON.stringify(dailyRecord(snapshot,br.date)))
          .catch(()=>console.warn('FDG-HEALTH-R1: histórico comparativo indisponível'));
      } else {
        daily='retrying';
        await Promise.all([metaPut(env,'last_daily_attempt_status','RETRYING'),metaPut(env,'last_daily_attempt_error',text(status))]);
      }
    } else if(decision.state==='missed'&&(attemptDate!==br.date||text(lastAttemptStatus)!=='MISSED')){
      daily='missed';
      await Promise.all([
        metaPut(env,'daily_attempts_date',br.date),
        metaPut(env,'daily_attempts_today',0),
        metaPut(env,'last_daily_attempt_status','MISSED'),
        metaPut(env,'last_daily_attempt_error','janela_08_00_11_59_encerrada')
      ]);
    } else if(decision.state==='sent') {
      daily='sent';
    }

    // Reenvio extraordinário solicitado explicitamente para 17/10/2026.
    // Não altera daily_digest_date nem o cron das 08:00; uma única entrega
    // após o deploy, com deduplicação persistente no D1.
    if (br.date===ONE_SHOT_REPORT_DATE && lastDigest===br.date &&
        await metaGet(env,ONE_SHOT_REPORT_KEY)!=='sent') {
      const corrected=digestMessage(snapshot,now);
      corrected.subject='[Fórmula do GOL] ✅ Health Report corrigido — reenvio único 17/10';
      corrected.body=corrected.body.replace('relatório diário 08:00 BRT','reenvio extraordinário único · programação diária permanece 08:00 BRT');
      const resendStatus=await sendMail(env,corrected);
      correctedSentThisRun=resendStatus==='sent';
      await metaPut(env,ONE_SHOT_REPORT_KEY,correctedSentThisRun?'sent':`retry:${text(resendStatus)}`);
    }

    const incidentSync=await syncIncidents(env,snapshot,now,{dailySentThisRun:dailySentThisRun||correctedSentThisRun});
    const overallRecovery=await syncOverallRecovery(env,previousSnapshot,snapshot,
      {dailySentThisRun:dailySentThisRun||correctedSentThisRun,coveredByActionRecovery:incidentSync.recoveredSent>0||incidentSync.silentRecovery>0,now});
    const completed={at:iso(now),state:snapshot.state,daily,overallRecovery:overallRecovery.status,incidentSync};
    await Promise.all([metaPut(env,'last_health_completed_at',iso(now)),metaPut(env,'last_health_run',JSON.stringify(completed)),metaPut(env,'last_health_error','')]);
    return {ok:true,state:snapshot.state,daily,snapshot};
  } catch(error){
    await metaPut(env,'last_health_error',`${iso(now)} ${text(error?.message||error).slice(0,240)}`).catch(()=>{});
    throw error;
  }
}

export async function healthMonitorStatus(env,now=Date.now()){
  const br=brParts(now);
  const [lastRun,snapshot,digestDate,targetDate,lastAttemptAt,lastAttemptStatus,lastAttemptError,attemptDate,attemptsRaw,lastSentAt,startedAt,completedAt,lastHealthError,lastOverallRecoveryAt,lastOverallRecoveryStatus,overallRecoveryPending]=await Promise.all([
    metaGet(env,'last_health_run'),metaGet(env,'snapshot'),metaGet(env,'daily_digest_date'),metaGet(env,'daily_target_date'),metaGet(env,'last_daily_attempt_at'),metaGet(env,'last_daily_attempt_status'),metaGet(env,'last_daily_attempt_error'),metaGet(env,'daily_attempts_date'),metaGet(env,'daily_attempts_today'),metaGet(env,'last_daily_sent_at'),metaGet(env,'last_health_started_at'),metaGet(env,'last_health_completed_at'),metaGet(env,'last_health_error'),metaGet(env,'last_overall_recovery_at'),metaGet(env,'last_overall_recovery_status'),metaGet(env,'overall_recovery_pending')
  ]);
  const decision=dailyDigestDecision(br,digestDate,{lastAttemptAt:attemptDate===br.date?lastAttemptAt:'',now});
  const completedMs=Date.parse(completedAt); const stale=!Number.isFinite(completedMs)||now-completedMs>15*60_000;
  const observed=safeJson(snapshot,null);
  const preview=observed?.dailyDigestVersion===DAILY_DIGEST_VERSION ? dailyView(observed,now) : null;
  const deliveryState=digestDate===br.date?'SENT':decision.state==='missed'?'MISSED':decision.state==='waiting'?'WAITING':decision.state==='retry_wait'||decision.state==='retrying'?'RETRYING':'PENDING';
  return {
    ok:true,
    lastRun:safeJson(lastRun,null),
    snapshot:observed,
    dailyDigestPolicy:preview?{version:DAILY_DIGEST_VERSION,alertCount:preview.alerts.length,
      includesBillingUsage:preview.showUsage,includesRoutineNotices:true,
      indicatorCount:observed.indicators.length,formats:['text','html']}:null,
    dailyDigestDate:digestDate,
    dailyDelivery:{targetDate:targetDate||br.date,state:deliveryState,attemptsToday:attemptDate===br.date?n(attemptsRaw):0,lastAttemptAt,lastAttemptStatus,lastAttemptError,lastSentAt,nextAttemptAt:decision.nextAttemptAt||null,recoveryWindowBrt:'08:00-11:59'},
    overallRecovery:{lastSentAt:lastOverallRecoveryAt,lastStatus:lastOverallRecoveryStatus,pending:Boolean(safeJson(overallRecoveryPending,null)),preservesDailySchedule:true},
    correctedReport:{date:ONE_SHOT_REPORT_DATE,status:(await metaGet(env,ONE_SHOT_REPORT_KEY))==='sent'?'SENT':'PENDING',extraOnly:true,dailySchedulePreserved:true},
    workerAvailability:{responding:true,schedulerFresh:!stale,lastCompletedAt:completedAt},
    scheduler:{healthCron:'*/5 * * * *',lastStartedAt:startedAt,lastCompletedAt:completedAt,stale,lastError:lastHealthError}
  };
}
