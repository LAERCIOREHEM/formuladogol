"""UX-R8: real assembled candidate, no external sporting calls."""
import asyncio,json,sys,threading
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer
from playwright.async_api import async_playwright
from abrir_previa import Handler
from public_browser import assert_r8_season_link,assert_r9_season_state,assert_r9_crests

async def run(site):
    rank=json.loads((site/"dados-br/ranking-desempenho.json").read_text())["ranking"]
    by={r["time"]:r for r in rank}
    p=json.loads((site/"dados-br/probabilidades-brasileirao.json").read_text())
    safe={c["clube"] for c in p["clubes"] if c["probabilidades_detalhes"]["rebaixamento"]["impossivel_estruturalmente"]}
    down={c["clube"] for c in p["clubes"] if c["probabilidades_detalhes"]["rebaixamento"]["certeza_estrutural"]}
    assert len(safe)<=16 and len(down)<=4
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(site)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{server.server_port}"
    try:
        async with async_playwright() as pw:
            browser=await pw.chromium.launch()
            for width in (320,390,768,1440):
                for theme in ("dark","light"):
                    ctx=await browser.new_context(viewport={"width":width,"height":900},service_workers="block")
                    await ctx.add_init_script(f"localStorage.setItem('fdg-sl02:theme','{theme}')")
                    async def local(route):
                        if route.request.url.startswith(origin+"/"): await route.continue_()
                        else: await route.abort()
                    await ctx.route("**/*",local)
                    page=await ctx.new_page()
                    errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    await page.goto(origin+"/estatisticas.html#stats/performance")
                    await page.get_by_role("button",name="Comparar clubes",exact=True).click(timeout=30000)
                    await page.locator(".r8-compare-card").first.wait_for()
                    await assert_r8_season_link(page)
                    assert await page.locator(".r8-compare-card").count()==2
                    await page.locator("select[data-change=r8Compare3]").select_option(rank[2]["time"])
                    await page.locator(".r8-compare-card").nth(2).wait_for()
                    for card in await page.locator(".r8-compare-card").all():
                        n=await card.get_attribute("data-r8-club")
                        for m in await card.locator("[data-r8-metric]").all():
                            key=await m.get_attribute("data-r8-metric")
                            assert float(await m.locator("[data-rating]").get_attribute("data-rating"))==by[n][key]
                    assert await page.locator(".r8-history svg").count()==1
                    assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    await page.get_by_role("button",name="Fechar comparação").click()
                    await page.get_by_role("button",name="Comparar clubes",exact=True).wait_for()
                    await page.get_by_role("link",name="2027 · Clubes confirmados",exact=True).click()
                    await page.locator("[data-r8-division=B]").wait_for()
                    await assert_r9_crests(page,page.locator("[data-r8-division=B]"))
                    assert await page.locator("[data-r8-member]").count()==16+len(down)
                    assert await page.locator(".r8-pending").count()==4-len(down)
                    assert down.issubset(set(await page.locator("[data-r8-member]").evaluate_all("es=>es.map(e=>e.dataset.r8Member)")))
                    assert await page.get_by_role("tab").count()==1
                    await page.get_by_role("button",name="Série A · 2027",exact=True).click()
                    await page.locator("[data-r8-division=A]").wait_for()
                    await assert_r9_crests(page,page.locator("[data-r8-division=A]"))
                    assert await page.locator("[data-r8-member]").count()==4+len(safe)
                    assert await page.locator(".r8-pending").count()==16-len(safe)
                    assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    await page.get_by_role("button",name="Alternar tema").click()
                    await assert_r9_season_state(page,"2027")
                    await page.reload()
                    await page.locator("[data-r8-division=A]").wait_for()
                    await assert_r9_crests(page,page.locator("[data-r8-division=A]"))
                    await page.get_by_role("link",name="2026 · Vigente",exact=True).click()
                    await page.locator("tbody tr[data-club]").first.wait_for()
                    assert await page.locator("tbody tr[data-club]").count()==20
                    await assert_r9_season_state(page,"2026")
                    assert not errors,errors
                    await ctx.close()
            await browser.close()
    finally: server.shutdown()
    print("UX-R8 PASS: 8 viewport/theme combinations, AF-Score exact data, both preliminary divisions, route reload and 2026 recovery")
if __name__=="__main__": asyncio.run(run(Path(sys.argv[1])))
