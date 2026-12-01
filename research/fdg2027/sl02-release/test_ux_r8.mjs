import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';
const src=readFileSync(new URL('./app.js',import.meta.url),'utf8');
const start=src.indexOf('function r8CertifiedMembership('),end=src.indexOf('function r8Composition(',start);
assert(start>=0&&end>start);
const classify=runInNewContext(src.slice(start,end)+'\nr8CertifiedMembership');
const read=p=>JSON.parse(readFileSync(new URL('../../../'+p,import.meta.url),'utf8'));
const p=read('dados-br/probabilidades-brasileirao.json'),a=read('dados-br/auditoria-probabilidades.json'),t=read('tabela.json'),r=read('resultados.json');
const classifyBase=()=>classify(p,a,t,r);
const c=classifyBase();assert(c.valid,'current published snapshot must reconcile');
assert(c.safe.length<=16&&c.down.length<=4);
const expectedSafe=p.clubes.filter(x=>x.probabilidades_detalhes.rebaixamento.impossivel_estruturalmente===true).map(x=>x.clube);
const expectedDown=p.clubes.filter(x=>x.probabilidades_detalhes.rebaixamento.certeza_estrutural===true).map(x=>x.clube);
assert.equal(JSON.stringify(c.safe),JSON.stringify(expectedSafe));
assert.equal(JSON.stringify(c.down),JSON.stringify(expectedDown));
const clone=x=>structuredClone(x);
for(const [key,mut] of [
 ['hash',v=>v[1].hash_entrada='0'.repeat(64)],
 ['stale result',v=>v[3].resultados.pop()],
 ['wrong model',v=>v[0].versao_modelo='AF-Previsão 2.0'],
 ['timestamp',v=>v[1].calculado_em='2000-01-01T00:00:00Z'],
 ['table points',v=>v[2].tabela[0].pontos++],
 ['duplicate result',v=>v[3].resultados[1].event_id=v[3].resultados[0].event_id],
 ['audit missing',v=>v[1]=null]
]){const v=clone([p,a,t,r]);mut(v);const got=classify(...v);assert(!got.valid,key);assert.equal(got.safe.length+got.down.length,0,key)}
const open=p.clubes.find(x=>!expectedSafe.includes(x.clube)&&!expectedDown.includes(x.clube));
if(open){
 const v=clone(p),d=v.clubes.find(x=>x.clube===open.clube).probabilidades_detalhes.rebaixamento;
 d.percentual_estimado=100;d.ocorrencias=2000000;d.exibicao='~100%';
 const observed=classify(v,a,t,r);assert(observed.valid);assert(!observed.down.includes(open.clube),'simulated 100 is not certainty');
 d.percentual_estimado=0;d.ocorrencias=0;d.exibicao='~0%';
 assert(!classify(v,a,t,r).safe.includes(open.clube),'simulated zero is not certainty');
 d.percentual_estimado=100;d.certeza_estrutural=true;d.motivo_certeza='fixture: new structural evidence';
 if(expectedDown.length<4)assert(classify(v,a,t,r).down.includes(open.clube),'new proven relegation enters composition');
}
console.log('UX-R8 snapshot PASS: source integrity, structural-vs-simulation semantics, automatic membership, stale/invalid snapshot rejection',c.safe.length,c.down.length);
