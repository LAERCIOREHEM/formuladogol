"""Real derived payload regression, 14 viewport/theme cases. No network delivery."""
import asyncio,functools,json,sys,threading
from pathlib import Path
from http.server import ThreadingHTTPServer
from playwright.async_api import async_playwright
from abrir_previa import Handler
async def assert_index(page, expected):
    if expected and "key" in expected[0]:
        actual=await page.locator(".afp-index-row").evaluate_all("""rows=>rows.map(r=>({key:r.dataset.afpKey,index:r.querySelector('[data-index]').dataset.index,rank:r.querySelector('.afp-rank-cell').textContent,roleRank:r.querySelector('.afp-function-rank').textContent}))""")
        assert len(actual)==len(expected)
        lookup={r["key"]:r for r in expected};assert set(lookup)=={r["key"] for r in actual}
        prior=101;rank=0
        for i,r in enumerate(actual):
            x=lookup[r["key"]]
            metric="percentile" if "percentile" in x else "rating"
            if x[metric] is None:assert r["index"]=="" and r["rank"]=="—";prior=-1;continue
            v=float(r["index"]);assert v==x[metric] and prior>=v
            if v!=prior:rank=i+1
            assert r["rank"]==str(rank)+"º" and r["roleRank"]==str(x["position_rank"])+"º"
            prior=v
        return
    actual=await page.locator(".afp-index-row").evaluate_all("""rows=>rows.map(r=>({name:r.dataset.afpName,club:r.dataset.afpClub,role:r.dataset.afpRole,rank:Number(r.querySelector('.afp-rank-cell').textContent.replace('º','')),index:Number(r.querySelector('[data-index]').dataset.index),visibleIndex:Number(r.querySelector('[data-index]').firstChild.textContent.replace(',','.')),roleRank:Number(r.querySelector('.afp-function-rank').textContent.replace('º',''))}))""")
    assert len(actual)==len(expected)
    lookup={(r["name"],r["club"],r["position"]):r for r in expected}
    assert len({(r["name"],r["club"],r["role"]) for r in actual})==len(expected)
    prior=None;rank=0
    for i,row in enumerate(actual):
        original=lookup[(row["name"],row["club"],row["role"])]
        assert row["index"]==original["percentile"]==row["visibleIndex"]
        assert row["roleRank"]==original["position_rank"]
        if i==0 or row["index"]!=prior:rank=i+1
        assert row["rank"]==rank
        if i:assert prior>=row["index"],"AF Index must decrease monotonically"
        prior=row["index"]
    leaders=await page.locator(".afp-role-leader").evaluate_all("""cards=>cards.map(c=>({role:c.dataset.afpRole,index:Number(c.querySelector('.ux-player-total strong').textContent.replace(',','.')),names:[...c.querySelectorAll('.afp-leader-person strong')].map(n=>n.textContent)}))""")
    assert {c["role"] for c in leaders}=={r["position"] for r in expected}
    for c in leaders:
        pool=[r for r in expected if r["position"]==c["role"]]
        assert c["index"]==max(r["percentile"] for r in pool)
        assert sorted(c["names"])==sorted(r["name"] for r in pool if r["percentile"]==c["index"])
async def assert_squad(page,data,compare=False):
    actual=await page.locator("[data-squad-club]").evaluate_all("""rows=>rows.map(r=>({club:r.dataset.squadClub,values:[...r.querySelectorAll('[data-rating]')].map(c=>Number(c.dataset.rating))}))""")
    expected={r["club"]:r["rating"] for r in data["squad"]["rows"]}
    assert len(actual)==20 and {r["club"]:r["values"][-1] for r in actual}==expected
    if not compare:assert [r["values"][-1] for r in actual]==sorted(expected.values(),reverse=True)
    else:
        collective=await page.evaluate("async()=> (await (await fetch('/dados-br/ranking-desempenho.json')).json()).ranking")
        assert {r["club"]:r["values"][0] for r in actual}=={r["time"]:r["indice_final"] for r in collective}
async def run(site):
    data=json.loads((site/"sl02/af-player.json").read_text())
    assert data["publication"]=="EXPERIMENTAL_DERIVED"
    rows=data["seasons"]["2026"]["rows"]
    universal=data['version'] in ('AFP-R4.1','AFP-R5','AFP-R6')
    unified=data['version'] in ('AFP-R5','AFP-R6')
    assert rows and (len(rows)>=740 if universal else len(rows)<=370)
    server=ThreadingHTTPServer(("127.0.0.1",0),functools.partial(Handler,directory=str(site)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    host=f"http://127.0.0.1:{server.server_port}"
    passed=0
    try:
        async with async_playwright() as p:
            b=await p.chromium.launch()
            for w in (320,360,390,430,768,1024,1440):
                for theme in ("dark","light"):
                    page=await b.new_page(viewport={"width":w,"height":920})
                    errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                    async def block(route):
                        if route.request.url.startswith(host+"/"):await route.continue_()
                        else:await route.abort()
                    await page.route("**/*",block)
                    await page.add_init_script("localStorage.setItem('fdg-sl02:theme',"+json.dumps(theme)+")")
                    await page.goto(host+"/estatisticas.html#stats/players")
                    await page.locator(".afp-ranking").wait_for(timeout=30000)
                    assert await page.locator(".afp-ranking tbody tr").count()==len(rows)
                    await assert_index(page,rows)
                    assert await page.get_by_role("button",name="AF-Player",exact=True).get_attribute("aria-pressed")=="true"
                    assert await page.locator(".afp-ranking .ux-player-primary").first.is_visible()
                    assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    assert await page.locator(".afp-ranking .ux-player-scroll").evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
                    assert await page.locator("html").get_attribute("data-theme")==theme
                    assert await page.get_by_text("Experimental",exact=False).first.is_visible()
                    if "aggregate_reconciliation" in data:
                        assert await page.locator(".afp-aggregate-coverage").is_visible()
                    if "identity_reconciliation" in data:
                        assert await page.locator(".afp-identity-coverage").is_visible()
                        assert len([r for r in rows if r["identity"]=="espn_observed"])==1
                    await page.locator("select[data-change=afpPosition]").select_option("F")
                    await page.locator("#fdg-main[aria-busy=false]").wait_for()
                    assert await page.locator(".afp-ranking tbody tr").count()==sum(r["position"]=="F" for r in rows)
                    await assert_index(page,[r for r in rows if r["position"]=="F"])
                    await page.locator(".afp-player-name").first.click()
                    await page.locator(".afp-detail").wait_for()
                    assert await page.locator(".afp-axes span").count()==(4 if unified else 7)
                    if unified:
                        assert await page.locator(".afp-detail").get_by_text("AF-Player",exact=False).is_visible()
                        assert not await page.locator("select[data-change=afpMetric]").count()
                    elif universal:
                        assert await page.locator(".afp-detail").get_by_text("AF Performance",exact=False).is_visible()
                        assert await page.locator(".afp-detail").get_by_text("AF Forma",exact=False).is_visible()
                    else:
                        assert await page.get_by_text("AF Técnico",exact=False).first.is_visible()
                        assert await page.locator(".afp-detail").get_by_text("Rating original E04").is_visible()
                    await page.locator("select[data-change=afpMin]").select_option("900")
                    await page.locator("#fdg-main[aria-busy=false]").wait_for()
                    assert await page.locator(".afp-ranking tbody tr").count()==sum(r["position"]=="F" and (r["minute_band"] or 0)>=900 for r in rows)
                    await assert_index(page,[r for r in rows if r["position"]=="F" and (r["minute_band"] or 0)>=900])
                    club=next(r["club"] for r in rows if r["position"]=="F" and (r["minute_band"] or 0)>=900)
                    await page.locator("select[data-change=playerFilter]").select_option(club)
                    await page.locator("#fdg-main[aria-busy=false]").wait_for()
                    await assert_index(page,[r for r in rows if r["position"]=="F" and (r["minute_band"] or 0)>=900 and (club in r["clubs"] if universal else r["club"]==club)])
                    if unified:
                        await page.goto(host+"/estatisticas.html#stats/performance")
                        await page.locator(".afp-club-switch").wait_for()
                        await page.get_by_role("button",name="AF-Squad",exact=True).click()
                        await page.locator(".afp-squad-table").wait_for()
                        await assert_squad(page,data)
                        await page.get_by_role("button",name="Comparativo",exact=True).click()
                        await page.locator(".afp-squad-table").wait_for()
                        await assert_squad(page,data,True)
                        assert await page.locator(".afp-squad .ux-player-scroll").evaluate("(e)=>e.scrollWidth<=e.clientWidth+1")
                    elif universal:
                        await page.locator("select[data-change=afpMetric]").select_option("impact")
                        await page.locator("#fdg-main[aria-busy=false]").wait_for()
                        assert await page.locator(".afp-universal").count()==1
                    assert not errors,errors
                    assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
                    await page.close();passed+=1
            await b.close()
    finally:server.shutdown();server.server_close()
    print("AFP real public candidate PASS:",passed,"viewport/theme combinations; real scores, monotonic index, role leaders, filters, Raio-X, no page or table overflow")
if __name__=="__main__":asyncio.run(run(Path(sys.argv[1])))
