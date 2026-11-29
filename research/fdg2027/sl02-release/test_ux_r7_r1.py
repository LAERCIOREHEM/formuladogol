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
            for w in (320,360,390,430,768,1024,1366,1440,1920,2560):
                for theme in ("dark","light"):
                    ctx=await browser.new_context(viewport={"width":w,"height":920},service_workers="block")
                    await ctx.add_init_script(f"localStorage.setItem('fdg-sl02:theme','{theme}')")
                    async def local(r):
                        if r.request.url.startswith(origin+"/"):await r.continue_()
                        else:await r.abort()
                    await ctx.route("**/*",local)
                    # Preview-only route override: exercise real local candidate images
                    # independently of the unmodified catalog's release provenance gate.
                    async def candidate_catalog(r):
                        c=json.loads((site/"dados-br/emissoras.json").read_text())
                        for v in c["channels"].values():
                            if v.get("variants") and v.get("optical"):v["status"]="verified"
                        await r.fulfill(json=c)
                    await ctx.route("**/dados-br/emissoras.json",candidate_catalog)
                    page=await ctx.new_page()
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    await page.goto(origin+"/estatisticas.html#games/next")
                    await page.locator(".ux-match .r7-watch").first.wait_for(timeout=30000)
                    assert await page.locator(".ux-match").count()==await page.locator(".r7-watch").count()
                    assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    assert await page.locator(".r7-watch").evaluate_all("(es)=>es.every(e=>e.scrollWidth<=e.clientWidth+1)")
                    assert await page.locator(".ux-match-prob").count()>0
                    assert await page.locator(".r7-channel-logo").count()>0
                    assert await page.locator(".r7-channel-text").count()==0
                    await page.locator(".r7-logo").first.wait_for()
                    await page.evaluate("Promise.all([...document.querySelectorAll('.r7-logo')].map(i=>i.decode()))")
                    assert await page.locator(".r7-logo").evaluate_all("(es)=>es.every(e=>e.complete&&e.naturalWidth>0&&getComputedStyle(e).objectFit==='contain')")
                    assert await page.locator(".r7-watch").evaluate_all("(es)=>es.every(e=>e.scrollWidth<=e.clientWidth+1)")
                    assert await page.locator(".r7-channel-logo").evaluate_all("(es)=>es.every(e=>{const b=e.getBoundingClientRect();return Math.abs(b.width-(innerWidth>=768?64:54))<1&&Math.abs(b.height-(innerWidth>=768?34:30))<1})")
                    await page.screenshot(path=str(out/f"{w}-{theme}-r7.png"),full_page=True)
                    await page.get_by_role("button",name="Resultados",exact=True).click()
                    await page.locator("[data-match-state=final]").first.wait_for()
                    assert await page.locator(".r7-watch").count()==0
                    assert not errors,errors
                    await ctx.close()
            await browser.close()
    finally:server.shutdown()
    print("R7 browser 20 viewport/theme combinations PASS")
if __name__=="__main__":asyncio.run(run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve()))
