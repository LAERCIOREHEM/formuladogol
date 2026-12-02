import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const app=fs.readFileSync('research/fdg2027/sl02-release/app.js','utf8');
const data={pre:JSON.parse(fs.readFileSync('dados-br/probabilidades-jogos.json')),games:JSON.parse(fs.readFileSync('jogos.json'))};
const context=vm.createContext({data,state:{sim:{}},pendingGames:()=>data.games.jogos.filter(g=>g.estado==='pre'),cleanSim:()=>{}});
const code=app.slice(app.indexOf('function afFixtureKey('),app.indexOf('function simFill()'))+app.split('\n').find(l=>l.startsWith('function validScore('))+'\n'+app.split('\n').find(l=>l.startsWith('function simFill()'));
vm.runInContext(code,context);
const resolve=(d,g)=>context.resolveAfFixture(d,g),doc=data.pre,all=data.games.jogos;
assert.equal(doc.jogos.length,10);
const map=new Map(doc.jogos.map(x=>[JSON.stringify([x.rodada,x.mandante,x.visitante]),x]));
for(const g of all){const p=resolve(doc,g);assert.equal(p,map.get(JSON.stringify([g.rodada,g.mandante.nome,g.visitante.nome])));assert.ok(p)}
const g=all[0],p=resolve(doc,g);
for(const change of [{rodada:37},{estado:'post'},{concluido:true},{adiado:true},{data_definir:true},{data_iso:'2027-01-01T00:00'},{competicao_chave:'copa-do-brasil'},{mandante:g.visitante,visitante:g.mandante}])assert.equal(resolve(doc,{...g,...change}),null);
for(const d of [{...doc,temporada:2027},{...doc,jogos:[...doc.jogos,p]},{...doc,jogos:[...doc.jogos,{...p,event_id:g.event_id,mandante:'Incorreto'}]},{...doc,jogos:doc.jogos.filter(x=>x!==p)}])assert.equal(resolve(d,g),null);
assert.equal(resolve({...doc,jogos:doc.jogos.map(x=>x===p?{...p,event_id:g.event_id}:x)},g).event_id,g.event_id);
context.state.sim[g.event_id]=[7,null];context.simFill();assert.equal(context.state.sim[g.event_id][0],7);assert.equal(context.state.sim[g.event_id][1],p.placar_modal.visitante);for(const x of all)assert.equal(context.state.sim[x.event_id].length,2);
assert.equal(Object.keys(context.state.sim).length,all.length);
console.log('SC-HF3 JS PASS: 10 frozen forecasts, identity conflicts rejected, manual guesses retained');
