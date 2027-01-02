"""Compare the reused Campeonato renderer with the 2026 legacy page offline."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.sync_api import sync_playwright, expect
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *args): pass

def capture(p):
    root=p.locator('#campeonato-conteudo')
    norm=lambda value:' '.join(value.casefold().split())
    return {'summary':norm(root.locator('.stats-attendance-summary').inner_text()),
            'ranking':[norm(x) for x in root.locator('.stats-attendance-club-row').all_inner_texts()],
            'games':[norm(x) for x in root.locator('.stats-attendance-row').all_inner_texts()],
            'records':[norm(x) for x in root.locator('.stats-record-card').all_inner_texts()],
            'sequences':[norm(x) for x in root.locator('.stats-sequence-row').all_inner_texts()]}

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--site-root',type=Path,required=True);ap.add_argument('--chromium');args=ap.parse_args()
    srv=ThreadingHTTPServer(('127.0.0.1',0),partial(Quiet,directory=str(args.site_root.resolve())))
    Thread(target=srv.serve_forever,daemon=True).start();base='http://127.0.0.1:'+str(srv.server_port)
    with sync_playwright() as pw:
        b=pw.chromium.launch(executable_path=args.chromium,args=['--no-sandbox']);ctx=b.new_context(viewport={'width':900,'height':900},service_workers='block')
        ctx.route('**/*',lambda r:r.continue_() if r.request.url.startswith(base+'/') else r.abort())
        legacy=ctx.new_page();errors=[];legacy.on('pageerror',lambda e:errors.append(str(e)))
        legacy.goto(base+'/estatisticas-completas.html#campeonato',wait_until='domcontentloaded')
        expect(legacy.locator('#campeonato-conteudo .stats-attendance-summary')).to_be_visible(timeout=30000)
        first=capture(legacy)
        legacy.locator('[data-attendance-sort]').select_option('revenue_desc');revenue=capture(legacy)
        legacy.locator('[data-attendance-club]').select_option(label='Bahia');club=capture(legacy)
        legacy.locator('[data-attendance-scope]').select_option('visitante');away=capture(legacy)
        legacy.locator('[data-attendance-sort]').select_option('date_asc');dated=capture(legacy)
        app=ctx.new_page();app.on('pageerror',lambda e:errors.append(str(e)))
        app.goto(base+'/estatisticas.html?serie=A#stats/campeonato',wait_until='domcontentloaded')
        expect(app.locator('[data-fdg-championship] .stats-attendance-summary')).to_be_visible(timeout=30000)
        expect(app.locator('.stats-data-status')).to_contain_text('aguardando atualização')
        assert '0 pendentes' not in app.locator('.stats-data-status').inner_text()
        # This 2026 data is modified in browser memory for an isolated 2027-shaped test only.
        ok=app.evaluate('''async()=>{const comp=await (await fetch('/dados-br/estatisticas-competicao.json')).json();
          const table=await (await fetch('/tabela.json')).json();const ids=await (await fetch('/sl02/club-identity.json')).json();
          const clubs=table.tabela.map(t=>ids.clubes.find(c=>c.nome===t.time));
          if(clubs.some(c=>!c))return false;
          window.__opened=''; return window.FDGChampionship.mount({division:'A',clubs,competition:{...comp,temporada:2027,divisao:'A'},onOpenGame:id=>window.__opened=id});}''')
        assert ok
        assert capture(app)==first,('initial',capture(app),first)
        app.locator('[data-attendance-sort]').select_option('revenue_desc');assert capture(app)==revenue
        app.locator('[data-attendance-club]').select_option(label='Bahia');assert capture(app)==club
        app.locator('[data-attendance-scope]').select_option('visitante');assert capture(app)==away
        app.locator('[data-attendance-sort]').select_option('date_asc');assert capture(app)==dated
        eid=app.locator('[data-open-game]').first.get_attribute('data-open-game');app.locator('[data-open-game]').first.click();assert app.evaluate('window.__opened')==eid
        # Reject cross-season data rather than display it as 2027.
        app.evaluate('''async()=>{const comp=await (await fetch('/dados-br/estatisticas-competicao.json')).json();const t=await (await fetch('/tabela.json')).json();const ids=await (await fetch('/sl02/club-identity.json')).json();const clubs=t.tabela.map(x=>ids.clubes.find(c=>c.nome===x.time));window.FDGChampionship.mount({division:'A',clubs,competition:comp});}''')
        assert app.locator('.stats-attendance-club-row').count()==0
        expect(app.locator('.stats-data-status')).to_contain_text('aguardando atualização')
        assert not errors,errors
        print('CAMPEONATO PASS: legacy summary, club ranking, revenue order, Bahia, away, date order, records, sequences and game callback; rejects 2026 data in 2027')
        ctx.close();b.close()
    srv.shutdown()
if __name__=='__main__':main()
