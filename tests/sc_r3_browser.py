#!/usr/bin/env python3
"""Responsive browser proof of SC-R3 generated actual preview and synthetic final."""
import argparse,functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
p=argparse.ArgumentParser();p.add_argument("--fixtures",type=Path,required=True);p.add_argument("--output",type=Path,required=True);args=p.parse_args()
args.output.mkdir(parents=True,exist_ok=True)
route="/acervo/2026/serie-a/"
class FixtureHandler(http.server.SimpleHTTPRequestHandler):
    def translate_path(self,path):
        if path.startswith(('/sl02/','/img/')):path='/final'+path
        return super().translate_path(path)
handler=functools.partial(FixtureHandler,directory=str(args.fixtures.resolve()))
server=http.server.ThreadingHTTPServer(("127.0.0.1",0),handler);threading.Thread(target=server.serve_forever,daemon=True).start()
base="http://127.0.0.1:"+str(server.server_port)
try:
    with sync_playwright() as pw:
        browser=pw.chromium.launch()
        count=0
        for width in (320,390,768,1024,1440):
            for theme in ("light","dark"):
                page=browser.new_page(viewport={"width":width,"height":900},color_scheme=theme)
                page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base) else r.abort())
                page.add_init_script("localStorage.setItem('fdg-sl02:theme',"+json.dumps(theme)+")")
                for mode in ("preview","final"):
                    page.goto(base+"/"+mode+route,wait_until="domcontentloaded")
                    assert page.locator("h1").inner_text()=="Acervo histórico · Brasileirão Série A 2026"
                    assert page.locator("[data-sc-r3-state]").get_attribute("data-sc-r3-state")==("WAITING_FINAL" if mode=="preview" else "OFFICIALLY_RECONCILED")
                    assert page.locator("a[href='manifest.json']").count()==1
                    shell=page.locator("[data-fdg-release-shell]")
                    assert shell.locator(".fdg-nav a").count()==6 and shell.get_attribute("data-theme")==theme
                    assert page.locator("img[src*='header-formula-do-gol-v2.png']").count()==1
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                    page.screenshot(path=str(args.output/f"{mode}-{width}-{theme}.png"),full_page=True);count+=1
                for mode in ("preview","final"):
                    page.goto(base+"/"+mode+"/museu.html",wait_until="domcontentloaded")
                    section=page.locator("#sc-r3-2026");assert section.count()==1
                    assert section.get_attribute("data-sc-r3-state")==("WAITING_FINAL" if mode=="preview" else "OFFICIALLY_RECONCILED")
                    assert section.locator("a[href='/acervo/2026/serie-a/']").count()==1
                    assert section.is_visible()
                    page.screenshot(path=str(args.output/f"museum-{mode}-{width}-{theme}.png"),full_page=False);count+=1
                manifest=json.loads((args.fixtures/"final/acervo/2026/serie-a/manifest.json").read_bytes())
                page.goto(base+"/final"+route+"revisoes/"+manifest["current_revision"]+"/",wait_until="domcontentloaded")
                assert page.locator("[data-fdg-release-shell] .fdg-nav a").count()==6
                assert page.locator("table").count()>=4 and page.locator("table").last.locator("tbody tr").count()==380
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
                page.screenshot(path=str(args.output/f"revision-{width}-{theme}.png"),full_page=False);count+=1
                page.close()
        browser.close()
    print("SC-R3 BROWSER PASS:",count,"screenshots, 10 viewport/theme combinations, preview/final/revision and museum sections, 380 results, no horizontal body overflow")
finally:server.shutdown()
