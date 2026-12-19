// FDG-CF-HF1. Offline UTC clock, in-memory D1, fake mail and billing.
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { readFileSync } from 'node:fs';
import { nextMonthUtc, auditCloudflareBilling, billingTransition } from '../src/cloudflare-billing-audit.js';
import { cloudflareBillingSummary, cloudflareSeverity, cloudflareDigestLines,
  digestMessage, runHealthMonitor, DAILY_DIGEST_VERSION, BILLING_TRANSITION_VERSION, HEALTH_POLICY_VERSION, overallRecoveryDecision, syncIncidents, healthMonitorStatus } from '../src/health-monitor.js';
import { governanceDecision } from '../src/cost-shield.js';
import { buildActionCenter } from '../src/health-action-center.js';

const sql=new DatabaseSync(':memory:');
sql.exec(readFileSync(new URL('../migrations/0011_health_monitor.sql',import.meta.url),'utf8'));
const sent=[];
const env={AI_GATEWAY_ACCOUNT_ID:'fixture',CLOUDFLARE_BILLING_READ_TOKEN:'fixture',
  EMAIL_DESTINO:'health@example.com',EMAIL:{async send(x){sent.push(x.subject);}},
  DB:{prepare(q){
    const stmt=sql.prepare(q);
    const bind=(...args)=>({first:()=>stmt.get(...args),all:()=>({results:stmt.all(...args)}),run:()=>stmt.run(...args)});
    return {...bind(),bind};
  }}};
const min=60000,day=1440*min,iso=t=>new Date(t).toISOString();
const boundary=Date.parse('2026-12-19T00:00:00Z');
const period=Date.parse('2026-11-19T00:00:00Z');
function pair(start,end,amount=1234){
  return ['CPU Time','Requests'].map((name,i)=>({
    ServiceFamilyName:'Workers',ServiceName:'Workers Standard',
    x_BillableMetricName:'Workers Standard '+name,
    x_BillableMetricId:'workers_standard_'+(i?'requests':'cpu_time'),
    BillingPeriodStart:iso(start),ChargePeriodStart:iso(end-day),ChargePeriodEnd:iso(end),
    ConsumedQuantity:i?555:amount,ConsumedUnit:i?'Requests':'Milliseconds',BillingCurrency:'USD',BilledCost:0
  }));
}
const old=pair(period,boundary-day);
for(const [a,b] of [['2026-12-19','2027-01-19'],['2027-01-31','2027-02-28'],
  ['2028-01-31','2028-02-29'],['2028-02-29','2028-03-29'],['2027-04-30','2027-05-30']]){
  const start=Date.parse(a),end=Date.parse(b),rows=pair(start,end);
  assert.equal(nextMonthUtc(start),end);
  const transition=now=>billingTransition(rows,auditCloudflareBilling(rows,now),null,now);
  assert.equal(transition(end-1),null);
  assert.equal(transition(end).phase,'pending');
  assert.equal(transition(end+day-1).phase,'pending');
  assert.equal(transition(end+day).phase,'delayed');
  assert.equal(transition(end+2*day-1).phase,'delayed');
  assert.equal(transition(end+2*day).phase,'overdue');
}
const read=now=>cloudflareBillingSummary(env,now);
const original=globalThis.fetch;
let calls=0,rows=old,status=200;
globalThis.fetch=async url=>{
  assert.match(String(url),/billable-usage$/);
  calls++;
  return Response.json({success:status===200,result:rows},{status});
};
function shot(cf){
  const severity=cloudflareSeverity(cf);
  const snapshot={state:severity==='info'?'green':severity,cloudflareBilling:cf,
    indicators:[{id:'cloudflare',label:'Cloudflare',severity,detail:'fixture'}]};
  snapshot.actionCenter=buildActionCenter(snapshot);
  return snapshot;
}
try{
  for(const r of [[],[old[0]],old.map(x=>({...x,BillingPeriodStart:'bad'})),pair(boundary+day,boundary+2*day)]){
    const audit=auditCloudflareBilling(r,boundary);
    assert.equal(billingTransition(r,audit,null,boundary),null);
  }
  assert.equal(cloudflareSeverity(await read(boundary-5*min)),'green');
  const pending=await read(boundary);
  assert.equal(calls,2,'old green cache expires exactly at rollover');
  assert.equal(pending.ok,false);
  assert.equal(pending.workers.cpuMs,null);
  assert.equal(pending.billedCost,null);
  assert.equal(pending.lastVerified.cpuMs,1234);
  assert.match(cloudflareDigestLines(pending).join(' '),/histórica/);
  const info=shot(pending);
  assert.equal(cloudflareSeverity(pending),'info');
  assert.equal(info.actionCenter.requiresAttention.length,0);
  assert.equal(info.actionCenter.informational.length,1);
  assert.equal(overallRecoveryDecision({state:'red'},info),false);
  // Reproduce the 08h report. Diagnostic notes must remain in the JSON only.
  const morning=boundary+11*60*min;
  const normal={...info,postgame:{seasonCoverage:{finalizados:380,comPublico:380,comRenda:380},
    cost:{month:{estimatedUsd:1.9489},budget:{monthlyBudgetUsd:50}}},
    indicators:[...Array.from({length:17},(_,i)=>({id:'ok'+i,severity:'green'})),
      {id:'cloudflare',label:'Cloudflare',severity:'info',detail:'Aguardando os primeiros dados do ciclo'}]};
  normal.actionCenter=buildActionCenter(normal,morning);
  const report=digestMessage(normal,morning);
  assert.match(report.subject,/Tudo normal/);
  assert.match(report.body,/380\/380/);
  assert.match(report.body,/1\.95/);
  assert.doesNotMatch(report.subject+report.body,/aguardando|faturamento|17\/18|18\/18|transição|Cloudflare|históric|🟡|🔵|🛑|15 minutos/i);
  assert.equal(normal.indicators.length,18);
  assert.match(normal.actionCenter.informational[0],/Aguardando/);
  const mixed={...normal,state:'red',indicators:[...normal.indicators,
    {id:'site',severity:'red',detail:'HTTP 503',label:'Site'}]};
  mixed.actionCenter=buildActionCenter(mixed,morning);
  const red=digestMessage(mixed,morning);
  assert.match(red.subject,/crítico/);
  assert.match(red.body,/HTTP 503/);
  assert.doesNotMatch(red.body,/aguardando|transição|17\/18/i);
  const legacy='faturamento sem validação (no_current_billing_cycle)';
  sql.prepare("INSERT INTO health_incidents(incident_key,indicator,severity,status,detail,opened_at,email_status) VALUES('health:cloudflare','Cloudflare','yellow','open',?,?,'sent')").run(legacy,iso(boundary+35*min));
  // Exercise the actual cron with a fresh cached snapshot and a fake transport.
  const cached={...normal,at:iso(morning),dailyDigestVersion:DAILY_DIGEST_VERSION,
    policyVersion:HEALTH_POLICY_VERSION,billingTransitionVersion:BILLING_TRANSITION_VERSION,
    cloudflareBilling:{...pending,at:iso(morning)}};
  sql.prepare("INSERT INTO health_monitor_meta(key,value) VALUES('snapshot',?)").run(JSON.stringify(cached));
  const inbox=[];
  const mockEnv={...env,EMAIL:{async send(message){inbox.push(message);}}};
  assert.equal((await runHealthMonitor(mockEnv,null,morning)).daily,'sent');
  await runHealthMonitor(mockEnv,null,morning+min);
  assert.equal(inbox.length,1);
  assert.equal(inbox[0].subject,report.subject);
  assert.equal(inbox[0].text,report.body);
  const live=await healthMonitorStatus(mockEnv,morning+min);
  assert.deepEqual(live.dailyDigestPolicy,{version:2,alertCount:0,includesBillingUsage:false,includesRoutineNotices:false});
  assert.equal(live.workerAvailability.schedulerFresh,true);
  assert.equal(live.snapshot.cloudflareBilling.transition.phase,'pending');
  assert.equal(sql.prepare("SELECT email_status FROM health_incidents").get().email_status,'resolved_silent');
  assert.equal(sent.length,0);
  await syncIncidents(env,info,boundary);
  await read(boundary+14*min);
  assert.equal(calls,2);
  rows=[];
  assert.equal(cloudflareSeverity(await read(boundary+15*min)),'info');
  assert.equal(calls,3);
  rows=old;
  await read(boundary+day-1);
  const warning=shot(await read(boundary+day));
  assert.equal(warning.state,'yellow');
  assert.match(digestMessage(warning).body,/Cloudflare/);
  await syncIncidents(env,warning,boundary+day);
  assert.equal(sent.length,0);
  await syncIncidents(env,warning,boundary+day+15*min);
  assert.equal(sent.length,1);
  await syncIncidents(env,warning,boundary+day+20*min);
  assert.equal(sent.length,1);
  await read(boundary+2*day-1);
  const overdue=shot(await read(boundary+2*day));
  assert.equal(overdue.state,'red');
  assert.match(digestMessage(overdue).subject,/crítico/);
  await syncIncidents(env,overdue,boundary+2*day);
  assert.equal(sent.length,2);
  assert.match(sent[1],/CRÍTICO/);
  await syncIncidents(env,info,boundary+2*day+5*min);
  assert.equal(sql.prepare('SELECT status FROM health_incidents').get().status,'open');
  rows=pair(boundary,boundary+2*day,200);
  const resumed=await read(boundary+2*day+15*min);
  assert.equal(resumed.transition,null);
  assert.match(digestMessage(shot(resumed)).body,/Cloudflare · CPU/);
  assert.equal(resumed.workers.cpuMs,200);
  assert.equal(cloudflareSeverity(resumed),'green');
  for(const i of [15,20,25]) await syncIncidents(env,shot(resumed),boundary+2*day+i*min);
  assert.equal(sent.length,3);
  assert.match(sent[2],/RECUPERADO/);
  for(status of [401,403,500]){
    const failed=await read(boundary+3*day);
    assert.equal(cloudflareSeverity(failed),status===500?'yellow':'red');
    assert.equal(failed.lastVerified.cpuMs,200);
    assert.ok(!failed.transition);
    if(status!==500) assert.match(digestMessage(shot(failed)).body,/Billing Read/);
  }
  assert.equal(cloudflareSeverity(auditCloudflareBilling(pair(boundary,boundary+day,31e6),boundary+day)),'red');
  const state={cycleStart:iso(period),lastSuccessAt:boundary-min,cycleUsd:11.49};
  const shield=governanceDecision(state,boundary);
  assert.equal(shield.billingVerified,false);
  assert.equal(shield.lastVerifiedCycle.costUsd,11.49);
  assert.equal(shield.cycleUsd,null);
  assert.equal(shield.essentialSportsAllowed,true);
  assert.equal(governanceDecision({...state,lastVerifiedMode:'optional_paused'},boundary).optionalAllowed,false);
  assert.equal(governanceDecision({...state,lastVerifiedMode:'optional_paused'},boundary+60*min).optionalAllowed,true);
  assert.equal(governanceDecision({...state,d1LastSuccessAt:boundary,d1Read:5e9},boundary).optionalAllowed,false);
  const health=await healthMonitorStatus(env,morning+17*min);
  assert.equal(health.workerAvailability.responding,true);
  assert.equal(health.workerAvailability.schedulerFresh,false);
  console.log('FDG-CF-HF1 PASS · UTC, cache, history, 24/48h, HTTP, alerts, recovery, D1, cost shield');
}finally{globalThis.fetch=original;sql.close();}
