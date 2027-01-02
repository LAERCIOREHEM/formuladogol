"""Exercise future snapshot routing in a real offline browser (synthetic only)."""
import argparse,json
from functools import partial
from pathlib import Path
from http.server import ThreadingHTTPServer,SimpleHTTPRequestHandler
from threading import Thread
from playwright.sync_api import sync_playwright,expect

class Quiet(SimpleHTTPRequestHandler):
    def log_message(self,*args):pass

def main():
    a=argparse.ArgumentParser();a.add_argument('--site-root',type=Path,required=True);a.add_argument('--chromium');args=a.parse_args()
    root=args.site_root.resolve()
    read=lambda rel:json.loads((root/rel).read_text(encoding='utf8'))
    manifest=read('temporadas/2027/manifest.json');g=read('sl02/fixtures-2027.json')['jogos'][0]
    ref=g['ref_cbf'];url='/temporadas/2027/serie-a/ui-snapshot.json'
    manifest['divisions']['A']['ui_snapshot']=url
    snap={'schema':1,'temporada':2027,'divisao':'A','status':'published','revision':'TEST-ONLY','atualizado_em':'2027-01-28T01:00:00Z','fixtures':[dict(g,estado='post',event_id='999991234',data_iso='2027-01-27T21:00:00-03:00',placar_mandante=3,placar_visitante=1,publico=12345,renda=45678,transmissoes=[{'nome':'Canal teste'}],gols=[{'jogador':'Atleta teste'}])]}
    certified={'status':'certified','temporada':2027,'divisao':'A'}
    snap.update(probabilities=dict(certified,rows=[{'club_id':g['mandante'],'campeao':17.25,'evolucao':[{'data':'2027-01-20','campeao':12.5},{'data':'2027-01-25','campeao':17.25}],'vias':{'libertadores':{'brasileirao':60}}}]),
                performance=dict(certified,rows=[{'club_id':g['mandante'],'indice':80,'ataque':85,'af_squad':73,'delta_pos':2},{'club_id':g['visitante'],'indice':70,'ataque':75,'af_squad':74,'delta_pos':-2}]),
                players=dict(certified,coverage={'detailed':1,'catalogued':1,'identity_unresolved':0},rows=[{'club_id':g['mandante'],'player_id':'fixture-player','nome':'Atleta teste','posicao':'F','gols':2,'minutos':90,'af_player':82,'confianca':75,'cobertura':90},{'club_id':g['visitante'],'player_id':'fixture-unrated','nome':'Sem nota','posicao':'D','af_player':None}]),
                objectives=dict(certified,levels=[{'probabilidade_pct':90,'titulo':76,'permanencia':44}]),
                accuracy=dict(certified,avaliadas=1,finais=1,ved_pct=100),rosters=[{'club_id':g['mandante'],'nome':'Atleta teste','numero':9,'posicao':'ATA'}])
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(root)));Thread(target=server.serve_forever,daemon=True).start();base='http://127.0.0.1:'+str(server.server_port)
    try:
        with sync_playwright() as pw:
            b=pw.chromium.launch(executable_path=args.chromium,args=['--no-sandbox'])
            p=b.new_page(viewport={'width':390,'height':900},service_workers='block');errors=[];hits=[]
            p.on('pageerror',lambda e:errors.append(str(e)))
            def route(r):
                path=r.request.url.split('?')[0]
                if path==base+'/temporadas/2027/manifest.json':return r.fulfill(json=manifest)
                if path==base+url:hits.append(path);return r.fulfill(json=snap)
                if path.startswith(base+'/'):return r.continue_()
                return r.abort()
            p.route('**/*',route)
            p.goto(base+'/estatisticas.html?serie=A#games/results',wait_until='domcontentloaded')
            card=p.locator('[data-ps-fixture="'+ref+'"]');expect(card).to_contain_text('3 × 1',timeout=30000);expect(card).to_contain_text('Canal teste')
            card.get_by_role('link',name='Abrir ficha da partida').click()
            expect(p.get_by_role('heading',name='Ficha da partida')).to_be_visible(timeout=30000)
            expect(p.locator('main')).to_contain_text('12.345')
            assert hits
            # Real interactive display: compare modes, historical graph, certified targets, no invented notes.
            p.goto(base+'/estatisticas.html?serie=A#stats/prob',wait_until='domcontentloaded')
            expect(p.locator('#fdg-main')).to_contain_text('17,3%',timeout=30000)
            p.get_by_role('button',name='Compacta',exact=True).click()
            expect(p.locator('.fdg27-rank-list')).to_be_visible()
            p.get_by_role('button',name='Visão rápida',exact=True).click()
            expect(p.locator('.fdg27-quick-grid')).to_be_visible()
            p.locator('[data-ps-action=probClub][data-ps-value="'+g['mandante']+'"]').click()
            expect(p.get_by_role('img',name='Evolução das probabilidades')).to_be_visible()
            expect(p.get_by_role('button',name='Compartilhar card')).to_be_enabled()
            expect(p.locator('#r9-thresholds')).to_contain_text('76')
            p.get_by_role('tab',name='Desempenho',exact=True).click()
            expect(p.locator('main')).to_contain_text('85')
            p.get_by_role('button',name='Comparar clubes',exact=True).click()
            p.select_option('[data-ps-change=compare1]',g['mandante'])
            p.select_option('[data-ps-change=compare2]',g['visitante'])
            expect(p.locator('.r8-compare-card')).to_have_count(2)
            p.get_by_role('button',name='Comparativo',exact=True).click()
            expect(p.locator('main')).to_contain_text('Δ Pos.')
            p.get_by_role('tab',name='Jogadores',exact=True).click()
            p.get_by_role('button',name='AF-Player',exact=True).click()
            expect(p.locator('.ux-player-table')).to_contain_text('Sem nota')
            p.get_by_role('button',name='Atleta teste',exact=True).click()
            expect(p.locator('.afp-detail')).to_contain_text('Cobertura técnica')
            p.select_option('[data-ps-change=minimum]','180')
            expect(p.locator('.ux-player-table tbody tr')).to_have_count(0)
            p.get_by_role('tab',name='Simulador',exact=True).click()
            expect(p.locator('.sim-match input')).to_have_count(18)
            assert p.locator('.sim-match input:enabled').count()==0
            expect(p.get_by_role('button',name='Preencher com AF')).to_be_disabled()
            # No B source advertised: no A snapshot request or fallback to A results.
            n=len(hits);p.goto(base+'/estatisticas.html?serie=B#games/results',wait_until='domcontentloaded')
            p.locator('#fdg-main[aria-busy=false]').wait_for(timeout=30000)
            assert len(hits)==n and p.locator('[data-ps-fixture]').count()==0
            # Invalid year in an advertised A snapshot: fail closed, preserve the documentary calendar.
            snap['temporada']=2026;p.goto(base+'/estatisticas.html?serie=A#games/next',wait_until='domcontentloaded')
            expect(p.locator('[data-ps-fixture]').first).to_be_visible(timeout=30000)
            assert '3 × 1' not in p.locator('main').inner_text()
            assert not errors,errors
            p.close();b.close()
        print('FDG 2027 BROWSER SNAPSHOT PASS: real route, injected future match, A/B isolation, invalid year rejected; all external requests blocked')
    finally:server.shutdown()
if __name__=='__main__':main()
