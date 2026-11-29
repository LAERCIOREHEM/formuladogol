import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import vm from 'node:vm';
const read=p=>JSON.parse(readFileSync(new URL('../'+p,import.meta.url),'utf8'));
const app=readFileSync(new URL('../research/fdg2027/sl02-release/app.js',import.meta.url),'utf8');
const start=app.indexOf('function cfZones('),end=app.indexOf('function tableMarkup(',start);
assert.ok(start>=0&&end>start);
const ctx=vm.createContext({esc:String});
vm.runInContext(app.slice(start,end),ctx);
const rows=read('tabela.json').tabela,prob=read('dados-br/probabilidades-brasileirao.json'),lib=read('dados-br/competicoes-af-previsao/libertadores.json'),copa=read('dados-br/competicoes-af-previsao/copa-do-brasil.json'),sulamericana=read('dados-br/competicoes-af-previsao/sul-americana.json');
function scenario(winner,down=false){
 const s=structuredClone(lib);s.eventos=s.eventos.map(e=>e.fase_ordem===900?{...e,concluido:!!winner,estado:winner?'post':'pre',vencedor:winner}:e);
 const r=rows.map(e=>({...e,jogos:down?38:e.jogos,pos:down&&e.time==='Grêmio'?18:e.pos}));
 return ctx.cfZones(r,{copa,libertadores:s,sulamericana},prob,down);
}
assert.equal(scenario('').guarantee,6);
let z=scenario('Palmeiras');assert.equal(z.direct,5);assert.equal(z.guarantee,7);assert.equal(z.max,8);
assert.equal(ctx.cfRowZone({pos:7},z),'preliminary');assert.equal(ctx.cfRowZone({pos:8},z),'conditional');
assert.equal(ctx.cfRowZone({pos:17},z),'relegation');
z=scenario('Palmeiras',true);assert.equal(z.guarantee,8);assert.equal(z.direct,6);assert.equal(z.max,8);
assert.equal(ctx.cfZones(rows,null,prob),null);
console.log('CF-R1 zones G6/G7/G8, missing sources and conditional labels PASS');
