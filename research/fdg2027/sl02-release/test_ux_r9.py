"""Same R9 public assertions on the assembled candidate, no external calls."""
import asyncio,json,sys,threading
from pathlib import Path
from functools import partial
from http.server import ThreadingHTTPServer
from playwright.async_api import async_playwright
from abrir_previa import Handler
from public_browser import assert_r9_thresholds,assert_r9_team_needs
async def run(site,out):
    out.mkdir(parents=True,exist_ok=True)
    p=json.loads((site/"dados-br/probabilidades-brasileirao.json").read_text())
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
                    await page.goto(origin+"/estatisticas.html#stats/prob")
                    await page.locator("#fdg-main[aria-busy=false]").wait_for()
                    h=await assert_r9_thresholds(page,p,out,f"{width}-{theme}")
                    await page.get_by_role("link",name="O que seu time precisa? →",exact=True).click()
                    await page.wait_for_url("**/*#stats/table")
                    await assert_r9_team_needs(page,p,h,out,f"{width}-{theme}")
                    club=await page.locator("select[data-change=r9Club]").input_value()
                    level=await page.locator("select[data-change=r9Level]").input_value()
                    await page.reload()
                    await page.locator("#r9-team-needs[data-r9-status=ok]").wait_for()
                    assert await page.locator("select[data-change=r9Club]").input_value()==club
                    assert await page.locator("select[data-change=r9Level]").input_value()==level
                    await page.get_by_role("button",name="Últimos 5",exact=True).click()
                    await page.locator("#r9-team-needs[data-r9-status=ok]").wait_for()
                    assert int(await page.locator("[data-r9-current]").get_attribute("data-r9-current"))==next(c["pontos_atuais"] for c in p["clubes"] if c["clube"]==club)
                    await page.get_by_role("link",name="2027 · Clubes confirmados",exact=True).click()
                    await page.locator("[data-r8-division=B]").wait_for()
                    assert not await page.locator("#r9-team-needs,#r9-thresholds").count()
                    assert not errors,errors
                    await ctx.close()
            await browser.close()
    finally: server.shutdown()
    print("UX-R9 BROWSER PASS: 8 viewport/theme combinations; shared production assertions, persistence, recorte isolation and 2027 exclusion")
if __name__=="__main__": asyncio.run(run(Path(sys.argv[1]),Path(sys.argv[2])))
