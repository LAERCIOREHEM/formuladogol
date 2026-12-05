"""Actual SL02 browser lifecycle, real shared engine, deterministic provider transport.
No provider traffic in this test. Fixtures are never committed to sporting data.
"""
import asyncio,copy,hashlib,json,sys,threading
from datetime import datetime,timedelta
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from zoneinfo import ZoneInfo
from playwright.async_api import async_playwright,expect
from abrir_previa import Handler,CSP
# Test-only CSP: these exact URLs are intercepted by Playwright; all other
# external requests are aborted. Distributed offline preview remains sealed.
from http.server import SimpleHTTPRequestHandler
class LiveFixtureHandler(Handler):
    def end_headers(self):
        self.send_header('X-Robots-Tag','noindex, nofollow')
        self.send_header('Content-Security-Policy',CSP.replace("connect-src 'self'", "connect-src 'self' https://push.formuladogol.com.br https://site.api.espn.com"))
        self.send_header('Cache-Control','no-store')
        SimpleHTTPRequestHandler.end_headers(self)
TZ=ZoneInfo("America/Sao_Paulo")
def digest(b):return hashlib.sha256(b).hexdigest()
def encode(x):return json.dumps(x,ensure_ascii=False,separators=(",",":")).encode()
async def run(site,out):
    out.mkdir(parents=True,exist_ok=True)
    load=lambda k:json.loads((site/k).read_text())
    table=load("tabela.json");results=load("resultados.json");games=load("jogos.json")
    prob=load("dados-br/probabilidades-brasileirao.json");leaders=load("dados-br/lideres-jogadores.json")
    manifest=load("dados-br/fdg-data-pulse.json");core=load("dados-br/af-core-manifest.json")
    eligible=[g for g in games["jogos"] if g["estado"]=="pre" and not g.get("adiado") and not g.get("data_definir")]
    if not eligible:
        # Closed-season regression uses the actual frozen archive, not a
        # fabricated 381st fixture. The full original live lifecycle below
        # remains mandatory whenever a genuine upcoming match exists.
        assert len(results["resultados"])==380 and not games["jogos"]
        assert core["forecast_state"]=="FROZEN" and core["forecast_concluded"]==370 and core["forecast_remaining"]==10
        assert len(table["tabela"])==20 and all(x["jogos"]==38 for x in table["tabela"])
        server=ThreadingHTTPServer(("127.0.0.1",0),partial(LiveFixtureHandler,directory=str(site)))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        origin=f"http://127.0.0.1:{server.server_port}"
        try:
            async with async_playwright() as p:
                browser=await p.chromium.launch()
                for width,theme in [(390,"dark"),(1440,"light")]:
                    ctx=await browser.new_context(viewport={"width":width,"height":900},service_workers="block")
                    await ctx.add_init_script(f"localStorage.setItem('fdg-sl02:theme','{theme}')")
                    requests=[];errors=[]
                    async def local(r):
                        if r.request.url.startswith(origin+"/"):await r.continue_()
                        else:
                            if "/v1/live/state" in r.request.url or "/v1/live/summary" in r.request.url:requests.append(r.request.url)
                            await r.abort()
                    await ctx.route("**/*",local)
                    page=await ctx.new_page();page.on("pageerror",lambda e:errors.append(str(e)))
                    await page.goto(origin+"/estatisticas.html#stats/table")
                    await expect(page.locator("#fdg-main")).to_have_attribute("aria-busy","false",timeout=30000)
                    expected={x["time"]:(x["pontos"],x["jogos"],x["gp"]) for x in table["tabela"]}
                    async def check_table():
                        actual=await page.locator(".hf-standings tr[data-club]").evaluate_all("""rows=>Object.fromEntries(rows.map(r=>[r.dataset.club,['pontos','jogos','gp'].map(k=>Number(r.querySelector('[data-field='+k+']').textContent))]))""")
                        assert {k:tuple(v) for k,v in actual.items()}==expected
                    await check_table()
                    await expect(page.locator("#fdg-main")).to_have_attribute("data-live-window","idle",timeout=35000)
                    await page.screenshot(path=str(out/f"{width}-{theme}-closed-table.png"))
                    await page.get_by_role("tab",name="Jogadores",exact=True).click()
                    await expect(page.locator("#fdg-main")).to_have_attribute("aria-busy","false")
                    for mode,field in (("Artilharia","gols"),("Assistências","assistencias")):
                        await page.get_by_role("button",name=mode,exact=True).click()
                        await expect(page.locator("#fdg-main")).to_have_attribute("aria-busy","false")
                        first=leaders["artilharia" if field=="gols" else "assistencias"][0]
                        row=page.locator(".ux-player-table tbody tr").filter(has=page.get_by_text(first["nome"],exact=True))
                        await expect(row.locator(".ux-player-primary").first).to_have_text(str(first[field]))
                    await page.get_by_role("tab",name="Classificação",exact=True).click()
                    await expect(page.locator("#fdg-main")).to_have_attribute("aria-busy","false")
                    await check_table()
                    assert not requests and not errors and not await page.locator('[data-live-phase="POST_PENDING"]').count(),(requests,errors)
                    await ctx.close()
                await browser.close()
        finally:
            server.shutdown();server.server_close()
        print("LIVE-R2 CLOSED SEASON PASS: 380 real FINALs, no new live fixture, frozen forecast and ranking preserved")
        return
    g=eligible[0];eid=str(g["event_id"]);home=g["mandante"]["nome"];away=g["visitante"]["nome"]
    kickoff=datetime.fromisoformat(g["data_iso"]);kickoff=kickoff.replace(tzinfo=TZ) if kickoff.tzinfo is None else kickoff.astimezone(TZ)
    original=next(x for x in table["tabela"] if x["time"]==home);basepts=original["pontos"];basej=original["jogos"];basegp=original["gp"]
    scorer=next(x["nome"] for x in leaders["artilharia"] if x["time"]==home)
    assist=next(x["nome"] for x in leaders["assistencias"] if x["time"]==home)
    bg=next(x["gols"] for x in leaders["artilharia"] if x["time"]==home and x["nome"]==scorer)
    ba=next(x["assistencias"] for x in leaders["assistencias"] if x["time"]==home and x["nome"]==assist)
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(LiveFixtureHandler,directory=str(site)));threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{server.server_port}"
    try:
      async with async_playwright() as p:
        browser=await p.chromium.launch()
        for width,theme in [(390,"dark"),(1440,"light")]:
          phase={"state":"in","h":0,"a":0,"facts":True,"failed":False};override={};errors=[];counts={"state":0,"summary":0}
          ctx=await browser.new_context(viewport={"width":width,"height":900},service_workers="block")
          await ctx.add_init_script(f"localStorage.setItem('fdg-sl02:theme','{theme}')")
          page=await ctx.new_page();virtual_now=kickoff+timedelta(minutes=10);await page.clock.set_fixed_time(virtual_now)
          page.on("pageerror",lambda e:errors.append(str(e)))
          page.on('console',lambda msg:print('BROWSER CSP',msg.text,flush=True) if 'Content Security Policy' in msg.text and 'connect-src' in msg.text else None)
          def scoreboard():
            status={"displayClock":"25'","period":1,"type":{"state":phase["state"],"completed":phase["state"]=="post","shortDetail":"Final" if phase["state"]=="post" else "25'","description":"Final" if phase["state"]=="post" else "Em andamento"}}
            return {"events":[{"id":eid,"date":kickoff.isoformat(),"competitions":[{"id":eid,"date":kickoff.isoformat(),"status":status,"competitors":[{"homeAway":"home","score":str(phase["h"]),"team":{"id":"fixture-home","displayName":home}},{"homeAway":"away","score":str(phase["a"]),"team":{"id":"fixture-away","displayName":away}}]}]}]}
          async def route(r):
            u=urlsplit(r.request.url);k=u.path.lstrip("/")
            if u.netloc==urlsplit(origin).netloc:
              if k in override:await r.fulfill(status=200,body=override[k],content_type="application/json")
              else:await r.continue_()
            elif u.hostname=="push.formuladogol.com.br" and u.path=="/v1/live/state":
              counts["state"]+=1
              if phase["failed"]:await r.fulfill(status=503,body="fixture unavailable")
              else:await r.fulfill(json={"ok":True,"source":"fixture","data":scoreboard()},headers={"Access-Control-Allow-Origin":"*"})
            elif u.hostname=="push.formuladogol.com.br" and u.path=="/v1/live/summary":
              counts["summary"]+=1
              if not phase["facts"]:await r.fulfill(status=503,body="fixture delayed");return
              hs,as_=phase["h"],phase["a"];events=[]
              if hs:events.append({"minute":"25'","team":home,"side":"home","scorer":scorer,"assists":[assist],"ownGoal":False,"scoreAfter":{"home":1,"away":0}})
              if as_:events.append({"minute":"35'","team":away,"side":"away","scorer":"Fixture visitante","assists":[],"ownGoal":False,"scoreAfter":{"home":hs,"away":1}})
              facts={"contractVersion":3,"eventId":eid,"goals":events,"appearances":[{"name":scorer,"team":home},{"name":assist,"team":home}],"integrity":{"expectedHome":hs,"expectedAway":as_,"expectedGoals":hs+as_,"mathematicallyValid":True,"scoreComplete":True}}
              await r.fulfill(json={"ok":True,"factsContractVersion":3,"facts":facts},headers={"Access-Control-Allow-Origin":"*"})
            else:await r.abort()
          await ctx.route("**/*",route)
          async def step(ms=11000):
            # Real browser timers/HTTP IO; Playwright virtual run_for previously advanced
            # AbortController deadlines before the intercepted HTTP response was serviced.
            nonlocal virtual_now
            virtual_now+=timedelta(milliseconds=ms)
            await page.clock.set_fixed_time(virtual_now)
            await asyncio.sleep(ms/1000)
          async def check_club_bounds():
            for w in (320,360,390,430,768,1440):
              await page.set_viewport_size({'width':w,'height':900})
              bad=await page.locator('.hf-standings tbody tr[data-club], .hf-matrix tbody tr[data-prob-club], .r1-compact tbody tr[data-prob-club]').evaluate_all('''rows=>rows.flatMap(r=>{const cell=r.cells[0],button=cell.querySelector('.hf-club-button'),name=button?.querySelector('.team>span:last-child');if(!name)return [];const range=document.createRange();range.selectNodeContents(name);const a=range.getBoundingClientRect(),c=cell.getBoundingClientRect(),b=button.getBoundingClientRect();return a.right>c.right+1||a.left<c.left-1||a.bottom>c.bottom+1||b.right>c.right+1?[{club:r.dataset.club||r.dataset.probClub,text:a.toJSON(),cell:c.toJSON()}]:[]})''')
              assert not bad,(w,theme,bad)
            await page.set_viewport_size({'width':width,'height':900})
          async def tablepts(points,gp):
            row=page.locator(".hf-standings tr[data-club="+json.dumps(home,ensure_ascii=False)+"]")
            await expect(row).to_have_count(1,timeout=15000)
            await expect(row.locator('[data-field="pontos"]')).to_have_text(str(points),timeout=15000)
            await expect(row.locator('[data-field="gp"]')).to_have_text(str(gp))
            await expect(row.locator('[data-field="jogos"]')).to_have_text(str(basej+1))
          async def rankvalue(name,value):
            row=page.locator(".ux-player-table tbody tr").filter(has=page.get_by_text(name,exact=True))
            await expect(row.locator(".ux-player-primary")).to_have_text(str(value),timeout=15000)
          print("LIVE-R2 fixture",width,theme,eid,home,away,flush=True)
          await page.goto(origin+"/estatisticas.html#stats/table")
          await expect(page.locator("#fdg-main")).to_have_attribute("aria-busy","false",timeout=30000)
          await check_club_bounds()
          await page.screenshot(path=str(out/f'{width}-{theme}-initial-table.png'))
          await step(11000)
          print('LIVE-R2 first tick',counts,await page.locator('#fdg-main').evaluate('(e)=>({...e.dataset})'),errors,flush=True)
          assert counts["state"]>0,"Shared live endpoint was not requested"
          await expect(page.locator('#fdg-main')).to_have_attribute('data-live-transport','worker')
          await tablepts(basepts+1,basegp)
          print("LIVE-R2 kickoff projected",width,theme,counts,flush=True)
          phase["h"]=1;await step();await tablepts(basepts+3,basegp+1)
          await check_club_bounds()
          await page.screenshot(path=str(out/f"{width}-{theme}-goal-table.png"))
          phase["a"]=1;await step();await tablepts(basepts+1,basegp+1)
          phase["a"]=0;await step();await tablepts(basepts+3,basegp+1) # VAR
          await page.get_by_role("tab",name="Probabilidades").click()
          await expect(page.locator("#fdg-main")).to_have_attribute("aria-busy","false")
          pr=page.locator("tr[data-prob-club="+json.dumps(home,ensure_ascii=False)+"]")
          await expect(pr).to_have_count(1)
          await expect(pr.locator(".hf-points")).to_have_text(str(basepts+3))
          before=await pr.locator("[data-indicator]").first.get_attribute("data-source")
          phase["h"]=0;await step();await expect(pr.locator(".hf-points")).to_have_text(str(basepts+1))
          assert before is not None and before==await pr.locator("[data-indicator]").first.get_attribute("data-source")
          phase["h"]=1;await step();await expect(pr.locator(".hf-points")).to_have_text(str(basepts+3))
          await check_club_bounds()
          await page.screenshot(path=str(out/f"{width}-{theme}-prob.png"))
          await page.get_by_role("tab",name="Jogadores").click()
          await expect(page.locator("#fdg-main")).to_have_attribute("aria-busy","false")
          await page.get_by_role("button",name="Artilharia",exact=True).click()
          await step();await rankvalue(scorer,bg+1)
          await page.get_by_role("button",name="Assistências",exact=True).click()
          await step();await rankvalue(assist,ba+1)
          await page.screenshot(path=str(out/f"{width}-{theme}-assist.png"))
          phase["h"]=0;await step();await rankvalue(assist,ba)
          phase["h"]=1;phase["facts"]=False;await step();await rankvalue(assist,ba)
          phase["facts"]=True;await step();await rankvalue(assist,ba+1)
          phase["state"]="post";virtual_now=kickoff+timedelta(minutes=110);await page.clock.set_fixed_time(virtual_now);await step()
          await rankvalue(assist,ba+1)
          await page.get_by_role("tab",name="Classificação").click()
          await expect(page.locator("#fdg-main")).to_have_attribute("aria-busy","false");await step()
          await tablepts(basepts+3,basegp+1)
          await expect(page.locator('[data-live-phase="POST_PENDING"]').first).to_be_visible()
          # Publish a coherent synthetic FINAL fixture through actual HTTP manifests.
          nt=copy.deepcopy(table);nr=copy.deepcopy(results);ng=copy.deepcopy(games);np=copy.deepcopy(prob);nl=copy.deepcopy(leaders)
          final={**g,"estado":"post","concluido":True,"placar_mandante":1,"placar_visitante":0,"finalizado_em":(kickoff+timedelta(minutes=105)).isoformat()}
          nr["resultados"].append(final);nr["total_resultados"]=len(nr["resultados"]);ng["jogos"]=[x for x in ng["jogos"] if str(x["event_id"])!=eid];ng["total_jogos"]=len(ng["jogos"])
          projected=await page.evaluate("(args)=>BRClassificacaoLive.projectStandings({table:args.table,results:args.results,liveMap:{fixture:{eventId:args.id,estado:'in',mandante:args.home,visitante:args.away,placarMandante:1,placarVisitante:0}}}).tabela",{"table":table["tabela"],"results":results["resultados"],"id":eid,"home":home,"away":away})
          nt["tabela"]=projected
          for c in np["clubes"]:
            t=next(t for t in projected if t["time"]==c["clube"]);c.update(posicao_atual=t["pos"],pontos_atuais=t["pontos"],jogos_atuais=t["jogos"])
          n=len(nr["resultados"]);np["base_corrente"].update(partidas_concluidas=n,partidas_restantes=380-n);np["calculado_em"]=(kickoff+timedelta(minutes=108)).isoformat();np["hash_entrada"]="b"*64
          for kind,name,field in [("artilharia",scorer,"gols"),("assistencias",assist,"assistencias")]:
            x=next(x for x in nl[kind] if x["nome"]==name and x["time"]==home);x[field]+=1;nl["completude"][kind]["jogos_lidos"]=n
          audit=load("dados-br/auditoria-probabilidades.json");audit["hash_entrada"]="b"*64;audit["integridade"]["partidas_2026_concluidas"]=n
          nc={**core,"revision":"c"*64,"hash_entrada":"b"*64,"calculado_em":np["calculado_em"],"concluidos":n,"restantes":380-n}
          nm=copy.deepcopy(manifest);nm["revision"]="d"*64
          for k,v in {"tabela.json":nt,"resultados.json":nr,"jogos.json":ng,"dados-br/probabilidades-brasileirao.json":np,"dados-br/auditoria-probabilidades.json":audit,"dados-br/lideres-jogadores.json":nl}.items():
            raw=encode(v);override[k]=raw
            if k in nm["files"]:nm["files"][k].update(sha256=digest(raw),bytes=len(raw))
          override["dados-br/fdg-data-pulse.json"]=encode(nm);override["dados-br/af-core-manifest.json"]=encode(nc)
          await step(65000);await tablepts(basepts+3,basegp+1)
          await expect(page.locator('[data-live-phase="POST_PENDING"]')).to_have_count(0,timeout=15000)
          await page.get_by_role("tab",name="Jogadores").click();await expect(page.locator("#fdg-main")).to_have_attribute("aria-busy","false")
          await page.get_by_role("button",name="Assistências",exact=True).click();await step();await rankvalue(assist,ba+1)
          await page.screenshot(path=str(out/f"{width}-{theme}-final.png"))
          assert counts["state"]>3 and counts["summary"]>1 and not errors,(counts,errors)
          print("LIVE-R2 browser PASS",width,theme,counts,flush=True);await ctx.close()
        await browser.close()
    finally:server.shutdown()
if __name__=="__main__":asyncio.run(run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve()))
