import asyncio,json,sys,threading
from pathlib import Path
from http.server import ThreadingHTTPServer
from functools import partial
from playwright.async_api import async_playwright
from abrir_previa import Handler
async def run(site,out):
    out.mkdir(parents=True,exist_ok=True)
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(site)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{server.server_port}"
    try:
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for w in (320,390,768,1440,1920):
                for theme in ("light","dark"):
                    ctx=await browser.new_context(viewport={"width":w,"height":920},service_workers="block")
                    await ctx.add_init_script(f"localStorage.setItem('fdg-sl02:theme','{theme}')")
                    async def local(route):
                        if route.request.url.startswith(origin+"/"):await route.continue_()
                        else:await route.abort()
                    await ctx.route("**/*",local)
                    page=await ctx.new_page()
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    for route in ("stats/table","stats/sim"):
                        await page.goto(origin+"/estatisticas.html#"+route)
                        await page.locator(".cf-zone-legend").first.wait_for(timeout=30000)
                        assert "G7" in await page.locator(".cf-zone-legend").first.inner_text()
                        assert await page.locator("tr[data-cf-zone=direct] .hf-pos").count()==5
                        assert await page.locator("tr[data-cf-zone=preliminary] .hf-pos").count()==2
                        assert await page.locator("tr[data-cf-zone=conditional] .hf-pos").count()==1
                        assert await page.locator("tr[data-cf-zone=relegation] .hf-pos").count()==4
                        assert await page.locator("tr[data-cf-zone=direct] .hf-pos").first.evaluate("(e)=>getComputedStyle(e).backgroundColor")=="rgb(23, 99, 69)"
                        assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                        await page.screenshot(path=str(out/f"{w}-{theme}-{route.split('/')[-1]}.png"),full_page=True)
                    await page.goto(origin+"/estatisticas.html#stats/prob")
                    await page.locator("#fdg-main").wait_for()
                    await page.get_by_text("Bahia",exact=True).first.wait_for(timeout=30000)
                    await page.screenshot(path=str(out/f"{w}-{theme}-prob.png"),full_page=True)
                    assert not errors,errors
                    await ctx.close()
            await browser.close()
    finally:server.shutdown()
    print("CF-R2 browser: 10 combinations, 30 screenshots")
if __name__=="__main__":asyncio.run(run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve()))
