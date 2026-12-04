"""Validate actual generated articles, no external requests."""
import argparse,functools,http.server,json,threading,re
from pathlib import Path
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
SLUGS=("r38","retrospectiva","auditoria")
WIDTHS=(320,360,390,414,768,820,1024,1280,1440,1920)
def run(site,out):
    out.mkdir(parents=True,exist_ok=True)
    manifest=json.loads((site/"analises/sc-r2-2026-manifest.json").read_bytes())
    assert manifest["status"]["scientific"]=="CERTIFIED_COHORT",manifest["status"]
    sizes={}
    for slug in SLUGS:
        path=site/"analises"/("sc-r2-2026-"+slug+".html")
        soup=BeautifulSoup(path.read_text(encoding="utf-8"),"html.parser")
        article=soup.select_one("article.ed-story")
        assert article is not None and soup.select_one('main[data-editorial-version="FDG-EDITORIAL-2.0"]')
        cover=article.select_one("figure.ed-cover img")
        assert cover and cover["alt"] and cover["width"]=="1672" and cover["height"]=="941"
        name=cover["src"].split("/")[-1]
        assert name.startswith("sc-r2-2026-cover-"+slug+"-") and name in manifest["covers"]
        assert (site/"analises"/name).is_file()
        assert len(article.select("p"))>=12 and len(article.select("table"))<=1
        sizes[slug]=len(re.findall(r"\S+",article.get_text(" ",strip=True)))
        text=article.get_text(" ",strip=True)
        if slug=="r38":assert all(x in text for x in ("96","97","Mirassol","Grêmio","Botafogo","Remo","O último teste do AF-Previsão"))
        if slug=="retrospectiva":assert all(x in text for x in ("9.606.072","550.749.932,17","Pedro","Viveros","Josué","bilheteria","descobertas")),text[:500]
        if slug=="auditoria":assert all(x in text for x in ("198","101","30","16/07/2026","AF-Score","primeiro acerto","Todos os 30 placares exatos"))
        assert len(soup.select("h1"))==1
    assert sum(sizes.values())>=3500,sizes
    print("FDG-EDITORIAL-2.0 factual content words",json.dumps(sizes),flush=True)
    handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(site))
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch()
            try:
                for width in WIDTHS:
                    for theme in ("light","dark"):
                        page=b.new_page(viewport={"width":width,"height":900},color_scheme=theme,service_workers="block")
                        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(base+"/") else r.abort())
                        errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                        for slug in SLUGS:
                            path="/analises/sc-r2-2026-"+slug+".html"
                            assert page.goto(base+path,wait_until="domcontentloaded").status==200
                            page.locator("main.ed-special").wait_for()
                            page.evaluate("(t)=>document.documentElement.setAttribute('data-fdg-release-theme',t)",theme)
                            assert page.locator("figure.ed-cover img").is_visible()
                            page.wait_for_function("()=>{const i=document.querySelector('figure.ed-cover img');return i&&i.complete&&i.naturalWidth===1672&&i.naturalHeight===941}")
                            assert page.locator("figure.ed-cover img").get_attribute("src").startswith("/analises/sc-r2-2026-cover-"+slug+"-")
                            assert page.evaluate("()=>{const i=document.querySelector('figure.ed-cover img'),r=i.getBoundingClientRect();return r.width>0&&Math.abs(r.height/r.width-941/1672)<.01}")
                            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(width,theme,slug)
                            assert page.evaluate("()=>[...document.querySelectorAll('.ed-story p,.ed-story h2,.ed-bar')].every(e=>e.scrollWidth<=e.clientWidth+2)"),(width,theme,slug,"local overflow")
                            assert page.locator("[data-fdg-release-shell]").count()==1
                            page.screenshot(path=str(out/f"{slug}-{width}-{theme}.png"))
                        assert not errors,errors
                        page.close()
            finally:b.close()
    finally:server.shutdown()
    print("FDG-EDITORIAL-2.0 BROWSER PASS: 60 articles/screenshots, 20 viewport/theme combinations")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--site-root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.site_root,a.output)
