/* Offline UI projection. No network, providers, engines, or production writes. */
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
const read = p => JSON.parse(fs.readFileSync(p,'utf8'));
const source = fs.readFileSync('research/fdg2027/sl02-release/preseason-2027.js','utf8');
const root=process.argv[2];
assert(root,'pass staged public site root');
const manifest=read(root+'/temporadas/2027/manifest.json');
const fixtures=read('research/fdg2027/sl02-release/fixtures-2027.json');
const listeners={},storage=new Map();const sandbox={window:{},document:{addEventListener(k,fn){(listeners[k]??=[]).push(fn)}},localStorage:{getItem(k){return storage.get(k)||null},setItem(k,v){storage.set(k,v)}},location:{hash:''},URL,Intl,Date};
vm.runInNewContext(source,sandbox);
const api=sandbox.window.FDG2027;
const d={manifest,fixtures,division:'A'};
const clubs=manifest.divisions.A.clubes;
const g=fixtures.jogos[0];
const envelope={schema:1,temporada:2027,divisao:'A',status:'published',revision:'FIXTURE-TEST-ONLY',atualizado_em:'2027-01-28T00:00:00Z',fixtures:[{...g,estado:'post',event_id:'999991234',data_iso:'2027-01-27T21:30:00-03:00',placar_mandante:3,placar_visitante:1,publico:12345,renda:45678,transmissoes:[{nome:'Canal teste',url:'https://example.invalid/'}],gols:[{jogador:'Atleta teste',minuto:21}],melhores_momentos:'https://example.invalid/video',estatisticas:{Finalizações:13},escalacoes:[{nome:'Atleta teste',posicao:'ATA'}]}],standings:{geral:clubs.map((c,i)=>({club_id:c.id,pontos:i===0?3:0,jogos:i===0?1:0}))},probabilities:{status:'certified',temporada:2027,divisao:'A',rows:[{club_id:g.mandante,campeao:13.5,faixa:'1–4'}]},performance:{status:'certified',temporada:2027,divisao:'A',rows:[{club_id:g.mandante,indice:78.9,af_squad:73}]},players:{status:'certified',temporada:2027,divisao:'A',rows:[{club_id:g.mandante,nome:'Atleta teste',gols:2,minutos:90,rankings:{artilharia:1}},{club_id:g.visitante,nome:'Sem nota',gols:null,af_player:null}]},accuracy:{status:'certified',temporada:2027,divisao:'A',avaliadas:1,ved_pct:100},rosters:[{club_id:g.mandante,nome:'Atleta teste',numero:9,posicao:'ATA'}]};
const home=clubs.find(c=>c.id===g.mandante),away=clubs.find(c=>c.id===g.visitante);
envelope.pregame={status:'certified',temporada:2027,divisao:'A',rows:[{ref_cbf:g.ref_cbf,event_id:'999991234',calculado_em:'2027-01-26T21:00:00Z',mandante:46,empate:30,visitante:24}]};
envelope.competition={temporada:2027,divisao:'A',jogos:[{event_id:'999991234',mandante:home.nome,visitante:away.nome,placar_mandante:3,placar_visitante:1}]};
d.snapshot=api.snapshot(envelope,d);assert(d.snapshot);assert(d.snapshot.competition);
assert.equal(api.championshipGame(d,'999991234'),g.ref_cbf);
const html=(section,sub,extra)=>api.render(d,section,sub,extra);
assert.match(html('games','results'),/3 × 1/);
assert.match(html('games','results'),/Atleta teste/);
assert.match(html('games','results'),/Canal teste/);
assert.match(html('games','fixture',g.ref_cbf),/Finalizações/);
assert.match(html('games','fixture',g.ref_cbf),/46%/);
assert.match(html('games','fixture',g.ref_cbf),/12\.345/);
assert.match(html('stats','table'),/Classificação publicada/);
assert.match(html('stats','prob'),/13,5%/);
assert.match(html('stats','performance'),/78,9/);
assert.match(html('stats','players'),/Atleta teste/);
assert.doesNotMatch(html('stats','players'),/Sem nota/);
assert.match(html('stats','accuracy'),/100%/);
assert.match(html('clubs',g.mandante),/Atleta teste/);
for (const k of ['pre','in','postponed']){
 const copy=structuredClone(envelope);copy.fixtures[0].estado=k;
 if(k!=='in'){copy.fixtures[0].placar_mandante=null;copy.fixtures[0].placar_visitante=null;}
 d.snapshot=api.snapshot(copy,d);assert(d.snapshot,k);assert(!d.snapshot.competition);
 const card=html('games','fixture',g.ref_cbf);
 assert.match(card,k==='pre'?/Programado/:k==='in'?/Ao vivo/:/Adiado/);
}
for(const invalid of [{temporada:2026},{divisao:'B'},{status:'draft'},{schema:2},{fixtures:[{...envelope.fixtures[0],data_iso:'2026-12-02T21:30:00Z'}]},{fixtures:[{...envelope.fixtures[0],mandante:g.visitante,visitante:g.mandante}]},{fixtures:[envelope.fixtures[0],envelope.fixtures[0]]}]){
 assert.equal(api.snapshot({...envelope,...invalid},d),null,JSON.stringify(invalid));
}
const cross=structuredClone(envelope);cross.players.temporada=2026;
assert.equal(api.snapshot(cross,d).players.length,0);
const late=structuredClone(envelope);late.pregame.rows[0].calculado_em='2027-02-01T01:00:00Z';assert.equal(api.snapshot(late,d).fixtures[0].prevision,null);
const badComp=structuredClone(envelope);badComp.competition.jogos[0].placar_mandante=77;
assert.equal(api.snapshot(badComp,d).competition,null);
// The future simulator is opt-in, A only, with full operational identity and factual base.
const full=structuredClone(envelope);full.simulation={status:'certified',temporada:2027,divisao:'A',ruleset:'existing-hf2-br-a'};
full.fixtures=fixtures.jogos.map((g,i)=>({...g,event_id:String(999990000+i),estado:'pre',data_iso:'2027-01-27T21:00:00-03:00'}));
full.standings.geral=clubs.map(c=>({club_id:c.id,jogos:0,pontos:0}));
assert(!api.snapshot(full,d).simulationApproved,'No manifest authorization');
const authorized={...d,manifest:structuredClone(manifest),simulate:()=>{throw Error('No scenario may be executed in this readiness fixture')}};
authorized.manifest.divisions.A.simulator_ruleset='existing-hf2-br-a';
authorized.snapshot=api.snapshot(full,authorized);assert(authorized.snapshot.simulationApproved);
assert.match(api.render(authorized,'stats','sim'),/Cenários locais/);
assert(!api.snapshot({...full,fixtures:full.fixtures.slice(1)},authorized).simulationApproved,'Missing fixture must close gate');
assert(!api.snapshot({...full,simulation:{...full.simulation,temporada:2026}},authorized).simulationApproved,'Wrong season');
// Drive the gated controls with a stub of the existing renderer callback (no real simulation).
const first=full.fixtures[0];full.pregame={status:'certified',temporada:2027,divisao:'A',rows:[{ref_cbf:first.ref_cbf,event_id:first.event_id,calculado_em:'2027-01-26T21:00:00Z',mandante:46,empate:30,visitante:24,placar_modal:{mandante:2,visitante:1}}]};
let calls=0;authorized.simulate=(ctx,picks)=>{calls++;assert.equal(ctx.games.jogos.length,380);assert.deepEqual(Array.from(picks[first.event_id]),[4,1]);return ctx.table.tabela};authorized.snapshot=api.snapshot(full,authorized);
api.install(()=>api.render(authorized,'stats','sim'));
api.render(authorized,'stats','sim');
for(const fn of listeners.change)fn({target:{dataset:{psSim:first.event_id,side:'0'},value:'4'}});
assert.equal(calls,0,'incomplete score must not call existing engine');
for(const fn of listeners.click)fn({target:{closest:()=>({dataset:{psAction:'simFill'}})}});
assert.equal(calls,1,'only confirmed complete input reaches callback');
assert.deepEqual(JSON.parse(storage.get('fdg-sl02:sim:2027:A'))[first.event_id],[4,1]);
for(const fn of listeners.click)fn({target:{closest:()=>({dataset:{psAction:'simReset'}})}});
assert.deepEqual(JSON.parse(storage.get('fdg-sl02:sim:2027:A')),{});assert(!storage.has('fdg-sl02:sim:2026'));

d.division='B';d.snapshot=api.snapshot(envelope,d);assert.equal(d.snapshot,null);
assert.doesNotMatch(html('stats','players'),/Atleta teste/);
assert.doesNotMatch(html('games','results'),/3 × 1/);
assert.doesNotMatch(html('stats','prob'),/13,5%/);
// Exercise exact native scope predicate independently of the live refresh engine.
const live=fs.readFileSync('js/br-aovivo.js','utf8');
const scope=live.slice(live.indexOf('  const DEFAULT_LEAGUE'),live.indexOf('  const LEAGUE_META'));
for(const [q,expected] of [['?serie=A',[true,false,false,true]],['?serie=B',[false,true,false,true]],['?serie=B&competicoes=todas',[true,true,false,true]],['?serie=A&temporada=2026',[false,false,true,true]]]){
 const ctx={window:{location:{search:q}},Date,URLSearchParams,Intl};vm.runInNewContext(scope+'; window.visibleInSeason=visibleInSeason;',ctx);
 const games=[['bra.1','2027-01-27'],['bra.2','2027-03-20'],['bra.1','2026-12-02'],['conmebol.libertadores','2027-03-20']].map(([espnLeague,date])=>({espnLeague,date:new Date(date+'T21:00:00Z')}));
 assert.deepEqual(games.map(ctx.window.visibleInSeason),expected);
}
console.log('FDG 2027 UI SNAPSHOT PASS: isolated A/B, PRE/IN/FINAL/postponed, publication states, standings, probability, player, club, attendance, revenue, TV/video, matching IDs, native live scope; no network');
