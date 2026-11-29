"""R6 visual geometry and real data certification. No sports API calls."""
import asyncio, json, sys, threading
from pathlib import Path
from http.server import ThreadingHTTPServer
from functools import partial
from playwright.async_api import async_playwright
from abrir_previa import Handler
from test_afp_real_browser import assert_squad

WIDTHS=(320,360,390,430,768,1024,1366,1440,1920,2560)
async def run(site,out):
    out.mkdir(parents=True,exist_ok=True)
    data=json.loads((site/"sl02/af-player.json").read_text())
    assert data["version"]=="AFP-R5"
    assert len(data["seasons"]["2026"]["rows"])==740
    server=ThreadingHTTPServer(("127.0.0.1",0),partial(Handler,directory=str(site)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin=f"http://127.0.0.1:{server.server_port}"
    evidence=[]
    try:
        async with async_playwright() as p:
            browser=await p.chromium.launch()
            for w in WIDTHS:
                for theme in ("dark","light"):
                    ctx=await browser.new_context(viewport={"width":w,"height":920},device_scale_factor=1,service_workers="block")
                    await ctx.add_init_script(f"localStorage.setItem('fdg-sl02:theme','{theme}')")
                    async def local(route):
                        if route.request.url.startswith(origin+"/"):await route.continue_()
                        else:await route.abort()
                    await ctx.route("**/*",local)
                    page=await ctx.new_page()
                    errors=[]
                    page.on("pageerror",lambda e:errors.append(str(e)))
                    await page.goto(origin+"/estatisticas.html#stats/sim")
                    await page.locator(".r6-simulator").wait_for(timeout=30000)
                    assert await page.locator(".hf-standings tbody tr").count()==20
                    assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    geometry=await page.locator(".r6-match").evaluate_all("""rows=>rows.map(r=>{const [h,a]=r.querySelectorAll('.team'),[x,y]=r.querySelectorAll('input');const A=h.getBoundingClientRect(),B=a.getBoundingClientRect(),X=x.getBoundingClientRect(),Y=y.getBoundingClientRect();return {height:r.getBoundingClientRect().height,gap1:X.left-A.right,gap2:B.left-Y.right,input:X.width,font:parseFloat(getComputedStyle(h).fontSize)}})""")
                    assert all(g["gap1"]<=10 and g["gap2"]<=10 and g["input"]>=43 and g["font"]>=(17 if w>600 else 14) for g in geometry),geometry
                    if w>=1280:
                        a=await page.locator(".r6-simulator").bounding_box()
                        b=await page.locator(".r6-sim-result").bounding_box()
                        assert b["x"]>=a["x"]+a["width"] and abs(a["y"]-b["y"])<=2
                    await page.locator(".r6-sim-layout").screenshot(path=str(out/f"{w}-{theme}-simulator.png"))
                    if geometry:
                        await page.get_by_role("button",name="Preencher com AF",exact=True).click()
                        await page.get_by_role("heading",name="Classificação hipotética").wait_for()
                        assert await page.locator("#r6-sim-progress").evaluate("(e)=>e.value>0")
                        await page.get_by_role("button",name="Limpar palpites").click()
                        await page.get_by_role("heading",name="Classificação real").wait_for()
                    await page.get_by_role("tab",name="Desempenho",exact=True).click()
                    await page.locator(".afp-club-switch").wait_for()
                    await page.get_by_role("button",name="AF-Squad",exact=True).click()
                    await page.locator(".r6-squad-table").wait_for()
                    await assert_squad(page,data)
                    assert await page.locator(".r6-squad .ux-player-scroll").evaluate("(e)=>e.getBoundingClientRect().width>=e.parentElement.getBoundingClientRect().width-2")
                    assert await page.locator(".r6-squad-table .team").first.evaluate("(e)=>parseFloat(getComputedStyle(e).fontSize)") >= (18 if w>600 else 14)
                    assert await page.locator(".r6-squad-table .afp-note strong").first.evaluate("(e)=>parseFloat(getComputedStyle(e).fontSize)") >= (23 if w>600 else 18)
                    assert await page.locator(".r6-squad .ux-player-scroll").evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
                    await page.locator(".r6-squad").screenshot(path=str(out/f"{w}-{theme}-squad.png"))
                    await page.get_by_role("button",name="Comparativo",exact=True).click()
                    await page.locator(".r6-compare-table").wait_for()
                    await assert_squad(page,data,True)
                    assert await page.locator(".r6-chart-row").count()==20
                    assert await page.locator(".r6-compare .ux-player-scroll").evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
                    assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    await page.locator(".r6-compare").screenshot(path=str(out/f"{w}-{theme}-compare.png"))
                    for order in ("squad","gap","reverse","score"):
                        await page.locator("select[data-change=r6Order]").select_option(order)
                        await page.locator(".r6-compare-table").wait_for()
                        await assert_squad(page,data,True)
                        vals=await page.locator(".r6-compare-table tbody tr").evaluate_all("""rows=>rows.map(r=>{const c=[...r.querySelectorAll('[data-rating]')];return {score:Number(c[0].dataset.rating),squad:Number(c[1].dataset.rating),d:parseInt(r.querySelector('.r6-delta').textContent.replace('−','-'))}})""")
                        key="squad" if order=="squad" else "score" if order=="score" else "d"
                        assert [v[key] for v in vals]==sorted([v[key] for v in vals],reverse=order!="reverse")
                    assert not errors,errors
                    evidence.append({"width":w,"theme":theme,"matches":geometry,"status":"PASS"})
                    await ctx.close()
            await browser.close()
    finally:server.shutdown()
    (out/"geometry.json").write_text(json.dumps(evidence,indent=2))
    assert len(evidence)==20 and len(list(out.glob("*.png")))==60
    print("UX-R6 PASS: 20 combinations, 60 captures, simulation and ranking integrity")
if __name__=="__main__":asyncio.run(run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve()))
