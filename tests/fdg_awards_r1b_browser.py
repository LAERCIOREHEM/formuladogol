"""FDG Awards offline release contract and real browser test. Never calls providers."""
import argparse, collections, functools, hashlib, http.server, json, threading, subprocess
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
SLUG="fdg-best-xi-2026.html"
URL="/analises/"+SLUG
WIDTHS=(320,360,390,414,768,820,1024,1280,1440,1920)
def verify(site):
    data=json.loads((site/"analises/fdg-best-xi-2026.json").read_bytes())
    # The award is an immutable historical edition. Do not roll back a newer
    # certified operational snapshot just to satisfy its historical source pin.
    pin="6029e33459f1380c82aaeb854834abc61bcca085"
    assert data["source"]["snapshot_git_blob"]==pin
    raw=subprocess.check_output(["git","cat-file","blob",pin],cwd=ROOT)
    assert hashlib.sha256(raw).hexdigest()==data["source"]["snapshot_sha256"]=="990f4f80287ff0f838e11ccb68bd14cb1bd09144ad2f3384cc21c7382d9cd956"
    snap=json.loads(raw)
    current_raw=(ROOT/"research/fdg2027/afp-r6/approved-snapshot.json").read_bytes()
    current=json.loads(current_raw)
    # Only metadata drift is accepted in this release. Any sporting divergence
    # is a real blocker for review, not permission to revise the awards.
    assert current["seasons"]["2026"]["rows"]==snap["seasons"]["2026"]["rows"],"AF-Player 2026 sporting data changed"
    assert current["squad"]["rows"]==snap["squad"]["rows"],"AF-Squad sporting data changed"
    assert (site/"sl02/af-player.json").read_bytes()==current_raw,"Staging did not preserve latest operational snapshot"
    rows={r["key"]:r for r in snap["seasons"]["2026"]["rows"] if r["rating"] is not None and (r["minute_band"] or 0)>=900}
    assert len(rows)==353 and data["coverage"]["eligible"]==353
    assert len(data["best"])==len({r["key"] for r in data["best"]})==11
    assert collections.Counter(r["role"] for r in data["best"])=={"G":1,"LD":1,"ZD":1,"ZE":1,"LE":1,"VOL":1,"MEI":2,"PE":1,"PD":1,"CA":1}
    assert len(data["roles"])==10
    for role,group in data["roles"].items():
        assert len(group["top"])==3 and group["eligible"]>=3
        assert [r["rating"] for r in group["top"]]==sorted((r["rating"] for r in group["top"]),reverse=True)
    for r in data["best"]+[x for g in data["roles"].values() for x in g["top"]]:
        s=rows[r["key"]]
        assert all(s[k]==r[k] for k in ("club","rating","confidence","minute_band"))
        assert r["source_name"]==s["name"]
        assert r["starts_in_zone"]>=3 and r["starts_in_zone"]*100>=20*r["mapped_starts"]
        assert r["identity"] in ("R6_CORROBORATED","AWARDS_INDEPENDENT_CORROBORATION")
    assert [(r["club"],r["rating"]) for r in data["squad"]]==[(r["club"],r["rating"]) for r in sorted(snap["squad"]["rows"],key=lambda r:-r["rating"])]
    assert [r["retained"] for r in data["sensitivity"]]==[11,11,10,11,10,9,6]
    index=json.loads((site/"dados-br/analises.json").read_bytes())
    matches=[r for r in index["artigos"] if r["slug"]==SLUG]
    assert len(matches)==1 and index["total_artigos"]==len(index["artigos"])
    assert matches[0]["sha256"]==hashlib.sha256((site/"analises"/SLUG).read_bytes()).hexdigest()
    for p in ("analises/index.html","acervo/2026/serie-a/index.html","sitemap.xml"):
        assert URL in (site/p).read_text(encoding="utf-8"),p
    # The production SL02 overlay installs the common masthead. Compare the exact
    # deterministic transformation, not unmodified source HTML.
    import sys
    sys.path.insert(0,str(ROOT/"research/fdg2027/sl02-release"))
    from overlay import native
    expected=native((ROOT/"analises"/SLUG).read_text(encoding="utf-8"),"analises/"+SLUG)
    assert (site/"analises"/SLUG).read_bytes()==expected.encode("utf-8")
    assert expected.count("data-fdg-release-shell")==1
    assert 'name="robots" content="index,follow,max-image-preview:large"' in expected
    from bs4 import BeautifulSoup
    article=BeautifulSoup(expected,"html.parser")
    assert article.h1.get_text()=="Os melhores do Brasileirão 2026"
    profiles=article.select("#reportagem [data-profile-key]")
    assert len(profiles)==11 and {p["data-profile-key"] for p in profiles}=={r["key"] for r in data["best"]}
    for r in data["best"]:
        p=article.select_one('[data-profile-key="'+r["key"]+'"]')
        assert f'{r["rating"]:.2f}'.replace(".",",") in p.h3.get_text()
        assert len(p.p.get_text())>150
    # Compare the explanatory coefficients with the actual frozen model definition.
    import ast
    model=ast.parse((ROOT/"research/fdg2027/afp-r4/universal.py").read_text(encoding="utf-8"))
    features=next(ast.literal_eval(n.value) for n in model.body if isinstance(n,ast.Assign) and any(isinstance(x,ast.Name) and x.id=="FEATURES" for x in n.targets))
    section=article.select_one("#como-nota[data-afp-method='R6']")
    assert section and section.find_next_sibling("section")["id"]=="reportagem"
    actual={g["data-afp-category"]:{i["data-afp-metric"]:int(i["data-weight"]) for i in g.select("[data-afp-metric]")} for g in section.select("[data-afp-category]")}
    assert actual==features
    assert len(section.select(".unavailable[data-afp-metric='pass_eff']"))==2
    assert "m + 180" in section.select_one(".afp-equation").get_text()
    assert section.select_one("details#formula-af-player")
    return data
def run(site,out):
    data=verify(site)
    out.mkdir(parents=True,exist_ok=True)
    handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(site))
    server=http.server.ThreadingHTTPServer(("127.0.0.1",0),handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    origin="http://127.0.0.1:"+str(server.server_port)
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch()
            try:
                for width in WIDTHS:
                    for theme in ("light","dark"):
                        page=browser.new_page(viewport={"width":width,"height":900},color_scheme=theme,service_workers="block")
                        page.add_init_script("localStorage.setItem('fdg-sl02:theme',"+json.dumps(theme)+")")
                        page.route("**/*",lambda route:route.continue_() if route.request.url.startswith(origin+"/") else route.abort())
                        errors=[]; page.on("pageerror",lambda e:errors.append(str(e)))
                        res=page.goto(origin+URL,wait_until="domcontentloaded")
                        assert res.status==200
                        assert page.locator("main[data-fdg-awards='2026']").count()==1
                        assert page.locator("h1").count()==1
                        page.locator(".fdg-release-shell .theme-toggle").wait_for()
                        assert page.locator(".fdg-release-shell").count()==1
                        assert page.evaluate("document.documentElement.dataset.fdgReleaseTheme")==theme
                        page.locator(".fdg-release-shell .theme-toggle").click()
                        assert page.evaluate("document.documentElement.dataset.fdgReleaseTheme")==("dark" if theme=="light" else "light")
                        page.locator(".fdg-release-shell .theme-toggle").click()
                        assert page.evaluate("document.documentElement.dataset.fdgReleaseTheme")==theme
                        assert page.locator("#como-nota .afp-weight-card").count()==4
                        assert page.locator("#como-nota [data-afp-metric]").count()==29
                        page.locator("a[href='#como-nota']").click()
                        assert page.evaluate("location.hash")=="#como-nota"
                        page.locator("#formula-af-player summary").click()
                        assert page.locator("#formula-af-player").evaluate("e=>e.open")
                        assert page.locator(".afp-equation").is_visible()
                        assert page.evaluate("()=>[...document.querySelectorAll('.afp-weight-card,.afp-formula,.afp-equation')].every(e=>e.scrollWidth<=e.clientWidth+2)"),(width,theme)
                        page.locator("#formula-af-player summary").click()
                        assert not page.locator("#formula-af-player").evaluate("e=>e.open")
                        assert page.locator(".pitch .player").count()==11
                        assert page.locator("#reportagem .profile-story").count()==11
                        assert page.locator('.fdg-release-shell img[src="/img/header-formula-do-gol-v2.png"]').count()==1
                        assert page.locator(".rankcard").count()==10 and page.locator(".rankcard li").count()==30
                        assert page.locator(".squad li").count()==5 and page.locator(".evidence tbody tr").count()==11
                        assert page.locator(".pitch .player").evaluate_all("es=>new Set(es.map(e=>e.dataset.key)).size")==11
                        for r in data["best"]:
                            player=page.locator('.pitch [data-key="'+r["key"]+'"]')
                            assert r["name"] in player.inner_text()
                            assert f'{r["rating"]:.2f}'.replace(".",",") in player.inner_text()
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(width,theme)
                        assert page.evaluate("()=>[...document.querySelectorAll('.player,.rankcard,.surface,.hero')].every(e=>e.scrollWidth<=e.clientWidth+2)"),(width,theme)
                        page.locator("a[href='#finalistas']").click()
                        assert page.evaluate("location.hash")=="#finalistas"
                        page.locator(".evidence").focus()
                        assert page.locator(".evidence").evaluate("e=>e===document.activeElement")
                        page.screenshot(path=str(out/f"awards-{width}-{theme}.png"),full_page=True)
                        page.goto(origin+"/estatisticas.html#articles",wait_until="domcontentloaded")
                        link=page.locator('a[href="analises/'+SLUG+'"]')
                        link.wait_for(timeout=45000)
                        assert link.count()==1
                        for slug in ("r38","retrospectiva","auditoria"):
                            assert page.locator('a[href="analises/sc-r2-2026-'+slug+'.html"]').count()==1
                        page.screenshot(path=str(out/f"native-{width}-{theme}.png"))
                        link.click()
                        page.wait_for_url(origin+URL)
                        assert page.locator("main[data-fdg-awards='2026']").count()==1
                        page.goto(origin+"/acervo/2026/serie-a/",wait_until="domcontentloaded")
                        assert page.locator('a[href="'+URL+'"]').count()==1
                        assert not errors,(width,theme,errors)
                        page.close()
            finally: browser.close()
    finally: server.shutdown()
    print("FDG AWARDS R1-B PASS: 20 viewport/theme combinations, 40 screenshots, 11 winners, 30 role entries, archive and native route; existing three editorials preserved")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--site-root",type=Path,required=True);p.add_argument("--output",type=Path,required=True);a=p.parse_args();run(a.site_root,a.output)
