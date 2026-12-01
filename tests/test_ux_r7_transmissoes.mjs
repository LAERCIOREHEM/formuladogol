import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const app=fs.readFileSync('research/fdg2027/sl02-release/app.js','utf8');
const start=app.indexOf('const r7Channels='),end=app.indexOf('function r7Watch(');
assert(start>=0&&end>start);
const slug=v=>String(v??'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase().replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
const ctx=vm.createContext({slug,URL});vm.runInContext(app.slice(start,end)+';globalThis.broadcast=r7Broadcast;globalThis.link=r7OfficialLink;',ctx);
const games=JSON.parse(fs.readFileSync('jogos.json')).jogos,tv=JSON.parse(fs.readFileSync('dados-br/transmissoes-tv.json')),manual=JSON.parse(fs.readFileSync('transmissoes.json'));
for(const g of games){const c=ctx.broadcast(g,tv,manual);assert.equal(c.length,new Set(c.map(x=>x.channel)).size);if(g.rodada===37)assert(c.length>0,JSON.stringify(g));}
const g=games.find(g=>g.event_id==='401841332');
if(g){assert(ctx.broadcast(g,tv,manual).some(x=>x.channel==='Premiere'));assert(ctx.broadcast({...g,data_iso:'2026-12-30T16:00'},tv,manual).length===0);}
assert.equal(ctx.link('https://youtube.com.evil.test/watch?v=TtchwqtN58k','GE TV'),'');
assert.equal(ctx.link('javascript:alert(1)','GE TV'),'');
assert.equal(ctx.link('https://www.youtube.com/watch?v=TtchwqtN58k','GE TV'),'https://www.youtube.com/watch?v=TtchwqtN58k');
console.log('R7 verified source, exact fixture matching, link allowlist and unknown fallback PASS');

// R38: exact identity reconciles only the ten known CBF/ESPN aliases.
const aliases={"cbf-2026-371":"401841341","cbf-2026-372":"401841342","cbf-2026-373":"401841346","cbf-2026-374":"401841343","cbf-2026-375":"401841344","cbf-2026-376":"401841340","cbf-2026-377":"401841347","cbf-2026-378":"401841338","cbf-2026-379":"401841339","cbf-2026-380":"401841345"};
const r38Expected={"cbf-2026-371":["Premiere"],"cbf-2026-372":["Prime Video"],"cbf-2026-373":["GE TV","Premiere","Globo"],"cbf-2026-374":["Premiere"],"cbf-2026-375":["Premiere"],"cbf-2026-376":["Premiere","SporTV"],"cbf-2026-377":["Premiere"],"cbf-2026-378":["CazéTV","Premiere","Record"],"cbf-2026-379":["Premiere"],"cbf-2026-380":["Premiere"]};
const official=JSON.parse(fs.readFileSync('dados-br/ajustes-calendario.json')).ajustes.filter(x=>x.rodada===38);
const calendar=JSON.parse(fs.readFileSync('dados-br/calendario-completo.json')).jogos.filter(x=>x.rodada===38);
assert.equal(official.length,10);assert.equal(calendar.length,10);assert.equal(new Set(Object.values(aliases)).size,10);
const name=x=>x?.nome||x;
for(const f of official){
 const ref=f.event_id,expected=r38Expected[ref],numeric=aliases[ref];
 assert(expected&&numeric);
 const actual=calendar.find(x=>slug(name(x.mandante))===slug(f.mandante)&&slug(name(x.visitante))===slug(f.visitante));
 assert(actual&&[ref,numeric].includes(String(actual.event_id)),JSON.stringify({f,actual}));
 const current=games.find(x=>x.rodada===38&&slug(name(x.mandante))===slug(f.mandante)&&slug(name(x.visitante))===slug(f.visitante));
 if(current)assert([ref,numeric].includes(String(current.event_id)));
 const g=current||{event_id:numeric,rodada:38,mandante:{nome:f.mandante},visitante:{nome:f.visitante},data_iso:f.data_iso};
 for(const id of [ref,numeric]){
   const fixture={...g,event_id:id};
   const channels=Array.from(ctx.broadcast(fixture,tv,manual),x=>x.channel).sort();
   assert.deepEqual(channels,expected.slice().sort(),id);
   assert.equal(ctx.broadcast({...fixture,data_iso:'2026-12-03T21:30'},tv,manual).length,0);
   assert.equal(ctx.broadcast({...fixture,mandante:{nome:'Clube incorreto'}},tv,manual).length,0);
   assert.equal(ctx.broadcast({...fixture,event_id:'unmapped-id'},tv,manual).length,0);
   const tampered={transmissoes:manual.transmissoes.map(x=>x.event_id===ref?{...x,fonte_url:'https://evil.example/grade'}:x)};
   assert.equal(ctx.broadcast(fixture,{jogos:{}},tampered).length,0);
   if(ref==='cbf-2026-372')assert.equal(ctx.broadcast(fixture,tv,manual).find(x=>x.channel==='Prime Video').link,'https://www.primevideo.com/-/pt/detail/0ML6TW8BHXTXKOKL8Q2FT75LHS');
   if(ref==='cbf-2026-378')assert.equal(ctx.broadcast(fixture,tv,manual).find(x=>x.channel==='CazéTV').link,'https://www.youtube.com/watch?v=djYK6lMheNs');
 }
}
console.log('R38 exact editorial grades PASS: ten reconciled fixtures, both documented IDs, exact names/time/source and direct links');
