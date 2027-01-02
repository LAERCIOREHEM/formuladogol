"""Validate the isolated CBF basic calendar. No providers or model calls."""
import json
import unittest
from collections import Counter
from datetime import date
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
DOC=ROOT/'research/fdg2027/sl02-release/fixtures-2027.json'

class DocumentaryCalendarTest(unittest.TestCase):
    def test_rounds_clubs_dates_and_reverse_fixtures(self):
        d=json.loads(DOC.read_text(encoding='utf-8'))
        self.assertEqual((d['temporada'],d['serie'],d['tipo']),(2027,'A','TABELA_BASICA'))
        self.assertTrue(d['fonte'].startswith('https://www.cbf.com.br/'))
        self.assertEqual(len(d['clubes']),20)
        clubs={c['id'] for c in d['clubes']}
        self.assertEqual(len(clubs),20)
        rounds={x['rodada']:x['datas_base'] for x in d['rodadas']}
        self.assertEqual(set(rounds),set(range(1,39)))
        for dates in rounds.values():
            self.assertGreaterEqual(len(dates),1)
            self.assertEqual(dates,sorted(set(dates)))
            self.assertTrue(all(date.fromisoformat(x).year==2027 for x in dates))
        matches=d['jogos'];self.assertEqual(len(matches),380)
        self.assertEqual({x['ref_cbf'] for x in matches},{str(i).zfill(3) for i in range(1,381)})
        pairs={(x['mandante'],x['visitante']):x['rodada'] for x in matches}
        self.assertEqual(len(pairs),380)
        for r in range(1,39):
            games=[x for x in matches if x['rodada']==r]
            self.assertEqual(len(games),10)
            self.assertEqual(Counter(v for x in games for v in (x['mandante'],x['visitante'])),Counter({c:1 for c in clubs}))
        self.assertTrue(all((b,a) in pairs and abs(r-pairs[b,a])==19 for (a,b),r in pairs.items()))
        self.assertTrue(all(sum(1 for a,b in pairs if a==c)==19 for c in clubs))
        self.assertTrue(all(x['inicio_confirmado'] is None and x['estadio'] is None and x['transmissao'] is None for x in matches))
        self.assertEqual(next(x['rodada'] for x in matches if x['ref_cbf']=='330'),33)
        self.assertEqual(rounds[1],['2027-01-27','2027-01-28'])

if __name__=='__main__':unittest.main()
