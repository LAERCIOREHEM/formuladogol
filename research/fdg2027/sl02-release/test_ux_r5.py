"""UX-R5 focused browser regression using the staged public site."""
import asyncio, json, sys, threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from functools import partial
from pathlib import Path
from playwright.async_api import async_playwright
async def run(site):
    museum=json.loads((site/"dados-br/museu-brasileirao.json").read_text())
    assert len([c for c in museum["campeoes"] if c["ano"]==2026 and c["campeao"]=="Flamengo"])==1
    assert next(c for c in museum["contagem_titulos"] if c["clube"]=="Flamengo")["titulos"]==9
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(SimpleHTTPRequestHandler,directory=str(site)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{server.server_port}"
    async with async_playwright() as p:
        b=await p.chromium.launch()
        for width in (320,360,390,430,768,1024,1440):
            for theme in ("dark","light"):
                ctx=await b.new_context(viewport={"width":width,"height":920},service_workers="block")
                await ctx.add_init_script(f"localStorage.setItem('fdg-sl02:theme','{theme}')")
                await ctx.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin+"/") else route.abort())
                page=await ctx.new_page()
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                await page.goto(origin+"/estatisticas.html#stats/prob")
                await page.locator("#fdg-main[aria-busy=false]").wait_for()
                assert await page.get_by_role("tab").all_text_contents()==["Probabilidades","Classificação","Simulador","Desempenho","Jogadores","Acurácia"]
                assert await page.locator(".r1-pulse-top [data-fdg-age]").count()==1
                assert (await page.locator("#sl02-pulse").bounding_box())["height"]<=100
                source=json.loads((site/"dados-br/probabilidades-brasileirao.json").read_text())
                assert await page.locator(".r1-pulse-top [data-fdg-age]").get_attribute("data-fdg-age")==source["calculado_em"]
                await page.get_by_role("tab",name="Simulador",exact=True).click()
                await page.locator(".r5-simulator").wait_for()
                assert await page.locator(".hf-standings tbody tr").count()==20
                if await page.locator("[data-sim]").count():
                    await page.locator("[data-sim]").first.fill("2")
                    assert await page.locator("[data-sim]").first.evaluate("(e)=>document.activeElement===e")
                    await page.locator(".r5-simulator").wait_for()
                    await page.locator("[data-sim]").nth(1).fill("1")
                    assert await page.locator("[data-sim]").nth(1).evaluate("(e)=>document.activeElement===e")
                    await page.get_by_role("heading",name="Classificação hipotética").wait_for()
                    await page.reload()
                    await page.locator(".r5-simulator").wait_for()
                    assert await page.locator("[data-sim]").first.input_value()=="2"
                    await page.get_by_role("button",name="Limpar palpites").click()
                    await page.get_by_role("heading",name="Classificação real").wait_for()
                    await page.get_by_role("button",name="Preencher com AF").click()
                    await page.get_by_role("heading",name="Classificação hipotética").wait_for()
                    await page.get_by_role("button",name="Limpar palpites").click()
                    await page.get_by_role("heading",name="Classificação real").wait_for()
                await page.goto(origin+"/estatisticas.html#more/sim")
                await page.locator(".r5-simulator").wait_for()
                await page.goto(origin+"/estatisticas.html#games/results")
                await page.locator(".ux-match").first.wait_for()
                expected=json.loads((site/"resultados.json").read_text())["atualizado_em"]
                assert await page.locator("#sl02-freshness [data-fdg-age]").get_attribute("data-fdg-age")==expected
                await page.goto(origin+"/estatisticas.html#more")
                await page.locator(".r5-more-group").first.wait_for()
                assert await page.locator('a[href="/copa2026/"]').count()==1
                assert not await page.get_by_text("Simulador local").count()
                assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                await page.goto(origin+"/estatisticas.html#more/museum")
                await page.locator(".r5-champion").wait_for()
                assert not errors,errors
                await ctx.close()
        await b.close()
    server.shutdown()
    print("UX-R5 PASS: fourteen viewport/theme combinations; simulator, persistence, aliases, relative time, Copa and museum")
if __name__=="__main__":asyncio.run(run(Path(sys.argv[1]).resolve()))
