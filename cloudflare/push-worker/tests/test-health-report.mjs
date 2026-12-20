import { CF_BILLING_AUDIT_VERSION } from '../src/cloudflare-billing-audit.js';
import assert from 'node:assert/strict';
import { DatabaseSync } from 'node:sqlite';
import { readFileSync } from 'node:fs';
import { dailyRecord } from '../src/health-report.js';
import { digestMessage, runHealthMonitor, DAILY_DIGEST_VERSION, HEALTH_POLICY_VERSION,
  BILLING_TRANSITION_VERSION } from '../src/health-monitor.js';

const now=Date.parse('2026-12-20T11:00:00Z'), day=86400000;
const ids='site orchestrator github brasileirao continentais live-statistics live postgame sporting-integrity factual-integrity rag-runtime ops-control-plane mcp-ops highlights editorial infra openai cloudflare'.split(' ');
const iso=t=>new Date(t).toISOString();
const workers={status:'verified',periodStart:iso(now-5*day),periodEnd:iso(now+26*day),
  cpuMs:429173,cpuIncludedMs:30000000,cpuUsedPct:1.43,requests:2005,requestsIncluded:10000000,requestUsedPct:0.02,
  latestCpuAt:iso(now-day),latestRequestsAt:iso(now-day),projectedCpuMs:3400000,projectedRequests:15539};
const shot={
  state:'green',at:iso(now),policyVersion:HEALTH_POLICY_VERSION,dailyDigestVersion:DAILY_DIGEST_VERSION,
  billingTransitionVersion:BILLING_TRANSITION_VERSION,indicators:ids.map(id=>({id,label:'Check '+id+'!',severity:'green',detail:'OK '+id})),
  postgame:{pending:0,overdue:0,seasonCoverage:{finalizados:380,comPublico:380,comRenda:380},
    cost:{month:{estimatedUsd:2.007589,cutoff:'2026-12-01T03:00:00Z',byProvider:[{provider:'gemini',model:'example',calls:5,searches:2,estimatedUsd:2.007589}]},
      budget:{monthlyBudgetUsd:50},last24h:{estimatedUsd:0.06}}},
  providers:{calls:3,searches:4,failures:1,totalTokens:739,byProvider:[{provider:'gemini',calls:3,searches:4,total_tokens:739,failures:1}]},
  providerFailureSummary:{total:1,recovered:1,unresolved:0,activeUnresolved:0},
  providerFailureRows:[{provider:'gemini',at:'2026-12-20 10:20:00',phase:'search',httpStatus:429,recovered:true,detail:'PRIVATE_DATA'}],
  orchestrator:{workloadMode:'dormant',githubDispatchesLast24h:0},
  cloudflareBilling:{configured:true,ok:true,at:iso(now),currency:'USD',auditVersion:CF_BILLING_AUDIT_VERSION,transitionVersion:BILLING_TRANSITION_VERSION,reconciliationVersion:2,billedCost:0,workers}
};
const report=digestMessage(shot,now);
assert.match(report.subject,/18\/18 verdes/);
assert.match(report.body,/Sem relatório comparável/);
assert.match(report.body,/Projeção linear de IA/);
for(const check of shot.indicators) for(const format of [report.body,report.html]) assert.ok(format.includes(check.label));
for(const text of ['Central de ações','380/380','IA / AI Gateway','RAG','MCP Ops','PÓS-JOGO','gemini/example',
  'HTTP 429 · recuperada','07:20','739 tokens','4,02%','1,43%','0,02%','3.400.000','dormant']) {
  assert.ok(report.body.toUpperCase().includes(text.toUpperCase()),text);
  assert.ok(report.html.includes(text),text);
}
assert.doesNotMatch(report.body+report.html,/PRIVATE_DATA|undefined|NaN|🛑|🟡/);
assert.ok(report.html.includes('width:1.431%'));
assert.ok(Buffer.byteLength(report.html)<90000);
const prior={...dailyRecord(shot,'2026-12-19'),usd:1.95,cpu:420000,requests:1980};
prior.states.site='red';
const compared=digestMessage(shot,now,prior);
assert.match(compared.body,/Problema crítico → Operação normal/);
assert.match(compared.body,/CPU acumulada · \+9.173 ms/);
assert.match(compared.body,/Requisições acumuladas · \+25/);
assert.match(compared.body,/IA acumulada no mês · \+0,0576 USD/);
for(const change of [{date:'2026-12-18'},{cycle:'another',month:'another'}])
  assert.doesNotMatch(digestMessage(shot,now,{...prior,...change}).body,/CPU acumulada|Requisições acumuladas|IA acumulada no mês/);
const attack=structuredClone(shot);
attack.indicators.push({id:'new',label:'Adicional <img src=x> & alerta',severity:'yellow',detail:'authorization: Bearer privateValue'});
attack.indicators[0].severity='red';
attack.indicators[0].detail='HTTP 503';
const red=digestMessage(attack,now);
assert.match(red.subject,/crítico · 17\/19/);
assert.ok(red.body.indexOf('HTTP 503')<red.body.indexOf('Adicional'));
assert.match(red.html,/&lt;img src=x&gt; &amp; alerta/);
assert.doesNotMatch(red.html+red.body,/privateValue/);
assert.doesNotMatch(red.html,/<img/);
for(const s of ['IMPACTO','RESPONSÁVEL','O QUE FAZER','PRÓXIMA CHECAGEM','VERIFICAR']) assert.ok(red.body.includes(s));
if (process.env.FDG_TEST_CHROME) {
  const {execFileSync}=await import('node:child_process');
  const {mkdtempSync,writeFileSync,rmSync}=await import('node:fs');
  const dir=mkdtempSync('/tmp/fdg-report-');
  try {
    for (const sample of [report,red]) {
      const widths=[320,360,390,768,1280];
      const frames=widths.map(width=>`<iframe width="${width}" height="900" src="mail.html"></iframe>`);
      writeFileSync(dir+'/mail.html',sample.html);
      writeFileSync(dir+'/layout.html',frames.join('')+`<script>
        window.onload=()=>document.querySelectorAll("iframe").forEach(frame=>{
          const doc=frame.contentDocument;
          frame.dataset.layout=[frame.contentWindow.innerWidth,doc.documentElement.scrollWidth,doc.querySelectorAll('h2').length].join(',');
        });
      </script>`);
      const out=execFileSync('google-chrome',['--headless','--disable-gpu','--disable-background-networking',
        '--no-first-run','--no-sandbox','--allow-file-access-from-files','--user-data-dir='+dir+'/profile',
        '--dump-dom','file://'+dir+'/layout.html'],{encoding:'utf8',timeout:20000,stdio:['ignore','pipe','pipe']});
      const matches=[...out.matchAll(/data-layout="(\d+),(\d+),(\d+)"/g)];
      assert.equal(matches.length,widths.length);
      matches.forEach((m,i)=>assert.ok(+m[1]===widths[i] && +m[2]<=widths[i] && +m[3]>=12,'layout '+m[0]));
    }
    console.log('FDG-HEALTH-R1 Chrome PASS · 2 states × 5 widths');
  } finally { rmSync(dir,{recursive:true,force:true,maxRetries:3}); }
}
const fresh=structuredClone(shot);
fresh.cloudflareBilling.workers.periodStart=iso(now-2*day);
assert.doesNotMatch(digestMessage(fresh,now).body,/3.400.000/);
const missing=structuredClone(shot);
delete missing.postgame.cost;
delete missing.postgame.seasonCoverage.comRenda;
assert.doesNotMatch(digestMessage(missing,now).body,/US\$ 0.00|renda 0\/380/i);

// Real scheduler, failed transport, retry delay and next-day comparison in SQLite.
const db=new DatabaseSync(':memory:');
db.exec(readFileSync(new URL('../migrations/0011_health_monitor.sql',import.meta.url),'utf8'));
const inbox=[];
let reject=true;
const env={EMAIL_DESTINO:'test@example.org',EMAIL:{async send(m){if(reject) throw Error('fixture');inbox.push(m);}},
  DB:{prepare(q){
    const stmt=db.prepare(q);
    const bind=(...args)=>({first:()=>stmt.get(...args),all:()=>({results:stmt.all(...args)}),run:()=>stmt.run(...args)});
    return {...bind(),bind};
  }}};
const base=()=>db.prepare("SELECT value FROM health_monitor_meta WHERE key='health_report_previous_v3'").get();
async function tick(t) {
  db.prepare("INSERT OR REPLACE INTO health_monitor_meta(key,value) VALUES('snapshot',?)")
    .run(JSON.stringify({...shot,at:iso(t),cloudflareBilling:{...shot.cloudflareBilling,at:iso(t)}}));
  await runHealthMonitor(env,null,t);
}
await tick(now);
assert.equal(base(),undefined);
reject=false;
await tick(now+60000);
assert.equal(inbox.length,0);
await tick(now+900000);
await tick(now+1200000);
assert.equal(inbox.length,1);
assert.equal(JSON.parse(base().value).date,'2026-12-20');
await tick(now+day);
assert.equal(inbox.length,2);
assert.match(inbox[1].text,/Sem mudança de estado/);
assert.match(inbox[1].html,/CPU acumulada/);
db.close();
console.log('FDG-HEALTH-R1 PASS · 18+ indicators, HTML/text, transitions, safety, D1 retry, once per day, comparison');
