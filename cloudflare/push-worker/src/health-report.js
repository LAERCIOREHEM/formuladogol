// FDG-HEALTH-R1. Pure renderer and a compact comparison record.
// Keep the same sections, order and values in plain text and HTML.
const DAY = 86400000;
const STATUS = 'https://push.formuladogol.com.br/v1/health-monitor/status';
const groups = [
  ['Infraestrutura', ['site','orchestrator','github','infra','cloudflare']],
  ['Operação esportiva', ['brasileirao','continentais','live-statistics','live','postgame','highlights','editorial']],
  ['Inteligência e integridade', ['sporting-integrity','factual-integrity','rag-runtime','ops-control-plane','mcp-ops','openai']]
];
const colors = {green:'#087458',info:'#205ca6',yellow:'#925400',red:'#b32738'};
const icons = {green:'🟢',info:'🔵',yellow:'🟡',red:'🔴'};
const states = {green:'Operação normal',info:'Informativo',yellow:'Atenção',red:'Problema crítico'};
const numeric = v => typeof v === 'number' && Number.isFinite(v);
const num = new Intl.NumberFormat('pt-BR',{maximumFractionDigits:2});
const fmt = x => numeric(x) ? num.format(x) : '—';
const pct = x => x.toFixed(2).replace('.',',')+'%';
const money = x => 'US$ '+x.toFixed(2).replace('.',',');
const known = x => x === true ? 'ativo' : x === false ? 'indisponível' : '—';
const clean = x => String(x ?? '').replace(/[\r\n\t]+/g,' ')
  .replace(/(bearer\s+|(?:api[_-]?key|access[_-]?token|secret|password)\s*[:=]\s*)[^\s,;]+/gi,'$1[REDACTED]');
const escape = x => clean(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;')
  .replaceAll('"','&quot;').replaceAll("'",'&#39;');

export function dailyRecord(snapshot,date) {
  const post = snapshot.postgame || {};
  const cf = snapshot.cloudflareBilling;
  const workers = cf?.ok && !cf.transition && cf.workers?.status==='verified' ? cf.workers : {};
  return {
    date, states:Object.fromEntries((snapshot.indicators||[]).map(i=>[i.id,i.severity])),
    pending:post.pending, dispatches:snapshot.orchestrator?.githubDispatchesLast24h,
    recovered:snapshot.providerFailureSummary?.recovered,
    month:post.cost?.month?.cutoff, usd:post.cost?.month?.estimatedUsd,
    cycle:workers.periodStart, cpu:workers.cpuMs, requests:workers.requests
  };
}

function comparison(today,previous,indicators) {
  if (!previous?.states || Date.parse(today.date)-Date.parse(previous.date)!==DAY)
    return ['Sem relatório comparável do dia anterior. A comparação começa após dois envios em dias consecutivos.'];
  const lines = [];
  for (const i of indicators) {
    const prior = previous.states[i.id];
    if (prior!==i.severity)
      lines.push(`${i.label||i.id} · ${states[prior]||'Novo'} → ${states[i.severity]}`);
  }
  const active = new Set(indicators.map(i=>i.id));
  for (const id of Object.keys(previous.states)) if (!active.has(id)) lines.push(id+' · ausente hoje');
  if (!lines.length) lines.push('Sem mudança de estado nos indicadores.');
  function delta(key,label,unit='') {
    if (!numeric(today[key]) || !numeric(previous[key])) return;
    const d = today[key]-previous[key];
    const amount = key==='usd' ? Math.abs(d).toFixed(4).replace('.',',') : fmt(Math.abs(d));
    lines.push(`${label} · ${d<0?'−':d>0?'+':''}${amount}${unit}`);
  }
  delta('pending','Pendências de pós-jogo');
  delta('dispatches','Disparos do GitHub em 24h');
  delta('recovered','Falhas de IA recuperadas em 24h');
  if (today.month && today.month===previous.month) delta('usd','IA acumulada no mês',' USD');
  if (today.cycle && today.cycle===previous.cycle) {
    delta('cpu','CPU acumulada',' ms');
    delta('requests','Requisições acumuladas');
  } else lines.push('Cloudflare sem comparação entre ciclos diferentes ou incompletos.');
  return lines;
}

export function renderReport(snapshot,{date,dateLabel,alerts,actions,postgame,billing,formatDate,previous}) {
  const checks = snapshot.indicators || [];
  const count = level => checks.filter(i=>i.severity===level).length;
  const green = count('green');
  const level = snapshot.state==='red'||count('red')||alerts.some(a=>a.severity==='red') ? 'red'
    : snapshot.state==='yellow'||count('yellow')||alerts.length||!checks.length ? 'yellow' : 'green';
  const title = level==='green'?'Tudo normal':states[level];
  const coverage = `${green}/${checks.length} verdes`;
  const summary = `${icons[level]} ${states[level]} · ${coverage}` + (checks.length?' · '+fmt(100*green/checks.length)+'%':'');
  const subject = `[Fórmula do GOL] ${icons[level]} Health Report · ${title} · ${coverage} · ${dateLabel}`;
  const sections = [];
  function section(name,lines) {
    const rows = lines.filter(Boolean).map(line=>typeof line==='string'?{text:line}:line);
    if (rows.length) sections.push({name,rows});
  }
  const post = snapshot.postgame || {};
  const cov = post.seasonCoverage || {};
  const cost = post.cost || {};
  const cf = snapshot.cloudflareBilling || {};
  const w = cf.workers || {};
  const verified = cf.ok && !cf.transition && w.status==='verified';
  const ai = snapshot.providers || {};
  const failures = snapshot.providerFailureSummary;
  const stack = snapshot.aiStack || {};
  const reliability = snapshot.reliabilityIntelligence || {};
  const orch = snapshot.orchestrator || {};
  const metrics = [];
  function meter(label,value,limit,unit,format=fmt) {
    if (!numeric(value)||!numeric(limit)||limit<=0) return;
    const percent = 100*value/limit;
    metrics.push({text:`${label} · ${format(value)} / ${format(limit)}${unit} · ${pct(percent)}`,percent});
  }
  meter('IA no mês',cost.month?.estimatedUsd,cost.budget?.monthlyBudgetUsd,'',money);
  if (verified) {
    meter('CPU',w.cpuMs,w.cpuIncludedMs,' ms');
    meter('Requisições',w.requests,w.requestsIncluded,'');
  }
  const actionBlock = () => section('Central de ações',actions.slice(1));
  if (level!=='green') actionBlock();
  const ratio = v => numeric(v)&&cov.finalizados>0 ? `${v}/${cov.finalizados} (${fmt(100*v/cov.finalizados)}%)` : '—';
  section('Resumo executivo',[
    `${count('info')} informativos · ${count('yellow')} em atenção · ${count('red')} críticos`,
    level==='green'?'Nenhuma ação necessária.':`${alerts.length} alerta(s) para acompanhamento.`,
    checks.some(i=>i.id==='site') && 'Site · '+checks.find(i=>i.id==='site').detail,
    `Brasileirão · Público ${ratio(cov.comPublico)} · Renda ${ratio(cov.comRenda)}`,
    `Pós-jogo · ${fmt(post.pending)} pendências · ${fmt(post.overdue)} fora do prazo`,
    failures && `IA em 24h · ${fmt(failures.recovered)} falhas recuperadas · ${fmt(failures.unresolved)} sem sucesso posterior`,
    ...metrics,
    verified && numeric(cf.billedCost) && `Custo variável da conta Cloudflare · ${cf.currency||'—'} ${cf.billedCost.toFixed(2).replace('.',',')}`
  ]);
  if (level==='green') actionBlock();
  section('Desde o relatório de ontem', comparison(dailyRecord(snapshot,date),previous,checks));
  const seen = new Set();
  for (const [name,ids] of [...groups,['Outros indicadores',null]]) {
    const entries = checks.filter(i=>ids?ids.includes(i.id):!seen.has(i));
    section(name,entries.map(i=>{
      seen.add(i);
      return {severity:i.severity,text:`${icons[i.severity]||'•'} ${i.label||i.id} · ${i.detail||states[i.severity]||'Sem diagnóstico'}`};
    }));
  }
  section('Confiabilidade e inteligência operacional',[
    `Base RAG · ${known(reliability.ragKnowledgeBaseReady)} · Runtime ${known(reliability.ragRuntimeEnabled)} · v${reliability.ragRuntimeVersion??'—'}`,
    `${fmt(reliability.ragSourceCount)} fontes · ${fmt(reliability.ragChunkCount)} trechos · sem chamada de IA na recuperação`,
    `MCP Ops · ${known(reliability.mcpOpsEnabled)} · ${reliability.mcpReadOnly?'somente leitura':'modo não confirmado'} · ${reliability.mcpProtocolVersion||'—'}`,
    `${fmt(reliability.mcpTools)} ferramentas · ${fmt(reliability.mcpResources)} recursos`,
    stack.fineTuning==='not_used_by_design' && 'Fine-tuning não utilizado por decisão de projeto.'
  ]);
  section('Orquestrador',[
    `Modo · ${orch.workloadMode||'—'} · Disparos GitHub em 24h · ${fmt(orch.githubDispatchesLast24h)}`,
    'Próximo jogo relevante · '+formatDate(orch.nextRelevantMatchAt),
    'Última consulta ao vivo · '+formatDate(snapshot.lastLivePollAt)
  ]);
  const start = Date.parse(cost.month?.cutoff);
  const measured = Date.parse(snapshot.at);
  const end = new Date(start);
  end.setUTCMonth(end.getUTCMonth()+1);
  if (numeric(cost.month?.estimatedUsd) && measured-start>=3*DAY && measured<end.getTime()) {
    const projection = cost.month.estimatedUsd * (end.getTime()-start)/(measured-start);
    postgame = [...postgame,'Projeção linear de IA até o fim do mês · '+money(projection)+' se o ritmo médio se mantiver.'];
  }
  const split = postgame.findIndex(line=>line.startsWith('CUSTO ESTIMADO'));
  if (split>0) {
    section(postgame[0],postgame.slice(1,split));
    section(postgame[split],postgame.slice(split+1));
  } else section('Pós-jogo',['Dados indisponíveis.']);
  section('IA / AI Gateway · últimas 24h',[
    `Gateway · ${stack.gateway||'—'} · Autenticação ${stack.gatewayAuthConfigured?'configurada':'não confirmada'}`,
    `${fmt(ai.calls)} chamadas · ${fmt(ai.searches)} buscas web · ${fmt(ai.totalTokens)} tokens · ${fmt(ai.failures)} falhas`,
    ...(ai.byProvider||[]).map(r=>`${r.provider} · ${fmt(r.calls)} chamadas · ${fmt(r.searches)} buscas · ${fmt(r.total_tokens)} tokens · ${fmt(r.failures)} falhas`)
  ]);
  section('Histórico de recuperação · IA em 24h',[
    failures ? `${fmt(failures.total)} falhas · ${fmt(failures.recovered)} recuperadas · ${fmt(failures.unresolved)} sem sucesso posterior · ${fmt(failures.activeUnresolved)} em partidas pendentes` : 'Conciliação de falhas indisponível.',
    ...(snapshot.providerFailureRows||[]).slice(0,12).map(r=>{
      const at = /^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$/.test(r.at)?r.at.replace(' ','T')+'Z':r.at;
      return `${formatDate(at)} · ${r.provider} · ${r.phase||r.purpose} · HTTP ${r.httpStatus??'—'} · ${r.recovered?'recuperada':'sem sucesso posterior'}`;
    })
  ]);
  section(billing[0],['Consulta à Cloudflare · '+formatDate(cf.at),...billing.slice(1)]);
  return compose({subject,summary,level,dateLabel,sections,measured:formatDate(snapshot.at)});
}

function compose({subject,summary,level,dateLabel,sections,measured}) {
  const when = `${dateLabel} · 08h BRT · Medição geral em ${measured} BRT`;
  const body = ['FÓRMULA DO GOL — HEALTH REPORT',when,summary,
    ...sections.flatMap(s=>['',s.name.toUpperCase(),...s.rows.map(row=>clean(row.text))]),
    '','Diagnóstico técnico · '+STATUS].join('\n');
  const rowHtml = ({text,severity,percent})=>{
    let bar = '';
    if (numeric(percent)) {
      const width = Math.min(100,Math.max(0,percent));
      const color = percent>=100?colors.red:percent>=80?colors.yellow:colors.green;
      bar = `<div style="background:#e1e9ed;height:6px;margin-top:7px;border-radius:4px"><div style="width:${width.toFixed(3)}%;background:${color};height:6px;border-radius:4px"></div></div>`;
    }
    const style = severity ? 'color:'+(colors[severity]||'#193247')+';' : '';
    const divider = severity ? text.indexOf(' · ') : -1;
    const label = divider<0 ? escape(text) :
      '<strong>'+escape(text.slice(0,divider))+'</strong><br><span style="color:#243d50">'+escape(text.slice(divider+3))+'</span>';
    return `<div style="${style}padding:9px 0;border-bottom:1px solid #e6edf1">${label}${bar}</div>`;
  };
  const cards = sections.map(s=>`<tr><td style="padding:16px 20px;background:#ffffff;border-top:10px solid #eef3f6">
    <h2 style="font-size:16px;line-height:1.35;color:#12304a;margin:0 0 5px">${escape(s.name)}</h2>
    ${s.rows.map(rowHtml).join('')}</td></tr>`).join('');
  const header = `<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${escape(subject)}</title></head>
  <body style="margin:0;background:#eef3f6"><table lang="pt-BR" role="presentation" align="center" width="100%" cellpadding="0" cellspacing="0" style="max-width:660px;width:100%;table-layout:fixed;font:15px/1.5 Arial,sans-serif;color:#243d50;overflow-wrap:anywhere;word-break:break-word">
  <tr><td style="background:#102d45;padding:22px;color:white">
  <div style="letter-spacing:2px;color:#85e4c2;font-size:12px;font-weight:bold">FÓRMULA DO GOL</div>
  <h1 style="margin:4px 0;font-size:26px">Health Report</h1><div style="font-size:13px;color:#d9ebf3">${escape(when)}</div></td></tr>
  <tr><td style="background:${colors[level]};color:white;padding:14px 20px;font-weight:bold;font-size:17px">${escape(summary)}</td></tr>`;
  const footer = `<tr><td style="text-align:center;padding:24px"><a style="color:#13558d;font-weight:bold" href="${STATUS}">Abrir diagnóstico técnico</a></td></tr></table></body></html>`;
  let html = header+cards+footer;
  // A very large backlog should not cause the email client to clip entire sections.
  if (new TextEncoder().encode(html).length>90000)
    html = header+'<tr><td style="padding:16px;background:white">'+body.split('\n').slice(3,-1).map(escape).join('<br>')+'</td></tr>'+footer;
  return {subject,body,html};
}
