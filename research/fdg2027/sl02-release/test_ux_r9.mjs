import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
import assert from 'node:assert/strict';
const src=readFileSync(new URL('./app.js',import.meta.url),'utf8');
const cert=src.slice(src.indexOf('function r8CertifiedMembership('),src.indexOf('function r8Composition('));
const r9=src.slice(src.indexOf('const R9_LEVELS='),src.indexOf('function prob(){'));
const {r9Validate,r9Gap,r9Goal,R9_GOALS}=runInNewContext(cert+r9+'\n({r9Validate,r9Gap,r9Goal,R9_GOALS})');
const read=p=>JSON.parse(readFileSync(new URL('../../../'+p,import.meta.url),'utf8'));
const args=['dados-br/probabilidades-brasileirao.json','dados-br/auditoria-probabilidades.json','tabela.json','resultados.json','dados-br/probabilidades-por-pontuacao.json'].map(read);
assert(r9Validate(...args),'published source must reconcile');
for(const mut of [v=>v[4]=null,v=>v[4].hash_entrada='0'.repeat(64),v=>v[4].simulacoes=100,v=>v[4].niveis.pop(),v=>v[4].niveis[0].titulo='81',v=>v[4].niveis[1].permanencia=0,v=>v[2].tabela[0].pontos++,v=>v[3].resultados.pop(),v=>v[1].hash_entrada='1'.repeat(64)]){
 const v=structuredClone(args);mut(v);assert(!r9Validate(...v),'invalid revision/threshold accepted');
}
assert.equal(r9Gap(null,43,1).status,'unknown');
assert.equal(r9Gap(43,43,1).status,'reached');
assert.equal(r9Gap(44,43,1).gained,1);
assert.equal(r9Gap(45,43,1).gained,3);
assert.equal(r9Gap(47,43,1).status,'unreachable');
assert.equal(r9Gap(44,43,0).status,'unreachable');
const fake={probabilidades_detalhes:{campeao:{percentual_estimado:100,certeza_estrutural:false},rebaixamento:{percentual_estimado:0,impossivel_estruturalmente:false},sem_competicao_continental:{percentual_estimado:100,certeza_estrutural:true}}};
assert.equal(r9Goal(fake,R9_GOALS[0]).proof,'');
assert.equal(r9Goal(fake,R9_GOALS[3]).proof,'');
assert.equal(r9Goal(fake,R9_GOALS[2]).proof,'impossible');
const champ=args[0].clubes.find(x=>x.probabilidades_detalhes.campeao.certeza_estrutural);
assert.equal(r9Goal(champ,R9_GOALS[0]).proof,'certain');
console.log('UX-R9 deterministic PASS: 11 levels, snapshot rejection, nulls, reachability, structural-vs-simulation semantics');
