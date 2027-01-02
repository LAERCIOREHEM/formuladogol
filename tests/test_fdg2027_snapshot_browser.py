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
