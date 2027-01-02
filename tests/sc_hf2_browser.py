#!/usr/bin/env python3
"""Actual SL02 classification and simulator in 20 combinations; no external providers."""
import argparse,functools,http.server,json,threading,os
from pathlib import Path
from urllib.request import urlopen
from playwright.sync_api import sync_playwright
WIDTHS=(320,360,390,414,768,820,1024,1280,1440,1920)
HOST="https://formuladogol.com.br"
def run(origin,out):
    out.mkdir(parents=True,exist_ok=True)
    with urlopen(origin+"/dados-br/disciplina-cbf-2026.json",timeout=20) as r:doc=json.load(r)
    with urlopen(origin+"/jogos.json",timeout=20) as r:games=json.load(r)["jogos"]
    with urlopen(origin+"/dados-br/probabilidades-jogos.json",timeout=20) as r:forecast=json.load(r)
    expected={(x["rodada"],x["mandante"],x["visitante"]):x for x in forecast["jogos"]}
    assert forecast["temporada"]==2026 and len(expected)==10
    snapshot={x["time"]:x for x in doc["standings"]}
    with urlopen(origin+"/resultados.json",timeout=20) as r:finals=json.load(r)["resultados"]
    with urlopen(origin+"/tabela.json",timeout=20) as r:standings={x["time"]:x for x in json.load(r)["tabela"]}
    fields=("jogos","pontos","vitorias","empates","derrotas","gp","gc","sg")
    def expected_cards(team,row):
        current=standings[team]
        if all(current[k]==row[k] for k in fields):
            return row["ca"],row["cv"],""
        games=[g for g in finals if g["rodada"]==38 and team in (g["mandante"]["nome"],g["visitante"]["nome"])]
        if row["jogos"]==37 and current["jogos"]==38 and len(games)==1:
            g=games[0];home=g["mandante"]["nome"]==team
            gf,ga=(g["placar_mandante"],g["placar_visitante"]) if home else (g["placar_visitante"],g["placar_mandante"])
            delta=dict(zip(fields,(1,3 if gf>ga else 1 if gf==ga else 0,int(gf>ga),int(gf==ga),int(gf<ga),gf,ga,gf-ga)))
            cards=g.get("disciplina_espn") or {}
            if cards.get("source")=="ESPN" and all(current[k]==row[k]+delta[k] for k in fields) and all(isinstance(cards.get(side,{}).get(k),int) and cards[side][k]>=0 for side in ("home","away") for k in ("ca","cv")):
                v=cards["home" if home else "away"]
                return row["ca"]+v["ca"],row["cv"]+v["cv"],"~"
        return row["ca"],row["cv"],"*"
    game=next((g for g in games if {g["mandante"]["nome"],g["visitante"]["nome"]}=={"Grêmio","Mirassol"}),None)
    count=0
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv("FDG_CHROMIUM_PATH") or None)
        for width in WIDTHS:
            for theme in ("light","dark"):
                page=browser.new_page(viewport={"width":width,"height":900},color_scheme=theme,service_workers="block")
                page.add_init_script("localStorage.setItem('fdg-sl02:theme',"+json.dumps(theme)+")")
                page.route("**/*",lambda r:r.continue_() if r.request.url.startswith(origin+"/") else r.abort())
                errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
                page.goto(origin+"/estatisticas.html?temporada=2026#stats/table",wait_until="domcontentloaded")
                tab=page.locator(".hf2-card-table");tab.wait_for(timeout=45000)
                assert tab.locator("tbody tr").count()==20
                assert tab.locator("thead th").count()==12
                ca=tab.locator("thead [data-field=ca]");cv=tab.locator("thead [data-field=cv]")
                toggle=page.locator(".hf2-card-toggle")
                assert ca.is_visible()==(width>=900) and cv.is_visible()==(width>=900),(width,theme)
                if width<900:
                    assert toggle.is_visible()
                    toggle.click()
                    assert ca.is_visible() and cv.is_visible()
                for team,row in snapshot.items():
                    el=tab.locator('tr[data-club='+json.dumps(team,ensure_ascii=False)+']')
                    expected_ca,expected_cv,suffix=expected_cards(team,row)
                    for key,value in (("ca",expected_ca),("cv",expected_cv)):
                        assert el.locator('[data-field='+key+']').inner_text()==str(value)+suffix,(team,key,width,value,suffix)
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(width,theme,"document overflow")
                x=tab.evaluate("(e)=>{const a=e.querySelector('tbody .hf-sticky');const b=a.getBoundingClientRect().left;e.scrollLeft=e.scrollWidth;const o={before:b,after:a.getBoundingClientRect().left,max:e.scrollWidth-e.clientWidth,left:e.scrollLeft};e.scrollLeft=0;return o}")
                assert abs(x["before"]-x["after"])<=2 and abs(x["max"]-x["left"])<=2,(width,theme,x)
                page.screenshot(path=str(out/f"{width}-{theme}-cards.png"))
                if width<900:
                    toggle.click();assert not ca.is_visible() and not cv.is_visible()
                page.goto(origin+"/estatisticas.html?temporada=2026#stats/sim",wait_until="domcontentloaded")
                page.locator(".r6-simulator").wait_for(timeout=45000)
                if game and game.get("estado")=="pre" and all(x["jogos"]==37 for x in doc["standings"]):
                    eid=str(game["event_id"])
                    home=page.locator('input[data-sim='+json.dumps(eid)+'][data-side="0"]')
                    away=page.locator('input[data-sim='+json.dumps(eid)+'][data-side="1"]')
                    home.fill("1" if game["mandante"]["nome"]=="Grêmio" else "0")
                    away.fill("1" if game["visitante"]["nome"]=="Grêmio" else "0")
                    page.locator('[data-hf2-uncertain]').wait_for(timeout=10000)
                    assert "critério disciplinar" in page.locator('[data-hf2-uncertain]').inner_text()
                    assert page.locator('tr[data-club="Grêmio"][data-hf2-tie="disciplina"]').count()==1
                    assert page.locator('tr[data-club="Mirassol"][data-hf2-tie="disciplina"]').count()==1
                # Real click, not just the existence of the simulator. Retain full
                # and partial manual guesses, then verify all remaining modals.
                eligible=[g for g in games if g["estado"]=="pre" and not g.get("adiado") and not g.get("data_definir")]
                if eligible:
                    page.get_by_role("button",name="Limpar palpites",exact=True).click()
                    page.locator(".r6-simulator").wait_for(timeout=45000)
                    first=eligible[0];fid=str(first["event_id"])
                    page.locator('input[data-sim='+json.dumps(fid)+'][data-side="0"]').fill("7")
                    if len(eligible)>1:
                        sid=str(eligible[1]["event_id"])
                        page.locator('input[data-sim='+json.dumps(sid)+'][data-side="0"]').fill("8")
                        page.locator('input[data-sim='+json.dumps(sid)+'][data-side="1"]').fill("0")
                    page.get_by_role("button",name="Preencher com AF",exact=True).click()
                    page.locator("#r5-sim-count").filter(has_text=f"{len(eligible)}/{len(eligible)}").wait_for(timeout=45000)
                    for i,g in enumerate(eligible):
                        key=(g["rodada"],g["mandante"]["nome"],g["visitante"]["nome"])
                        modal=expected[key]["placar_modal"]
                        eid=str(g["event_id"])
                        want=(7,modal["visitante"]) if i==0 else (8,0) if i==1 else (modal["mandante"],modal["visitante"])
                        for side,val in enumerate(want):
                            assert page.locator('input[data-sim='+json.dumps(eid)+'][data-side="'+str(side)+'"]').input_value()==str(val),(width,theme,eid,side)
                    page.reload(wait_until="domcontentloaded")
                    page.locator("#r5-sim-count").filter(has_text=f"{len(eligible)}/{len(eligible)}").wait_for(timeout=45000)
                    assert page.locator('input[data-sim='+json.dumps(fid)+'][data-side="0"]').input_value()=="7"
                assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),(width,theme,"sim overflow")
                assert not errors,(width,theme,errors)
                page.screenshot(path=str(out/f"{width}-{theme}-sim.png"))
                if eligible:
                    page.goto(origin+"/estatisticas.html?temporada=2026#games/next",wait_until="domcontentloaded")
                    page.locator(".ux-match").first.wait_for(timeout=45000)
                    for g in eligible:
                        eid=str(g["event_id"]);card=page.locator('[data-match-id='+json.dumps(eid)+']')
                        assert card.locator("[data-match-prob]").count()==3,(width,theme,eid)
                        row=expected[(g["rodada"],g["mandante"]["nome"],g["visitante"]["nome"])]
                        for side in ("mandante","empate","visitante"):
                            assert card.locator('[data-match-prob='+side+'] strong').inner_text()==row["exibicao"][side]
                    assert not errors,(width,theme,errors)
                page.close();count+=2
        browser.close()
    assert count==40
    print("SC-HF3 BROWSER PASS: 20 viewport/theme combinations; real AF fill, exact modals, manual guesses and reload persistence")
    print("SC-HF2 BROWSER PASS: 20 viewport/theme combinations; 40 screenshots; CBF CA/CV, mobile expansion and conditional simulator")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--site-root",type=Path);p.add_argument("--output",type=Path,required=True);a=p.parse_args()
    if a.site_root:
        handler=functools.partial(http.server.SimpleHTTPRequestHandler,directory=str(a.site_root))
        server=http.server.ThreadingHTTPServer(("127.0.0.1",0),handler)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:run("http://127.0.0.1:"+str(server.server_port),a.output)
        finally:server.shutdown()
    else:run(HOST,a.output)
