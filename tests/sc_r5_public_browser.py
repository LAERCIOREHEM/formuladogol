#!/usr/bin/env python3
"""Preupload SEO/PWA contract and real, bounded post-Pages browser gate.
No provider writes or notifications. Preserve the existing PWA identity.
"""
import argparse, hashlib, json, os, re, sys, xml.etree.ElementTree as ET
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError

HOST="https://formuladogol.com.br"
LIFECYCLE="dados-br/season-lifecycle.json"
NS="{http://www.sitemaps.org/schemas/sitemap/0.9}"
ROUTES=("temporadas/2027/","temporadas/2027/serie-a/","temporadas/2027/serie-b/")
WIDTHS=(320,360,390,414,768,820,1024,1280,1440,1920)

def require(ok,msg):
    if not ok:raise ValueError("SC-R5 browser/surface: "+msg)

def read_public(rel):
    url=HOST+"/"+rel
    with urlopen(Request(url,headers={"Cache-Control":"no-cache","User-Agent":"FDG-SC-R5/1","Accept-Encoding":"identity"}),timeout=20) as r:
        require(r.status==200 and r.geturl()==url,"public identity "+rel)
        raw=r.read(8_000_001)
        require(len(raw)<=8_000_000,"public response too large")
        return raw

def surface(fetch, staged=False):
    manifest=json.loads(fetch(LIFECYCLE))
    require(manifest["forecast"]["state"]=="FROZEN" and manifest["forecast"]["concluded"]==370
            and manifest["forecast"]["remaining"]==10 and len(manifest["forecast"]["sha256"])==8,"freeze")
    require(manifest["finals"]+manifest["remaining"]==380,"factual partition")
    if manifest["display_default"]==2027:
        require((manifest["official_reconciled"] or manifest.get("sporting_release")) and manifest["preseason"]["confirmed"]=={"A":20,"B":20},"display gate")
    pwa=json.loads(fetch("manifest.webmanifest"))
    require((pwa["id"],pwa["scope"],pwa["start_url"],pwa["display"])==("/","/","/?source=pwa","standalone"),"PWA identity")
    require({x["sizes"] for x in pwa["icons"]}>={"192x192","512x512"},"PWA icons")
    sw=fetch("sw.js").decode()
    require(not re.search(r"addEventListener\s*\(\s*['\"]fetch['\"]",sw) and "notificationclick" in sw,"push-only worker cache contract")
    sitemap=ET.fromstring(fetch("sitemap.xml"))
    urls=[x.text for x in sitemap.iter(NS+"loc")]
    require(len(urls)==len(set(urls)),"duplicate sitemap")
    matches=[u for u in urls if u and u.startswith(HOST+"/jogo/")]
    require(len(matches)==380,"380 legacy match routes")
    if staged:
        for url in matches:
            require(bool(fetch(url.removeprefix(HOST+"/")+"index.html")),"legacy match missing")
    for rel in ROUTES:
        html=fetch(rel+"index.html" if staged else rel).decode()
        require('rel="canonical" href="'+HOST+"/"+rel+'"' in html,"canonical "+rel)
        require('content="noindex,follow"' in html and HOST+"/"+rel not in urls,"preseason noindex "+rel)
        require('href="/manifest.webmanifest"' in html and '/js/br-pwa.js?' in html,"PWA link "+rel)
        require("data-sc-r5-lifecycle" in html and 'href="/dados-br/season-lifecycle.json"' in html,"manifest UI "+rel)
    stats=fetch("estatisticas.html").decode()
    footer=stats.find('<footer class="wrap site-footer fdg-release-footer">')
    link='<a id="sc-r4-documentary-link" href="/temporadas/2027/">Composição documental · 2027</a>'
    require(footer>=0 and stats.count(link)==1 and footer<stats.find(link)<stats.find("</footer>",footer),"documentary link outside footer")
    require('Prévia AF-R8 preservada como referência histórica; composição oficial independente neste novo módulo.' not in stats,"redundant top documentary notice")
    # Old URLs, feed and archive remain independently accessible.
    for rel in ("feed.xml","news-sitemap.xml","acervo/2026/serie-a/index.html" if staged else "acervo/2026/serie-a/","museu.html"):
        require(bool(fetch(rel)),"legacy surface "+rel)
    print("SC-R5 surface PASS: 380 legacy match URLs; noindex/canonical; unchanged PWA identity; push-only SW")
    return manifest

def preupload(site):
    doc=surface(lambda rel:(site/rel).read_bytes(),True)
    required=False
    try:
        old=json.loads(read_public(LIFECYCLE))
        fields=("schema","factual_state","display_default","official_proof_sha256","readiness_2027")
        required=any(doc.get(k)!=old.get(k) for k in fields)
        if not required:
            required=hashlib.sha256((site/"temporadas/2027/navigation.js").read_bytes()).digest()!=hashlib.sha256(read_public("temporadas/2027/navigation.js")).digest()
        if not required:
            old_stats=read_public("estatisticas.html").decode()
            required='<a id="sc-r4-documentary-link" href="/temporadas/2027/">Composição documental · 2027</a>' not in old_stats
        if not required:
            required=any(hashlib.sha256((site/rel).read_bytes()).digest()!=hashlib.sha256(read_public(rel)).digest()
                         for rel in ("sl02/app.js","sl02/design.css","js/br-classificacao-live.js"))
        if not required:
            rel="analises/sc-r2-2026-manifest.json"
            if (site/rel).is_file():
                required=(site/rel).read_bytes()!=read_public(rel)
    except (OSError,ValueError,TypeError,KeyError):
        required=True
    with open(os.environ["GITHUB_OUTPUT"],"a",encoding="utf8") as out:out.write("required="+str(required).lower()+"\n")
    print("SC-R5 production browser required:",required)

def browser(out):
    from playwright.sync_api import sync_playwright
    doc=surface(read_public)
    out.mkdir(parents=True,exist_ok=True)
    count=0
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get("FDG_CHROMIUM_PATH") or None)
        for width in WIDTHS:
            for theme in ("light","dark"):
                page=browser.new_page(viewport={"width":width,"height":900},color_scheme=theme,service_workers="block")
                page.add_init_script("localStorage.setItem('fdg-sl02:theme',"+json.dumps(theme)+")")
                page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(HOST+"/") else r.abort())
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                for rel in ROUTES:
                    response=page.goto(HOST+"/"+rel,wait_until="domcontentloaded")
                    require(response and response.status==200,"public route "+rel)
                    lifecycle=page.locator('[data-sc-r5-lifecycle][data-state="verified"]')
                    lifecycle.wait_for(timeout=15000)
                    require(str(doc["finals"])+"/380 FINAL" in lifecycle.inner_text(),"actual lifecycle UI")
                    require(page.locator("[data-fdg-release-shell]").count()==1,"unique shell")
                    require(page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),"horizontal overflow")
                    require(not errors,"page error "+str(errors))
                    page.screenshot(path=str(out/f"{rel.replace('/','-')}-{width}-{theme}.png"))
                    count+=1
                if doc["finals"]==380 and doc["display_default"]==2027:
                    for division in ("a","b"):
                        page.goto(HOST+"/estatisticas.html#stats/table/2027-"+division,wait_until="domcontentloaded")
                        panel=page.locator('[data-sc-final-composition="true"]');panel.wait_for(timeout=45000)
                        require(panel.locator("[data-r8-member]").count()==20,"native final division "+division)
                        require(panel.locator("tbody tr").count()==20,"native zero table")
                        require(panel.locator("tbody tr").evaluate_all("rs=>rs.every(r=>[...r.querySelectorAll('td')].every((e,i)=>e.textContent===(i<8?'0':'—')))"),"nonzero preseason")
                        require(page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),"native table overflow")
                        page.screenshot(path=str(out/f"native-2027-{division}-{width}-{theme}.png"))
                    page.locator('.fdg-nav [data-section=articles]').click()
                    page.locator('#fdg-main a[href="/estatisticas.html?temporada=2026#articles"]').click()
                    for slug in ("r38","retrospectiva"):
                        link=page.locator('#fdg-main a[href="analises/sc-r2-2026-'+slug+'.html"]')
                        link.wait_for(timeout=45000)
                        require(link.count()==1,"native editorial "+slug)
                    page.screenshot(path=str(out/f"native-articles-{width}-{theme}.png"))
                    require(not errors,"native page error "+str(errors))
                page.close()
        # Confirm the actual 2026 landing at both narrow and wide sizes.
        for width in (390,1440):
            page=browser.new_page(viewport={"width":width,"height":900},service_workers="block")
            page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(HOST+"/") else r.abort())
            page.goto(HOST+"/estatisticas.html",wait_until="domcontentloaded")
            link=page.locator("footer #sc-r4-documentary-link")
            require(link.count()==1 and link.get_attribute("href")=="/temporadas/2027/","footer documentary link")
            require(page.locator("#fdg-main #sc-r4-documentary-link, header #sc-r4-documentary-link, aside#sc-r4-documentary-link").count()==0,"documentary notice in primary area")
            page.close()
        # The installed PWA's unchanged start URL reaches the correct season.
        page=browser.new_page(viewport={"width":390,"height":844},service_workers="block")
        page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(HOST+"/") else r.abort())
        page.goto(HOST+"/?source=pwa",wait_until="domcontentloaded")
        target="/estatisticas.html?source=pwa"+("#stats/table/2027-a" if doc["display_default"]==2027 else "")
        page.wait_for_url(HOST+target,timeout=15000)
        page.close();browser.close()
    require(count==60,"screenshot count")
    print("SC-R5 PRODUCTION BROWSER PASS:",count,"screenshots; 20 viewport/theme combinations; PWA landing verified")

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("action",choices=("preupload","public"));parser.add_argument("--site-root",type=Path);parser.add_argument("--output",type=Path);args=parser.parse_args()
    if args.action=="preupload":preupload(args.site_root)
    else:browser(args.output)
