"""Offline browser checks for the 2027 presentation candidate, not production certification."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright, expect

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args): pass

TABS=['Probabilidades','Classificação','Simulador','Desempenho','Jogadores','Acurácia','Campeonato']
WIDTHS=(320,360,390,412,480,600,768,900,1024,1440)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--site-root',type=Path,required=True);ap.add_argument('--chromium');args=ap.parse_args()
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(args.site_root.resolve())))
    Thread(target=server.serve_forever,daemon=True).start();base=f'http://127.0.0.1:{server.server_port}'
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=args.chromium,args=['--no-sandbox'])
        errors=[];blocked=[];count=0
        for width in WIDTHS:
            for theme in ('light','dark'):
                p=b.new_page(viewport={'width':width,'height':900},service_workers='block')
                p.add_init_script("localStorage.setItem('fdg-sl02:theme',"+repr(theme)+")")
                p.route('**/*',lambda route:route.continue_() if route.request.url.startswith(base+'/') else (blocked.append(route.request.url),route.abort()))
                p.on('pageerror',lambda e:errors.append(str(e)))
                for division in ('a','b'):
                    p.goto(base+'/estatisticas.html?serie='+division.upper()+'#stats/table/2027-'+division,wait_until='domcontentloaded')
                    p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
                    assert p.locator('.fdg-nav a').count()==6
                    assert p.locator('.fdg-nav [data-section=live]').get_attribute('href').startswith('/aovivo.html')
                    assert p.locator('[data-sc-final-composition=true] tbody tr').count()==20
                    geometry=p.locator('.fdg27-table').evaluate("""t=>[...t.querySelectorAll('tbody tr')].every(r=>{const a=r.cells[0].getBoundingClientRect(),b=r.cells[1].getBoundingClientRect(),n=r.querySelector('.team').getBoundingClientRect();return n.right<=a.right+1&&a.right<=b.left+1})""")
                    assert geometry,(width,theme,division,'club overlaps statistics')
                    assert p.get_by_role('tab').all_inner_texts()==TABS
                    assert not p.evaluate('document.documentElement.scrollWidth>innerWidth+1'),(width,theme,division)
                    for name in TABS:
                        p.get_by_role('tab',name=name,exact=True).click()
                        expect(p.get_by_role('tab',name=name,exact=True)).to_have_attribute('aria-selected','true',timeout=25000)
                        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
                        assert not p.evaluate('document.documentElement.scrollWidth>innerWidth+1'),(width,theme,division,name)
                        count+=1
                p.close()
        p=b.new_page(viewport={'width':390,'height':900},service_workers='block')
        p.route('**/*',lambda route:route.continue_() if route.request.url.startswith(base+'/') else (blocked.append(route.request.url),route.abort()))
        p.on('pageerror',lambda e:errors.append(str(e)))
        # The historical desktop comparison retains its previously certified density.
        p.set_viewport_size({'width':1440,'height':900})
        p.goto(base+'/estatisticas.html?temporada=2026#stats/prob',wait_until='domcontentloaded')
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        p.get_by_role('button',name='Comparativa',exact=True).click()
        expect(p.locator('.hf-matrix .heat-cell')).to_have_count(140,timeout=25000)
        density=p.locator('.hf-matrix').evaluate('t=>({width:t.getBoundingClientRect().width,club:t.tBodies[0].rows[0].cells[0].getBoundingClientRect().width})')
        assert density['width']<=1281 and density['club']>=245,density
        p.set_viewport_size({'width':390,'height':900})
        p.goto(base+'/estatisticas.html?serie=A',wait_until='domcontentloaded')
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        expect(p.get_by_role('tab',name='Classificação',exact=True)).to_have_attribute('aria-selected','true')
        assert p.locator('.fdg-nav [data-section=stats]').get_attribute('href').endswith('#stats/table')
        p.get_by_role('tab',name='Probabilidades',exact=True).click()
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        p.locator('[data-ps-action=probClub][data-ps-value=bahia]').click()
        expect(p.get_by_label('Detalhes das probabilidades')).to_contain_text('Bahia')
        p.get_by_role('tab',name='Simulador',exact=True).click()
        expect(p.get_by_role('tab',name='Simulador',exact=True)).to_have_attribute('aria-selected','true',timeout=25000)
        expect(p.locator('.sim-match')).to_have_count(10,timeout=25000)
        assert p.locator('.sim-match input:disabled').count()==20
        p.select_option('[data-ps-change=simRound]','2')
        expect(p.locator('[data-ps-change=simRound]')).to_have_value('2')
        p.get_by_role('tab',name='Desempenho',exact=True).click()
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        p.get_by_role('button',name='Comparar clubes',exact=True).click()
        expect(p.get_by_label('Primeiro clube')).to_be_visible()
        p.select_option('[data-ps-change=compare1]','bahia')
        expect(p.get_by_label('Primeiro clube')).to_have_value('bahia')
        p.get_by_role('tab',name='Jogadores',exact=True).click()
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        p.get_by_role('button',name='AF-Player',exact=True).click()
        expect(p.locator('.ux-player-table')).to_contain_text('Amostra (min.)')
        p.goto(base+'/estatisticas.html?serie=A#campeonato',wait_until='domcontentloaded')
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        expect(p.get_by_role('tab',name='Campeonato',exact=True)).to_have_attribute('aria-selected','true')
        p.goto(base+'/estatisticas.html?serie=A#games/next',wait_until='domcontentloaded')
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        assert p.locator('[data-ps-fixture]').count()==10
        assert 'São Paulo' in p.locator('main').inner_text() and 'Bahia' in p.locator('main').inner_text()
        p.locator('[data-ps-fixture] summary').first.click()
        expect(p.locator('[data-ps-fixture] details').first).to_contain_text('Público e renda')
        expect(p.locator('[data-ps-fixture] details').first).to_contain_text('Melhores momentos')
        p.get_by_role('link',name='Abrir ficha da partida').first.click()
        expect(p.get_by_role('heading',name='Público e renda')).to_be_visible(timeout=25000)
        expect(p.get_by_role('heading',name='Melhores momentos')).to_be_visible()
        assert '0 × 0' not in p.locator('main').inner_text()
        p.get_by_role('link',name='Voltar aos jogos').click()
        expect(p.locator('[data-ps-fixture]')).to_have_count(10,timeout=25000)
        p.select_option('[data-ps-change=round]','')
        p.wait_for_function("document.querySelectorAll('[data-ps-fixture]').length===380")
        p.select_option('[data-ps-change=club]','bahia')
        p.wait_for_function("document.querySelectorAll('[data-ps-fixture]').length===38")
        p.goto(base+'/estatisticas.html?serie=A#clubs',wait_until='domcontentloaded')
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        p.locator('[data-ps-action=clubOpen][data-ps-value=bahia]').click()
        expect(p.locator('[data-ps-action=favorite]')).to_be_visible(timeout=25000)
        expect(p.get_by_role('heading',name='Elenco publicado')).to_be_visible()
        expect(p.get_by_role('heading',name='Mercado da Bola')).to_be_visible()
        assert p.locator('[data-ps-fixture]').count()==3
        p.locator('[data-ps-action=favorite]').click()
        expect(p.locator('[data-ps-action=favorite]')).to_have_text('Remover meu clube',timeout=25000)
        assert p.evaluate("localStorage.getItem('fdg-sl02:club')")=='Bahia'
        p.reload(wait_until='domcontentloaded')
        expect(p.locator('[data-ps-action=favorite]')).to_have_text('Remover meu clube',timeout=25000)
        p.locator('[data-ps-action=clubGames]').first.click()
        p.wait_for_function("document.querySelectorAll('[data-ps-fixture]').length===38")
        p.goto(base+'/estatisticas.html?serie=A#stats/players',wait_until='domcontentloaded')
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        p.locator('[data-division=B]').click()
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        expect(p.get_by_role('tab',name='Jogadores',exact=True)).to_have_attribute('aria-selected','true',timeout=25000)
        assert 'Série B' in p.locator('main').inner_text()
        p.locator('.brandline a').click()
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        expect(p.locator('[data-division=B]')).to_have_attribute('aria-current','true')
        p.goto(base+'/estatisticas.html?temporada=2026#stats/table',wait_until='domcontentloaded')
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        assert '380/380' in p.locator('main').inner_text() and '82' in p.locator('main').inner_text()
        expect(p.locator('.fdg-history-label')).to_be_visible(timeout=25000)
        assert p.locator('.season-line [aria-current]').count()==0
        p.goto(base+'/estatisticas-completas.html#campeonato',wait_until='domcontentloaded')
        expect(p.locator('.fdg-history-label')).to_contain_text('históricos de 2026',timeout=25000)
        assert '?temporada=2026#stats/table' in p.locator('.fdg-nav [data-section=stats]').get_attribute('href')
        p.goto(base+'/acervo/2026/serie-a/',wait_until='domcontentloaded')
        expect(p.locator('.fdg-history-label')).to_be_visible(timeout=25000)
        match=next((args.site_root/'jogo').rglob('*-2026-??-??/index.html'))
        p.goto(base+'/'+str(match.relative_to(args.site_root).parent)+'/',wait_until='domcontentloaded')
        expect(p.locator('.fdg-history-label')).to_be_visible(timeout=25000)
        p.goto(base+'/estatisticas.html#more/museum',wait_until='domcontentloaded')
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        assert 'temporada encerrada' in p.locator('main').inner_text()
        p.goto(base+'/estatisticas.html#articles',wait_until='domcontentloaded')
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        p.locator('#fdg-main a[href="/estatisticas.html?temporada=2026#articles"]').click()
        expect(p.locator('#fdg-main a[href="analises/sc-r2-2026-retrospectiva.html"]')).to_be_visible(timeout=25000)
        p.goto(base+'/aovivo.html?serie=B',wait_until='domcontentloaded')
        expect(p.locator('.fdg-release-shell')).to_contain_text('Cobertura da Série B ainda não ativada',timeout=20000)
        assert p.locator('.fdg-nav [data-section=live]').get_attribute('href')=='/aovivo.html?serie=B'
        assert p.get_by_role('link',name='Todas as competições').get_attribute('href').endswith('competicoes=todas')
        p.goto(base+'/?source=pwa',wait_until='domcontentloaded')
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        expect(p.locator('[data-division=B]')).to_have_attribute('aria-current','true')
        p.route('**/sl02/preseason-2027.js*',lambda route:route.abort())
        p.goto(base+'/estatisticas.html?serie=A#stats/table',wait_until='domcontentloaded')
        p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        assert 'temporariamente indisponível' in p.locator('main').inner_text()
        assert '380/380 computados' not in p.locator('main').inner_text()
        assert not errors,errors
        future=b.new_page(viewport={'width':390,'height':900},service_workers='block')
        future.route('**/*',lambda route:route.continue_() if route.request.url.startswith(base+'/') else route.abort())
        future.add_init_script("""{ const NativeDate=Date; globalThis.Date=class extends NativeDate {
          constructor(...args){ super(...(args.length?args:['2027-01-30T12:00:00-03:00'])); }
          static now(){return new NativeDate('2027-01-30T12:00:00-03:00').getTime();}
        }; }""")
        future.goto(base+'/estatisticas.html?serie=A#stats/table',wait_until='domcontentloaded')
        future.locator('#fdg-main[aria-busy=false]').wait_for(timeout=25000)
        expect(future.locator('.r1-pulse')).to_contain_text('Dados de jogos aguardando atualização')
        assert '0/380 disputados' not in future.locator('.r1-pulse').inner_text()
        future.get_by_role('tab',name='Acurácia',exact=True).click()
        expect(future.locator('.metric').first).to_contain_text('—',timeout=25000)
        future.close()
        print(f'PREVIEW PASS: {count} tab combinations, 20 teams per division, 380 fixtures, Bahia 38, 2026 history, museum, no JS errors')
        print(f'EXTERNAL REQUESTS BLOCKED: {len(blocked)}. No provider request was sent.')
        p.close();b.close()
    server.shutdown()
if __name__=='__main__':main()
