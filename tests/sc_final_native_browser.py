"""Offline production assembly and public native closure smoke; no sports API."""
import argparse,functools,http.server,json,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
WIDTHS=(320,360,390,414,768,820,1024,1280,1440,1920)
SLUGS=("r38","retrospectiva","auditoria")
def assert_table_geometry(panel,width,theme,division,out):
    scroll=panel.locator(".sc-preseason-scroll")
    table=scroll.locator(".sc-preseason-table")
    assert table.locator("colgroup col").count()==9
    assert table.locator("tbody tr").count()==20
    # Text ranges, not just element boxes: the previous regression fitted the
    # document but painted team names on top of numeric cells.
    page=panel.page
    page.wait_for_function("""()=>[...document.querySelectorAll('.sc-preseason-table img')].length===20&&[...document.querySelectorAll('.sc-preseason-table img')].every(i=>i.complete&&i.naturalWidth>0)""")
    geometry=scroll.evaluate("""e=>{
      e.scrollLeft=0;
      const t=e.querySelector('table'),rows=[...t.rows],errors=[];
      const rect=n=>n.getBoundingClientRect();
      const inside=(a,b)=>a.left>=b.left-1&&a.right<=b.right+1&&a.top>=b.top-1&&a.bottom<=b.bottom+1;
      const textRects=n=>{const r=document.createRange();r.selectNodeContents(n);return [...r.getClientRects()]};
      for(const row of rows){
        const cells=[...row.cells],c=rect(cells[0]),n=rect(cells[1]);
        if(c.width<160||Math.abs(c.right-n.left)>1)errors.push(['column',c.width,n.left-c.right]);
        if(cells.length!==9)errors.push(['count',cells.length]);
        for(const cell of cells){
          const target=cell.querySelector('.team>span:last-child')||cell;
          const box=rect(cell);
          if(!textRects(target).every(x=>inside(x,box)))errors.push(['text-overlap',target.textContent,box.width]);
          const image=cell.querySelector('img');
          if(image&&!inside(rect(image),box))errors.push(['crest-overlap',target.textContent]);
          if(cell.scrollWidth>cell.clientWidth+1)errors.push(['cell-overflow',target.textContent]);
          if(cell!==cells[0]&&box.width<38)errors.push(['numeric-width',box.width]);
        }
      }
      const before=rect(rows[1].cells[0]).left,clubWidth=rect(rows[1].cells[0]).width;
      const max=e.scrollWidth-e.clientWidth;
      return {errors,before,clubWidth,max,client:e.clientWidth,scroll:e.scrollWidth};
    }""")
    assert not geometry["errors"],(width,theme,division,geometry)
    assert geometry["clubWidth"]>=160,(width,theme,division,geometry)
    if width<=414:assert geometry["max"]>0,(width,theme,division,geometry)
    scroll.screenshot(path=str(out/f"table-{division}-{width}-{theme}-start.png"))
    moved=scroll.evaluate("""e=>{
      const t=e.querySelector('table'),club=t.rows[1].cells[0],last=t.rows[1].cells[8];
      const before=club.getBoundingClientRect().left;e.scrollLeft=e.scrollWidth;
      const left=club.getBoundingClientRect().left,outer=e.getBoundingClientRect(),a=club.getBoundingClientRect(),b=last.getBoundingClientRect();
      return {before,left,actual:e.scrollLeft,max:e.scrollWidth-e.clientWidth,
       lastVisible:b.right<=outer.right+1&&b.left>=a.right-1,
       sticky:getComputedStyle(club).position,background:getComputedStyle(club).backgroundColor};
    }""")
    assert abs(moved["before"]-moved["left"])<=1 and abs(moved["actual"]-moved["max"])<=1,(width,theme,division,moved)
    assert moved["lastVisible"] and moved["sticky"]=="sticky" and moved["background"] not in ("transparent","rgba(0, 0, 0, 0)"),(width,theme,division,moved)
    scroll.screenshot(path=str(out/f"table-{division}-{width}-{theme}-end.png"))
    scroll.evaluate("e=>e.scrollLeft=0")
    print("PRESEASON TABLE GEOMETRY PASS",width,theme,division,flush=True)

def run(origin,out):
    out.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        b=pw.chromium.launch()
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
                        assert panel.locator("tbody td").evaluate_all("es=>es.every(e=>e.textContent==='0')")
                        page.wait_for_function("()=>[...document.querySelectorAll('[data-r8-member] img')].length===20&&[...document.querySelectorAll('[data-r8-member] img')].every(i=>i.complete&&i.naturalWidth>0)")
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(width,theme,division)
                        assert_table_geometry(panel,width,theme,division,out)
                        page.screenshot(path=str(out/f"2027-{division}-{width}-{theme}.png"))
                    page.goto(origin+"/estatisticas.html#stats/accuracy",wait_until="domcontentloaded")
                    page.locator("[data-sc-final-science=true]").wait_for(timeout=45000)
                    assert "198 de 380" in page.locator("[data-sc-final-science=true]").inner_text()
                    page.screenshot(path=str(out/f"accuracy-{width}-{theme}.png"))
                    page.goto(origin+"/estatisticas.html#articles",wait_until="domcontentloaded")
                    for slug in SLUGS:
                        page.locator('a[href="analises/sc-r2-2026-'+slug+'.html"]').wait_for(timeout=45000)
                    page.screenshot(path=str(out/f"articles-{width}-{theme}.png"))
                    for slug in SLUGS:
                        response=page.goto(origin+"/analises/sc-r2-2026-"+slug+".html",wait_until="domcontentloaded")
                        assert response.status==200 and page.locator("h1").count()==1
                        assert page.locator("[data-fdg-release-shell]").count()==1
                        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(width,theme,slug)
                        page.screenshot(path=str(out/f"{slug}-{width}-{theme}.png"))
                    assert not errors,(width,theme,errors)
                    page.close()
        finally:b.close()
    print("FDG-SC-FINAL-R1 NATIVE BROWSER PASS: 20 combinations, 40 tables with geometry and scroll checks, 220 screenshots")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--site-root",type=Path);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    if a.site_root:
        handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(a.site_root))
        server=http.server.ThreadingHTTPServer(("127.0.0.1",0),handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:run("http://127.0.0.1:"+str(server.server_port),a.output)
        finally:server.shutdown()
    else:run("https://formuladogol.com.br",a.output)
