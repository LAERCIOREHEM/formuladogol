"""Offline production assembly and public native closure smoke; no sports API."""
import argparse,functools,http.server,json,threading,os
from pathlib import Path
from playwright.sync_api import sync_playwright
WIDTHS=(320,360,390,414,768,820,1024,1280,1440,1920)
SLUGS=("r38","retrospectiva","auditoria")
def run(origin,out):
    out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=os.getenv("FDG_CHROMIUM_PATH") or None)
        try:
            for width in WIDTHS:
                for theme in ("light","dark"):
                    page=b.new_page(viewport={"width":width,"height":900},color_scheme=theme,service_workers="block")
                    page.add_init_script("localStorage.setItem('fdg-sl02:theme',"+json.dumps(theme)+")")
                    page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin+"/") else route.abort())
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    for division in ("a","b"):
                        page.goto(origin+"/estatisticas.html#stats/table/2027-"+division,wait_until="domcontentloaded")
                        panel=page.locator('[data-sc-final-composition=true]');panel.wait_for(timeout=45000)
                        assert panel.locator("[data-r8-member]").count()==20
                        assert panel.locator("tbody tr").count()==20
                        assert panel.locator("tbody tr").evaluate_all("rs=>rs.every(r=>[...r.querySelectorAll('td')].every((e,i)=>e.textContent===(i<8?'0':'—')))")
                        page.wait_for_function("()=>[...document.querySelectorAll('[data-r8-member] img')].length===20&&[...document.querySelectorAll('[data-r8-member] img')].every(i=>i.complete&&i.naturalWidth>0)")
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(width,theme,division)
                        page.screenshot(path=str(out/f"2027-{division}-{width}-{theme}.png"))
                    page.goto(origin+"/estatisticas.html?temporada=2026#stats/accuracy",wait_until="domcontentloaded")
                    page.locator("[data-sc-final-science=true]").wait_for(timeout=45000)
                    assert "198 de 380" in page.locator("[data-sc-final-science=true]").inner_text()
                    page.screenshot(path=str(out/f"accuracy-{width}-{theme}.png"))
                    page.goto(origin+"/estatisticas.html?temporada=2026#articles",wait_until="domcontentloaded")
                    for slug in SLUGS:
                        page.locator('a[href="analises/sc-r2-2026-'+slug+'.html"]').wait_for(timeout=45000)
                    page.screenshot(path=str(out/f"articles-{width}-{theme}.png"))
                    for slug in SLUGS:
                        response=page.goto(origin+"/analises/sc-r2-2026-"+slug+".html",wait_until="domcontentloaded")
                        assert response.status==200 and page.locator("h1").count()==1
                        assert page.locator('main[data-editorial-version="FDG-EDITORIAL-2.0"] article.ed-story').count()==1
                        assert page.locator("figure.ed-cover img").is_visible()
                        page.wait_for_function("()=>{const i=document.querySelector('figure.ed-cover img');return i&&i.complete&&i.naturalWidth===1672&&i.naturalHeight===941}")
                        assert page.locator("figure.ed-cover img").get_attribute("src").startswith("/analises/sc-r2-2026-cover-"+slug+"-")
                        assert page.evaluate("()=>{const i=document.querySelector('figure.ed-cover img'),r=i.getBoundingClientRect();return r.width>0&&Math.abs(r.height/r.width-941/1672)<.01}")
                        assert page.locator("article.ed-story table").count()<=1
                        assert page.evaluate("()=>[...document.querySelectorAll('.ed-story p,.ed-story h2,.ed-bar')].every(e=>e.scrollWidth<=e.clientWidth+2)")
                        assert page.locator("[data-fdg-release-shell]").count()==1
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(width,theme,slug)
                        page.screenshot(path=str(out/f"{slug}-{width}-{theme}.png"))
                    assert not errors,(width,theme,errors)
                    page.close()
        finally:b.close()
    print("FDG-SC-FINAL-R1 NATIVE BROWSER PASS: 20 combinations, 140 screenshots")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--site-root",type=Path);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    if a.site_root:
        handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(a.site_root))
        server=http.server.ThreadingHTTPServer(("127.0.0.1",0),handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:run("http://127.0.0.1:"+str(server.server_port),a.output)
        finally:server.shutdown()
    else:run("https://formuladogol.com.br",a.output)
