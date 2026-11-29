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
