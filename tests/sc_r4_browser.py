#!/usr/bin/env python3
"""Actual staged pages, isolated local browser; no external providers."""
import argparse,functools,http.server,json,shutil,sys,threading,tempfile
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
sys.path.insert(0,str(ROOT/"research/fdg2027/sl02-release"))
import sc_r4_preseason as p
from overlay import verify_global_headers

def run(out):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        site=Path(tmp)
        d=p.stage(site)
        # Use production shell and crest assets, plus original brand artwork.
        (site/"sl02").mkdir()
        for asset in ("shell.js","shell.css"):shutil.copyfile(ROOT/"research/fdg2027/sl02-release"/asset,site/"sl02"/asset)
        shutil.copytree(ROOT/"research/fdg2027/sl02-release/crests",site/"sl02/crests")
        (site/"img").mkdir()
        shutil.copyfile(ROOT/"img/header-formula-do-gol-v2.png",site/"img/header-formula-do-gol-v2.png")
        assert verify_global_headers(site)["pages"]==3
        handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(site))
        server=http.server.ThreadingHTTPServer(("127.0.0.1",0),handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        origin="http://127.0.0.1:"+str(server.server_port)
        try:
            with sync_playwright() as pw:
                b=pw.chromium.launch()
                count=0
                for width in (320,360,390,414,768,820,1024,1280,1440,1920):
                    for theme in ("light","dark"):
                        page=b.new_page(viewport={"width":width,"height":900},color_scheme=theme,service_workers="block")
                        page.add_init_script("localStorage.setItem('fdg-sl02:theme',"+json.dumps(theme)+")")
                        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                        for mode in ("","serie-a/","serie-b/"):
                            page.goto(origin+"/"+p.ROUTE+"/"+mode,wait_until="domcontentloaded")
                            assert page.locator("[data-fdg-release-shell] .fdg-nav a").count()==6
                            assert page.locator("img[src*='header-formula-do-gol-v2.png']").count()==1
                            assert not errors,errors
                            expected_division="B" if mode=="serie-b/" else "A"
                            page.locator('.season-line [data-division][aria-current=true]').wait_for(timeout=5000)
                            assert page.locator(".season-line [aria-current=true]").get_attribute("data-division")==expected_division
                            assert page.locator(".season-line [data-division]").count()==2
                            assert page.locator(".fdg-nav a[data-section=games]").get_attribute("href")=="/estatisticas.html?serie="+expected_division+"#games/next"
                            assert page.locator(".fdg-nav a[data-section=live]").get_attribute("href")=="/aovivo.html?serie="+expected_division
                            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                            expected=sum(v["confirmados_esportivamente"] for v in d["divisions"].values()) if not mode else d["divisions"][mode[6].upper()]["confirmados_esportivamente"]
                            assert page.locator("tr[data-club-id]").count()==expected
                            assert page.locator("tr[data-club-id] td").evaluate_all("es=>es.every(e=>e.textContent==='0')")
                            if mode:
                                page.locator("[data-cut=returno]").click()
                                assert page.locator("[data-cut-caption]").inner_text()=="Returno · Nenhuma partida disputada"
                                page.locator("[data-cut=geral]").click()
                            assert page.locator("[data-forecast-state=FROZEN]").count()==1
                            page.screenshot(path=str(out/f"{mode.replace('/','') or 'home'}-{width}-{theme}.png"))
                            count+=1
                        assert not errors,errors
                        page.close()
                b.close()
                assert count==60
                print("SC-R4 BROWSER PASS",count,"screenshots")
        finally:server.shutdown()
if __name__=="__main__":
    a=argparse.ArgumentParser();a.add_argument("--output",type=Path,required=True);run(a.parse_args().output)
