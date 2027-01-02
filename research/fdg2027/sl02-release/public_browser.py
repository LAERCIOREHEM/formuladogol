"""First visual activation: fail-closed schedule guard and real browser smoke.
Only reads public static assets from the FDG domain; no provider collection,
push, analytics, write requests or external APIs.
"""
import argparse,asyncio,json,time
from datetime import datetime,timedelta
from pathlib import Path
from urllib.request import Request,urlopen
from urllib.parse import urlparse
from zoneinfo import ZoneInfo
HOST="https://formuladogol.com.br"
TZ=ZoneInfo("America/Sao_Paulo")
LABELS=["Estatísticas","Jogos","Ao vivo","Análises","Clubes","Mais"]
ICONS=["📊","⚽","🔴","📰","🛡️","☰"]
def read(path):
    req=Request(HOST+path+"?sl02_preflight="+str(int(time.time())),headers={"Cache-Control":"no-cache","User-Agent":"FDG-SL02-Release/1.0"})
    with urlopen(req,timeout=20) as r:return json.load(r)
def date(v):
    d=datetime.fromisoformat(v.replace("Z","+00:00"))
    return d.astimezone(TZ) if d.tzinfo else d.replace(tzinfo=TZ)
def guard(agenda,games,af,now,margin=75):
    assert af["concluidos"]+af["restantes"]==380
    assert len(games["jogos"])==af["restantes"],"Current schedule/AF mismatch"
    assert agenda["integridade_continental"]["status"]=="ok"
    assert date(agenda["periodo"]["inicio"])<=now<=date(agenda["periodo"]["fim"])
    upcoming=[]
    for g in agenda["jogos"]+games["jogos"]:
        assert g.get("estado") not in ("in","live","halftime"),"Live game: "+str(g.get("event_id"))
        if g.get("concluido") is True or g.get("estado")=="post" or g.get("adiado") is True or g.get("data_definir") is True:continue
        d=date(g["data_iso"])
        assert d>now,"Unresolved kickoff already elapsed: "+str(g.get("event_id"))
        upcoming.append(d)
    nxt=min(upcoming) if upcoming else None
    if nxt:assert nxt-now>=timedelta(minutes=margin),"Insufficient safe window: "+nxt.isoformat()
    return {"now":now.isoformat(),"next_kickoff":nxt.isoformat() if nxt else None,"margin_minutes":margin,"finals":af["concluidos"],"remaining":af["restantes"],"live":0}
def reconcile_certified_public_final(agenda, games, now, root):
    """Only reconcile the specific stale public FINAL against documentary and AF proof.
    Never ignore another overdue or live fixture, and never mutate public data."""
    eid="401912519"
    pending=[g for g in agenda["jogos"] if str(g.get("event_id"))==eid and not g.get("concluido") and g.get("estado")!="post"]
    if not pending:return agenda
    assert len(pending)==1 and pending[0].get("estado")=="pre" and date(pending[0]["data_iso"])<now
    assert not any(str(g.get("event_id"))==eid for g in games["jogos"])
    def local(path):return json.loads((root/path).read_text(encoding="utf-8"))
    snap=local("dados-br/competicoes-af-previsao/libertadores.json")
    e=[g for g in snap["eventos"] if str(g["event_id"])==eid]
    assert len(e)==1
    e=e[0]
    assert e["concluido"] is True and e["estado"]=="post" and e["fase_ordem"]==900
    assert e["mandante"]["espn_id"]=="2029" and e["visitante"]["espn_id"]=="8"
    assert (e["mandante"]["placar"],e["visitante"]["placar"],e["vencedor"])==(1,0,"Palmeiras")
    assert len(set(e["fonte_final_documental"].values()))==2
    assert date(e["data_iso"])==date(pending[0]["data_iso"])
    prob=local("dados-br/probabilidades-brasileirao.json")
    audit=local("dados-br/auditoria-probabilidades.json")
    assert prob["simulacao"]["quantidade"]==2000000 and len(prob["clubes"])==20
    # Audit and public payload share the complete input fingerprint, not a
    # duplicated continental hash field (which is absent from the audit schema).
    assert prob["hash_entrada"]==audit["hash_entrada"]
    assert len(prob["hash_entrada"])==64
    assert audit["simulacao"]["quantidade"]==2000000
    assert audit["integridade"]["partidas_2026_concluidas"]==prob["base_corrente"]["partidas_concluidas"]
    assert audit["integridade"]["partidas_2026_restantes"]==prob["base_corrente"]["partidas_restantes"]
    assert audit["integracao_continental"]["competicoes"]["libertadores"]["campeao"]=="Palmeiras"
    b=next(c for c in prob["clubes"] if c["clube"]=="Bahia")
    assert b["probabilidades_detalhes"]["libertadores"]["certeza_estrutural"] is True
    assert b["probabilidades_pct"]["libertadores"]==100 and b["probabilidades_pct"]["sul_americana"]==0
    local_agenda=local("dados-br/agenda-clubes-br.json")
    assert not any(str(g.get("event_id"))==eid and not g.get("concluido") and g.get("estado")!="post" for g in local_agenda["jogos"])
    print("CF-R2: reconciled exact stale public final against certified local FINAL",flush=True)
    return {**agenda,"jogos":[g for g in agenda["jogos"] if g is not pending[0]]}
def reconcile_certified_league_finals(agenda,games,af,public_results,local_results,local_games,local_agenda,local_af,now):
    """Resolve obsolete public PRE only from the candidate's complete, verified FINAL archive."""
    from visual_guard import verify_data
    verify_data(public_results,local_results,af,local_af)
    assert len(games["jogos"])==af["restantes"],"Original public AF/calendar mismatch"
    final={str(x["event_id"]):x for x in local_results["resultados"]}
    old_final={str(x["event_id"]) for x in public_results["resultados"]}
    pending={str(x["event_id"]) for x in local_games["jogos"]}
    assert not set(final)&pending
    assert len(final)+len(pending)==380
    def name(x,side):
        v=x.get(side)
        return str(v.get("nome") if isinstance(v,dict) else v or "").strip()
    def validate(row):
        eid=str(row.get("event_id"))
        f=final[eid]
        assert row.get("estado")=="pre" and date(row["data_iso"])<now
        assert f["estado"]=="post" and f.get("finalizado_em")
        assert date(f["finalizado_em"])<=now
        assert date(row["data_iso"])==date(f["data_iso"]), "Divergent kickoff for "+eid
        assert all(name(row,s) and name(row,s)==name(f,s) for s in ("mandante","visitante")), "Divergent teams for "+eid
        assert all(isinstance(f.get(k),int) and f[k]>=0 for k in ("placar_mandante","placar_visitante"))
        assert eid not in pending
        assert not any(str(g.get("event_id"))==eid and g.get("estado")!="post" and not g.get("concluido") for g in local_agenda["jogos"])
    removed=set()
    for row in games["jogos"]:
        eid=str(row.get("event_id"))
        if eid in final and eid not in old_final:
            validate(row);removed.add(eid)
    assert len(removed)<=local_af["concluidos"]-af["concluidos"]
    for row in agenda["jogos"]:
        eid=str(row.get("event_id"))
        if eid in removed:validate(row)
    if removed:print("CF-R2 reconciled certified domestic FINALs:",sorted(removed),flush=True)
    return ({**agenda,"jogos":[g for g in agenda["jogos"] if str(g.get("event_id")) not in removed]},
            {**games,"jogos":[g for g in games["jogos"] if str(g.get("event_id")) not in removed]},
            {**af,"concluidos":af["concluidos"]+len(removed),"restantes":af["restantes"]-len(removed)})
def preflight(root=None):
    now=datetime.now(TZ)
    agenda=read("/dados-br/agenda-clubes-br.json");games=read("/jogos.json");af=read("/dados-br/af-core-manifest.json")
    if root is not None:
        agenda=reconcile_certified_public_final(agenda,games,now,root)
        # Also require the candidate's own schedule to be safe and coherent.
        local=lambda path:json.loads((root/path).read_text(encoding="utf-8"))
        lp=local("dados-br/probabilidades-brasileirao.json")
        base=lp["base_corrente"]
        lf=local("dados-br/af-core-manifest.json")
        if lf.get("forecast_state")!="FROZEN":
            lf={"concluidos":base["partidas_concluidas"],"restantes":base["partidas_restantes"],"calculado_em":lp["calculado_em"]}
        audit=local("dados-br/auditoria-probabilidades.json")
        assert lp["hash_entrada"]==audit["hash_entrada"]
        assert lp["simulacao"]["quantidade"]==2000000 and len(lp["clubes"])==20
        la=local("dados-br/agenda-clubes-br.json");lg=local("jogos.json")
        guard(la,lg,lf,now)
        agenda,games,af=reconcile_certified_league_finals(agenda,games,af,read("/resultados.json"),local("resultados.json"),lg,la,lf,now)
    result=guard(agenda,games,af,now)
    print("SL02 SAFE WINDOW PASS",json.dumps(result),flush=True)
def selftest():
    now=date("2026-11-26T18:00:00-03:00")
    a={"periodo":{"inicio":"2026-11-26T00:00:00-03:00","fim":"2026-12-31T23:59:59-03:00"},"integridade_continental":{"status":"ok"},"jogos":[]}
    f={"concluidos":379,"restantes":1}
    game={"event_id":"fixture","data_iso":"2026-11-26T20:00","estado":"pre"}
    assert guard(a,{"jogos":[game]},f,now)["live"]==0
    for g in (dict(game,estado="in"),dict(game,data_iso="2026-11-26T18:30"),dict(game,data_iso="2026-11-26T17:59")):
        try:guard(a,{"jogos":[g]},f,now)
        except AssertionError:pass
        else:raise AssertionError("Unsafe kickoff allowed")
    # Exact domestic PRE->FINAL proof, and rejection of wrong teams or live state.
    from copy import deepcopy
    rows=[{"event_id":str(i),"placar_mandante":0,"placar_visitante":0} for i in range(379)]
    prev={"resultados":rows}
    pending={"event_id":"fixture","estado":"pre","data_iso":"2026-11-26T15:00","mandante":{"nome":"A"},"visitante":{"nome":"B"}}
    result={**pending,"estado":"post","finalizado_em":"2026-11-26T17:00:00-03:00","placar_mandante":1,"placar_visitante":2}
    oldaf={"concluidos":379,"restantes":1,"calculado_em":"2026-11-26T14:00:00-03:00"}
    newaf={"concluidos":380,"restantes":0,"calculado_em":"2026-11-26T17:30:00-03:00"}
    ar={**a,"jogos":[pending]}
    rr={"resultados":rows+[result]}
    aa,gg,ff=reconcile_certified_league_finals(ar,{"jogos":[pending]},oldaf,prev,rr,{"jogos":[]},a,newaf,now)
    assert not gg["jogos"] and ff["concluidos"]==380 and not aa["jogos"]
    for bad in ({**pending,"estado":"in"},{**pending,"mandante":{"nome":"X"}},{**pending,"data_iso":"2026-11-26T15:30"}):
        try:reconcile_certified_league_finals(ar,{"jogos":[bad]},oldaf,prev,rr,{"jogos":[]},a,newaf,now)
        except AssertionError:pass
        else:raise AssertionError("Invalid FINAL reconciliation accepted")
    print("SL02 schedule guard fixture PASS")
async def assert_r8_season_link(page):
    assert await page.get_by_text("2026 · Vigente",exact=True).count()==1
    link=page.get_by_role("link",name="2027 · Clubes confirmados",exact=True)
    assert await link.count()==1
    assert await link.get_attribute("href")=="/estatisticas.html#stats/table/2027-b"
    assert await link.is_visible()
    await assert_r9_season_state(page,'2026')
    return link

async def assert_r9_season_state(page,year):
    selected=page.locator(".season-line [aria-current=true]")
    assert await selected.count()==1
    assert await selected.get_attribute("data-season")==year
    assert await selected.evaluate("e=>e.classList.contains('season-active')")
    assert await page.locator(".season-line .season-active").count()==1
    assert await page.locator(".r1-division button").count()==(2 if year=="2027" else 1)

async def assert_r9_crests(page,panel):
    await assert_r9_season_state(page,'2027')
    await page.wait_for_function("""()=>{const rows=[...document.querySelectorAll('.r8-member[data-r8-member]')];return rows.length>0&&rows.every(row=>{const i=row.querySelector('img[data-r9-crest]');return i&&i.complete&&i.naturalWidth>0&&i.naturalHeight>0})}""",timeout=30000)
    rows=await panel.locator("[data-r8-member]").evaluate_all("""es=>es.map(e=>({name:e.dataset.r8Member,src:e.querySelector('img[data-r9-crest]').getAttribute('src')}))""")
    ids=await page.evaluate("""async()=>{const r=await fetch('/sl02/club-identity.json');if(!r.ok)throw Error('identity');return (await r.json()).clubes}""")
    assert len(ids)==40 and len({c["id"] for c in ids})==40
    by={c["nome"]:c["escudo"] for c in ids}
    assert all(row["src"]==by[row["name"]] and row["src"].startswith("/sl02/crests/") for row in rows)
    assert len({row["src"] for row in rows})==len(rows)
    assert await panel.locator(".r8-pending img").count()==0

async def assert_r8_public_preview(page, source, out, width):
    # Independent expectations from the published 2026 structural proof.
    safe={c["clube"] for c in source["clubes"] if c["probabilidades_detalhes"]["rebaixamento"]["impossivel_estruturalmente"] is True}
    down={c["clube"] for c in source["clubes"] if c["probabilidades_detalhes"]["rebaixamento"]["certeza_estrutural"] is True}
    assert len(safe)<=16 and len(down)<=4 and not safe&down
    factual=await page.evaluate("""async()=>{const r=await fetch('/tabela.json',{cache:'no-cache'});if(!r.ok)throw Error('final standings');return (await r.json()).tabela}""")
    if len(factual)==20 and all(x["jogos"]==38 for x in factual):
        ordered=sorted(factual,key=lambda x:x["pos"])
        safe={x["time"] for x in ordered[:16]};down={x["time"] for x in ordered[16:]}
    stay_b={"Atlético-GO","Athletic","Botafogo-SP","Ceará","CRB","Criciúma","Cuiabá","Goiás","Náutico","Operário-PR","São Bernardo","Sport"}
    from_c={"Ferroviária","Inter de Limeira","Maringá","Santa Cruz"}
    from_b={"Novorizontino","Juventude","Fortaleza","Vila Nova"}
    await (await assert_r8_season_link(page)).click()
    await page.wait_for_url("**/*#stats/table/2027-b")
    for div,expected in (("B",stay_b|from_c|down),("A",from_b|safe)):
        if div=="A":
            await page.get_by_role("button",name="Série A · 2027",exact=True).click()
            await page.wait_for_url("**/*#stats/table/2027-a")
        panel=page.locator(f"[data-r8-division={div}]")
        await panel.wait_for(timeout=30000)
        assert await panel.locator("[data-r8-member]").count()==len(expected)
        actual=set(await panel.locator("[data-r8-member]").evaluate_all("es=>es.map(e=>e.dataset.r8Member)"))
        assert actual==expected,(div,sorted(actual^expected))
        assert await panel.locator(".r8-pending").count()==20-len(expected)
        if len(expected)==20:
            assert await panel.get_attribute("data-sc-final-composition")=="true"
            assert await panel.locator("tbody tr").count()==20
            assert await panel.locator("tbody td").evaluate_all("es=>es.every(e=>e.textContent==='0')")
        assert await panel.locator("progress").get_attribute("value")==str(len(expected))
        assert await page.get_by_role("tab").count()==1
        assert await page.locator(".hf-standings").count()==0
        await assert_r9_crests(page,panel)
        assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
        await page.screenshot(path=str(out/f"producao-{width}-serie-{div.lower()}-2027.png"))
    await page.get_by_role("link",name="2026 · Vigente",exact=True).click()
    await page.wait_for_url("**/*#stats/table")
    await page.locator("#fdg-main[aria-busy=false] tbody tr[data-club]").nth(19).wait_for()
    assert await page.locator("tbody tr[data-club]").count()==20
    assert await page.get_by_role("tab").count()==6
    await assert_r9_season_state(page,"2026")
    return {"serie_a":len(from_b|safe),"serie_b":len(stay_b|from_c|down)}

async def assert_r8_public_score(page,out,width):
    await page.get_by_role("tab",name="Desempenho",exact=True).click()
    await page.get_by_role("button",name="Comparar clubes",exact=True).click(timeout=30000)
    await page.locator(".r8-compare-card").nth(1).wait_for()
    rank=await page.evaluate("""async()=>{const r=await fetch('/dados-br/ranking-desempenho.json',{cache:'no-cache'});if(!r.ok)throw Error('AF-Score public');return (await r.json()).ranking}""")
    assert len(rank)==20
    by={r["time"]:r for r in rank}
    first_two=set(await page.locator(".r8-compare-card").evaluate_all("es=>es.map(e=>e.dataset.r8Club)"))
    assert len(first_two)==2
    third=next(c["time"] for c in rank if c["time"] not in first_two)
    await page.locator("select[data-change=r8Compare3]").select_option(third)
    await page.locator(".r8-compare-card").nth(2).wait_for()
    cards=await page.locator(".r8-compare-card").all()
    assert len(cards)==3
    for card in cards:
        name=await card.get_attribute("data-r8-club")
        metrics=await card.locator("[data-r8-metric]").all()
        assert len(metrics)==6
        for metric in metrics:
            key=await metric.get_attribute("data-r8-metric")
            assert float(await metric.locator("[data-rating]").get_attribute("data-rating"))==by[name][key]
    assert await page.locator(".r8-history svg polyline").count()==3
    assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    await page.screenshot(path=str(out/f"producao-{width}-af-score-comparacao.png"))
    await page.get_by_role("button",name="Fechar comparação").click()
    await page.get_by_role("button",name="Comparar clubes",exact=True).wait_for()
    await page.get_by_role("tab",name="Classificação",exact=True).click()
    await page.locator("#fdg-main[aria-busy=false] tbody tr[data-club]").nth(19).wait_for()
    return {"clubs":3,"metrics":18}

async def assert_r9_thresholds(page, source, out, width):
    goals=("titulo","libertadores","sul_americana_ou_melhor","permanencia")
    h=await page.evaluate("""async()=>{const r=await fetch('/dados-br/probabilidades-por-pontuacao.json',{cache:'no-cache'});if(!r.ok)throw Error('patamares '+r.status);return r.json()}""")
    assert h["hash_entrada"]==source["hash_entrada"] and h["simulacoes"]==2000000
    panel=page.locator("#r9-thresholds[data-r9-status=ok]")
    await panel.wait_for()
    assert await panel.locator("tr[data-r9-level]").count()==11
    assert await panel.locator("details").evaluate("(e)=>!e.open")
    await panel.locator("summary").click()
    assert await panel.locator("details").evaluate("(e)=>e.open")
    for row in h["niveis"]:
        selector=panel.locator(f'tr[data-r9-level="{row["probabilidade_pct"]:g}"]')
        for key in goals:
            expected="" if row[key] is None else str(row[key])
            assert await selector.locator(f'[data-r9-target="{key}"]').get_attribute("data-points")==expected
    assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1"),await page.evaluate("""()=>({viewport:innerWidth,document:document.documentElement.scrollWidth,overflow:[...document.querySelectorAll("#r9-thresholds,#r9-thresholds *")].filter(e=>e.getBoundingClientRect().right>innerWidth+1&&!e.closest(".r9-table-scroll")).map(e=>[e.tagName,e.className,e.getBoundingClientRect().right])})""")
    await page.screenshot(path=str(out/f"r9-{width}-patamares.png"))
    await panel.locator("summary").click()
    return h

async def assert_r9_team_needs(page,source,h,out,width):
    panel=page.locator("#r9-team-needs[data-r9-status=ok]")
    await panel.wait_for()
    goals=(("titulo","campeao",False),("libertadores","libertadores",False),("sul_americana_ou_melhor","sem_competicao_continental",True),("permanencia","rebaixamento",True))
    assert await panel.locator("select[data-change=r9Club] option").count()==20
    assert await panel.locator("select[data-change=r9Level] option").count()==11
    # Exercise title winner, relegated club and an open contest (not hardcoded scores).
    clubs=source["clubes"]
    chosen=[clubs[0],next(c for c in clubs if c["probabilidades_detalhes"]["rebaixamento"]["certeza_estrutural"]),next(c for c in clubs if not c["probabilidades_detalhes"]["rebaixamento"]["certeza_estrutural"] and not c["probabilidades_detalhes"]["rebaixamento"]["impossivel_estruturalmente"])]
    for c,level in zip(chosen,(90,50,99.9)):
        await panel.locator("select[data-change=r9Club]").select_option(c["clube"])
        await panel.locator("[data-r9-club]").wait_for()
        await panel.locator("select[data-change=r9Level]").select_option(str(level))
        await panel.locator("[data-r9-club]").wait_for()
        info=panel.locator("[data-r9-club]")
        assert await info.get_attribute("data-r9-club")==c["clube"]
        points=c["pontos_atuais"]; remaining=38-c["jogos_atuais"]
        assert int(await info.get_attribute("data-r9-current"))==points
        assert int(await info.get_attribute("data-r9-remaining"))==remaining
        row=next(x for x in h["niveis"] if x["probabilidade_pct"]==level)
        for key,detail,invert in goals:
            card=panel.locator(f'[data-r9-goal="{key}"]')
            proof=c["probabilidades_detalhes"][detail]
            certain=proof["certeza_estrutural"]; impossible=proof["impossivel_estruturalmente"]
            expected_proof="certain" if (impossible if invert else certain) else "impossible" if (certain if invert else impossible) else "open"
            assert await card.get_attribute("data-proof")==expected_proof
            chance=100-proof["percentual_estimado"] if invert else proof["percentual_estimado"]
            assert abs(float(await card.get_attribute("data-chance"))-chance)<1e-8
            target=row[key]
            assert await card.locator("[data-r9-points]").get_attribute("data-r9-points")==("" if target is None else str(target))
            if target is not None:
                gap=max(0,target-points)
                possible=any(3*w+e>=gap for w in range(remaining+1) for e in range(remaining-w+1))
                expected_status="reached" if gap==0 else "reachable" if possible else "unreachable"
                assert int(await card.get_attribute("data-gap"))==gap
                assert await card.get_attribute("data-gap-status")==expected_status
    assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
    await page.screenshot(path=str(out/f"r9-{width}-objetivos.png"))
    return {"levels":11,"threshold_cells":44,"clubs_tested":3,"goals_tested":12}

async def browser(out,expected_app_version='fdg-2027-r2-app-v1'):
    from playwright.async_api import async_playwright
    from qa import MEASURE,live_layout,display_probability,player_totals,player_key,match_header,normalize_space,desktop_probability_density,single_masthead,footer_journey
    from overlay import fact_value,valid_highlight
    out.mkdir(parents=True,exist_ok=True)
    evidence=[]
    async with async_playwright() as p:
        b=await p.chromium.launch()
        for width,mobile in ((1440,False),(390,True),(320,True)):
            errors=[]
            ctx=await b.new_context(viewport={"width":width,"height":900},is_mobile=mobile,has_touch=mobile,device_scale_factor=1,service_workers="block")
            async def route(r):
                if r.request.url.startswith(HOST+"/") and r.request.method in ("GET","HEAD"):await r.continue_()
                else:await r.abort()
            await ctx.route("**/*",route)
            page=await ctx.new_page()
            page.on("pageerror",lambda e:errors.append(str(e)))
            await page.goto(HOST+"/?sl02_live="+str(int(time.time())),wait_until="domcontentloaded",timeout=35000)
            await page.locator("#fdg-main[aria-busy=false]").wait_for(timeout=30000)
            assert urlparse(page.url).hostname=="formuladogol.com.br"
            assert await page.locator("#fdg-main h1").text_content()!="Dados indisponíveis"
            assert await page.locator(".fdg-nav").count()==1
            # Validate the actual home/PWA route against the published lifecycle before
            # exercising the historical probability interface. Never infer finality
            # from a hash alone, or skip the historical regression suite.
            lifecycle=await page.evaluate("""async()=>{const r=await fetch('/dados-br/season-lifecycle.json',{cache:'no-store'});if(!r.ok)throw Error('lifecycle '+r.status);return r.json()}""")
            assert lifecycle["display_default"] in (2026,2027)
            assert lifecycle["finals"]+lifecycle["remaining"]==380
            if lifecycle["display_default"]==2027:
                assert lifecycle["finals"]==380 and lifecycle["remaining"]==0
                assert lifecycle["official_reconciled"] or lifecycle["sporting_release"]
                assert urlparse(page.url).fragment=="stats/table/2027-a"
                panel=page.locator('[data-sc-final-composition=true][data-r8-division=A]')
                await panel.wait_for(timeout=30000)
                assert await panel.locator("[data-r8-member]").count()==20
                assert await panel.locator("tbody tr").count()==20
                assert await panel.locator("tbody td").evaluate_all("es=>es.every(e=>e.textContent==='0')")
                await assert_r9_crests(page,panel)
                await page.screenshot(path=str(out/f"producao-{width}-entrada-2027.png"))
            else:
                assert urlparse(page.url).fragment in ("","stats/prob")
                await assert_r8_season_link(page)
            await page.goto(HOST+"/estatisticas.html#stats/prob",wait_until="domcontentloaded",timeout=35000)
            await page.locator("#fdg-main[aria-busy=false]").wait_for(timeout=30000)
            await page.locator(".hf-matrix").wait_for(timeout=30000)
            m=await page.evaluate(MEASURE)
            if not mobile:
                artwork=await page.locator(".brandline").evaluate("(e)=>({ratio:e.querySelector(\'img\').getBoundingClientRect().width/e.getBoundingClientRect().width,fit:getComputedStyle(e.querySelector(\'img\')).objectFit})")
                assert artwork["ratio"]>=.80 and artwork["fit"]=="fill",artwork
            assert m["columns"]==(3 if mobile else 6)
            assert m["client"]==width and m["scroll"]<=m["client"]+1 and m["navScroll"]<=m["navClient"]+1
            assert m["active"]==1 and m["visibleMenus"]==1
            assert [x["text"] for x in m["labels"]]==LABELS and [x["icon"] for x in m["labels"]]==ICONS
            assert all(x["inside"] and x["above"] for x in m["labels"])
            await assert_r8_season_link(page)
            # R1: confirm the actual public revision, responsive default and original AF values.
            assert await page.locator('script[src="/sl02/app.js?v='+expected_app_version+'"]').count()==1
            assert await page.locator("#sl02-pulse-details").count()==1
            assert not await page.locator("#sl02-pulse-details").evaluate("(e)=>e.open")
            assert not await page.locator("#sl02-freshness").is_visible()
            assert not await page.locator("#r1-prob-legend").evaluate("(e)=>e.open")
            assert not await page.locator(".prob-metrics").count()
            assert await page.get_by_role("tab").count()==6
            source=await page.evaluate("""async()=>{const r=await fetch('/dados-br/probabilidades-brasileirao.json',{cache:'no-cache'});if(!r.ok)throw Error('AF public '+r.status);return r.json()}""")
            assert source["temporada"]==2026 and "1.3" in source["versao_modelo"] and source["simulacao"]["quantidade"]==2000000
            indicators=["campeao","g4","g6","libertadores","sul_americana","sem_competicao_continental","rebaixamento"]
            expected={c["clube"]:{k:display_probability(c["probabilidades_detalhes"][k]) for k in indicators} for c in source["clubes"]}
            assert len(expected)==20
            default="Comparativa"
            assert await page.get_by_role("button",name=default,exact=True).get_attribute("aria-pressed")=="true"
            density=await page.locator(".hf-table-scroll").first.evaluate("(e)=>({top:e.getBoundingClientRect().top,first:e.querySelector('tbody tr').getBoundingClientRect().bottom,viewport:innerHeight,width:e.clientWidth,scroll:e.scrollWidth,pulse:document.querySelector('#sl02-pulse').getBoundingClientRect().height})")
            assert density["first"]<=density["viewport"],density
            if mobile:
                assert density["scroll"]>density["width"],density
                assert await page.locator(".hf-matrix .heat-cell").count()==140
                await page.screenshot(path=str(out/f"producao-{width}-comparativa-padrao.png"))
                await page.get_by_role("button",name="Compacta",exact=True).click()
                await page.locator("#fdg-main[aria-busy=false]").wait_for()
                compact_bounds=await page.locator(".r1-compact-scroll").evaluate("(e)=>({width:e.clientWidth,scroll:e.scrollWidth})")
                assert compact_bounds["scroll"]<=compact_bounds["width"]+1,compact_bounds
                compact=await page.locator(".r1-compact tbody tr[data-prob-club]").evaluate_all("(rows)=>Object.fromEntries(rows.map(r=>[r.dataset.probClub,r.querySelector('.heat-cell').textContent]))")
                selected=await page.locator("select[data-change=indicator]").input_value()
                assert compact=={k:v[selected] for k,v in expected.items()}
            await page.screenshot(path=str(out/f"producao-{width}-probabilidades.png"))
            await page.locator("#sl02-pulse-details summary").click()
            assert await page.locator("#sl02-pulse .fdg-pulse-grid").is_visible()
            await page.locator("#sl02-pulse-details summary").click()
            await page.get_by_role("button",name="Comparativa",exact=True).click()
            await page.locator("#fdg-main[aria-busy=false]").wait_for()
            assert await page.locator(".hf-matrix tbody tr").count()==20
            assert await page.locator(".hf-matrix .heat-cell").count()==140
            if not mobile:await desktop_probability_density(page)
            actual=await page.locator(".hf-matrix tbody tr").evaluate_all("(rows)=>Object.fromEntries(rows.map(r=>[r.dataset.probClub,Object.fromEntries([...r.querySelectorAll('.heat-cell')].map(c=>[c.dataset.indicator,c.textContent]))]))")
            assert actual==expected,"Public AF comparison values differ from source"
            if mobile:
                await page.get_by_role("button",name="Compacta",exact=True).click()
                await page.locator("#fdg-main[aria-busy=false]").wait_for()
            await page.get_by_role("button",name="Alternar tema").click()
            assert await page.locator("html").get_attribute("data-theme")=="light"
            await page.evaluate("scrollTo(0,0)")
            await page.screenshot(path=str(out/f"producao-{width}-probabilidades-claro.png"))
            await page.get_by_role("button",name="Alternar tema").click()
            core=await page.evaluate("async()=>await (await fetch('/dados-br/af-core-manifest.json',{cache:'no-store'})).json()")
            frozen_advanced=core.get("forecast_state")=="FROZEN" and core["concluidos"]>core["forecast_concluded"]
            if frozen_advanced:
                assert await page.locator("#r9-thresholds[data-r9-status=unavailable]").count()==1
                r9_thresholds=None
            else:
                r9_thresholds=await assert_r9_thresholds(page,source,out,width)
            await page.get_by_role("tab",name="Classificação",exact=True).click()
            await page.wait_for_url("**/*#stats/table")
            await page.locator("#fdg-main[aria-busy=false] tbody tr[data-club]").nth(19).wait_for()
            assert await page.locator("tbody tr[data-club]").count()==20
            assert await page.locator(".hf-standings thead th").count()==12
            await page.screenshot(path=str(out/f"producao-{width}-classificacao.png"))
            if frozen_advanced:
                assert await page.locator("#r9-team-needs[data-r9-status=unavailable]").count()==1
                r9_objectives={"status":"frozen_archive"}
            else:
                r9_objectives=await assert_r9_team_needs(page,source,r9_thresholds,out,width)
            r8_preview=await assert_r8_public_preview(page,source,out,width)
            r8_score=await assert_r8_public_score(page,out,width)
            await page.get_by_role("tab",name="Simulador",exact=True).click()
            await page.locator(".r5-simulator").wait_for()
            assert await page.locator(".hf-standings tbody tr").count()==20
            assert await page.locator("#sl02-pulse [data-fdg-age]").count()==1
            await page.screenshot(path=str(out/f"producao-{width}-simulador.png"))
            await page.get_by_role("tab",name="Jogadores",exact=True).click()
            await page.locator("#fdg-main[aria-busy=false]").wait_for()
            leaders=await page.evaluate("async()=>{const r=await fetch('/dados-br/lideres-jogadores.json',{cache:'no-cache'});if(!r.ok)throw Error('public players '+r.status);return r.json()}")
            if await page.locator("body").get_attribute("data-fdg-afp-sha256"):
                assert await page.locator(".afp-ranking").count()==1
                ranking=await page.evaluate("async()=>{const r=await fetch('/sl02/af-player.json',{cache:'no-cache'});if(!r.ok)throw Error('AFP public');return r.json()}")
                assert ranking["publication"] in ("EXPERIMENTAL_DERIVED","CERTIFIED_DERIVED")
                assert await page.get_by_role("button",name="AF-Player",exact=True).get_attribute("aria-pressed")=="true"
                assert await page.locator(".afp-ranking tbody tr").count()==len(ranking["seasons"]["2026"]["rows"])
                from test_afp_real_browser import assert_index
                await assert_index(page,ranking["seasons"]["2026"]["rows"])
                await page.screenshot(path=str(out/f"producao-{width}-af-player.png"))
                if ranking["version"] in ("AFP-R5","AFP-R6"):
                    assert not await page.locator("select[data-change=afpMetric]").count()
                    await page.get_by_role("tab",name="Desempenho",exact=True).click()
                    await page.locator(".afp-club-switch").wait_for()
                    await page.get_by_role("button",name="AF-Squad",exact=True).click()
                    await page.locator(".afp-squad-table").wait_for()
                    from test_afp_real_browser import assert_squad
                    await assert_squad(page,ranking)
                    await page.get_by_role("button",name="Comparativo",exact=True).click()
                    await page.locator(".afp-squad-table").wait_for()
                    await assert_squad(page,ranking,True)
                    await page.screenshot(path=str(out/f"producao-{width}-af-squad.png"))
                    await page.get_by_role("tab",name="Jogadores",exact=True).click()
                    await page.locator(".afp-ranking").wait_for()
                await page.locator(".afp-player-name").first.click()
                await page.locator("#fdg-main[aria-busy=false]").wait_for()
                assert await page.locator(".afp-detail").count()==1
                await page.screenshot(path=str(out/f"producao-{width}-af-player-raiox.png"))
                await page.get_by_role("button",name="Artilharia",exact=True).click()
                await page.locator("#fdg-main[aria-busy=false]").wait_for()
            assert await page.locator(".ux-player-table tbody tr").count()==len(leaders["artilharia"])
            await page.get_by_role("button",name="Participações em gols",exact=True).click()
            await page.locator("#fdg-main[aria-busy=false]").wait_for()
            player_rows=await page.locator(".ux-player-table tbody tr").evaluate_all("(rows)=>rows.map(r=>({name:r.querySelector('.ux-player-name>strong').textContent,club:r.querySelector('.ux-player-name .team>span:last-child').textContent,values:[...r.querySelectorAll('td')].slice(1).map(t=>Number(t.textContent))}))")
            assert len(player_rows)==len(player_totals(leaders))
            assert {player_key(p["name"],p["club"]):tuple(p["values"]) for p in player_rows}==player_totals(leaders)
            await page.screenshot(path=str(out/f"producao-{width}-participacoes.png"))
            # Verify actual upcoming R38 channels and decoded logos on the public domain.
            agenda=await page.evaluate("""async()=>{const r=await fetch('/jogos.json',{cache:'no-cache'});if(!r.ok)throw Error('agenda');return (await r.json()).jogos}""")
            r38_expected={f"cbf-2026-{n}":channels for n,channels in [
                (371,["Premiere"]),(372,["Prime Video"]),(373,["GE TV","Globo","Premiere"]),
                (374,["Premiere"]),(375,["Premiere"]),(376,["Premiere","SporTV"]),
                (377,["Premiere"]),(378,["CazéTV","Premiere","Record"]),(379,["Premiere"]),(380,["Premiere"])]}
            r38_ids=[str(g["event_id"]) for g in agenda if str(g["event_id"]) in r38_expected and g.get("estado")!="post" and str(g.get("data_iso",""))[:16]=="2026-12-02T21:30"]
            if r38_ids:
                await page.goto(HOST+"/estatisticas.html#games/next",wait_until="domcontentloaded",timeout=35000)
                await page.locator("#fdg-main[aria-busy=false]").wait_for(timeout=30000)
                for mid in r38_ids:
                    card=page.locator(f'.ux-match[data-match-id="{mid}"]')
                    await card.wait_for()
                    actual=await card.locator(".r7-watch [data-channel]").evaluate_all("es=>es.map(e=>e.dataset.channel)")
                    assert sorted(actual)==sorted(r38_expected[mid]),(mid,actual)
                    assert await card.locator(".r7-watch-pending").count()==0
                    await card.locator(".r7-watch").scroll_into_view_if_needed()
                    await page.wait_for_function("""mid=>{const c=document.querySelector('.ux-match[data-match-id="'+mid+'"]');return [...c.querySelectorAll('.r7-watch [data-channel]')].every(e=>{const i=e.querySelector('img');return i&&i.complete&&i.naturalWidth>0&&i.getAttribute('src').startsWith('/img/broadcasters/')})}""",arg=mid,timeout=15000)
                for mid,channel,link in [("cbf-2026-372","Prime Video","https://www.primevideo.com/-/pt/detail/0ML6TW8BHXTXKOKL8Q2FT75LHS"),("cbf-2026-378","CazéTV","https://www.youtube.com/watch?v=djYK6lMheNs")]:
                    if mid in r38_ids:
                        assert await page.locator(f'.ux-match[data-match-id="{mid}"] [data-channel="{channel}"]').get_attribute("href")==link
                await page.screenshot(path=str(out/f"producao-{width}-r38-transmissoes.png"))
                print("R38 PUBLIC BROADCAST PASS",width,len(r38_ids),flush=True)
            # Public game-center certification, using the current published data.
            await page.goto(HOST+"/estatisticas.html#games/results",wait_until="domcontentloaded",timeout=35000)
            await page.locator("#fdg-main[aria-busy=false]").wait_for(timeout=30000)
            await page.locator(".ux-match[data-match-id]").first.wait_for(timeout=25000)
            source_data=await page.evaluate("""async()=>{const load=async p=>{const r=await fetch(p,{cache:'no-cache'});if(!r.ok)throw Error(p+' '+r.status);return r.json()};const [results,details,highlights,manual]=await Promise.all(['/resultados.json','/dados-br/jogos-detalhes.json','/dados-br/melhores-momentos.json','/dados-br/melhores-momentos-manual.json'].map(load));return {results:results.resultados,details:details.jogos,highlights:{...highlights.jogos,...manual.jogos}}}""")
            games_by_id={str(g["event_id"]):g for g in source_data["results"]}
            cards=await page.locator(".ux-match[data-match-id]").evaluate_all("""cards=>cards.map(c=>({id:c.dataset.matchId,score:c.querySelector('.score').textContent,facts:Object.fromEntries([...c.querySelectorAll('[data-match-fact]')].map(e=>[e.dataset.matchFact,e.textContent])),video:c.querySelector('.ux-video-actions a')?.getAttribute('href'),play:c.querySelector('[data-fdg-play]')?.dataset.fdgPlay,details:c.querySelector('.ux-match-primary')?.getAttribute('href')}))""")
            assert len(cards)==min(12,len(games_by_id))
            for card in cards:
                g=games_by_id[card["id"]];d=source_data["details"].get(card["id"],{});h=valid_highlight(g,source_data["highlights"].get(card["id"]))
                assert card["score"]==f'{g["placar_mandante"]} × {g["placar_visitante"]}'
                for k in ("publico","renda"):assert normalize_space(card["facts"][k])==normalize_space(fact_value(d.get(k),k=="renda"))
                if h:assert card["video"]==h["url"] and card.get("play")== (h["video_id"] if h.get("embeddable") is True else None)
                else:assert not card.get("video") and not card.get("play")
            assert not await page.locator(".ux-match iframe").count()
            await page.screenshot(path=str(out/f"producao-{width}-resultados.png"))
            detail=next(c["details"] for c in cards if c.get("details"))
            await page.goto(HOST+detail,wait_until="domcontentloaded",timeout=35000)
            await match_header(page,width)
            assert await page.locator(".ux-native-facts [data-match-fact]").count()==2
            assert await page.locator(".ux-native-video").count()==1
            await page.screenshot(path=str(out/f"producao-{width}-partida.png"))
            await single_masthead(page,"games")
            for side in (0,1):
                await page.locator(".game-side[href^='/clube/']").nth(side).click()
                await page.wait_for_url("**/clube/**")
                await single_masthead(page,"clubs")
                assert await page.locator(".club-hero-card").count()==1
                assert await page.locator(".club-nav").count()==1
                await page.screenshot(path=str(out/f"producao-{width}-clube-{side}.png"))
                await page.go_back(wait_until="domcontentloaded")
                await single_masthead(page,"games")
            await page.goto(HOST+"/clube/fluminense/",wait_until="domcontentloaded",timeout=35000)
            await single_masthead(page,"clubs")
            await page.screenshot(path=str(out/f"producao-{width}-fluminense.png"))
            await page.get_by_role("button",name="Alternar tema").click()
            await single_masthead(page,"clubs")
            await page.screenshot(path=str(out/f"producao-{width}-fluminense-tema-alternativo.png"))
            await page.get_by_role("button",name="Alternar tema").click()
            await page.goto(HOST+"/estatisticas.html#more",wait_until="domcontentloaded",timeout=35000)
            await page.locator(".r5-more-group").first.wait_for()
            assert await page.locator('a[href="/copa2026/"]').count()==1
            assert not await page.get_by_text("Simulador local").count()
            await page.screenshot(path=str(out/f"producao-{width}-mais.png"))
            await page.goto(HOST+"/estatisticas.html#more/museum",wait_until="domcontentloaded",timeout=35000)
            await page.locator(".r5-champion").wait_for()
            await page.screenshot(path=str(out/f"producao-{width}-museu.png"))
            footer=await footer_journey(page,HOST,out,width)
            await page.goto(HOST+"/agenda.html",wait_until="domcontentloaded",timeout=35000)
            await match_header(page,width)
            await page.locator(".agenda-game").first.wait_for(timeout=25000)
            assert await page.locator("#agenda-competition-filters button").count()>=1
            await page.screenshot(path=str(out/f"producao-{width}-agenda.png"))
            await page.goto(HOST+"/aovivo.html?sl02_hf2="+str(int(time.time())),wait_until="domcontentloaded",timeout=35000)
            await page.locator(".fdg-nav").wait_for(timeout=20000)
            await page.wait_for_timeout(350)
            live=await live_layout(page,width)
            await page.screenshot(path=str(out/f"producao-{width}-ao-vivo.png"))
            assert not errors,errors
            evidence.append({"viewport":width,"mobile_emulation":mobile,"url":page.url,"menu":m,"classificacao_clubes":20,"live_layout":live,"footer_masthead":footer,"default_view":default,"density":density,"af_values_verified":140,"r8_preview":r8_preview,"r8_score":r8_score,"r9_objectives":r9_objectives,"season":source["temporada"],"model":source["versao_modelo"],"finals":source["base_corrente"]["partidas_concluidas"],"errors":errors})
            await ctx.close()
        await b.close()
    (out/"public-browser.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf-8")
    print("SL02 REAL PUBLIC BROWSER PASS",json.dumps(evidence,ensure_ascii=False),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("action",choices=("self-test","preflight","browser"));p.add_argument("--output",type=Path);p.add_argument("--certified-recovery-root",type=Path)
    p.add_argument("--expected-app-version",default="fdg-2027-r2-app-v1")
    a=p.parse_args()
    assert __import__("re").fullmatch(r"[a-z0-9-]+",a.expected_app_version)
    if a.action=="self-test":selftest()
    elif a.action=="preflight":preflight(a.certified_recovery_root)
    else:asyncio.run(browser(a.output,a.expected_app_version))
