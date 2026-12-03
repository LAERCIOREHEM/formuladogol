"""Deterministic official discipline/tie-break tests. No model, paid API or writes to production."""
import copy,json,sys,tempfile,unittest,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import sc_hf2_discipline as h
from scripts.sc_r1_confirm_closure import parse_standings
from scripts.af_season_freeze import verify
PRE_FINAL="61fbce41c91652e3e0d5dde4c4709fe551d8542c"
def read(p):return json.loads(subprocess.check_output(["git","show",PRE_FINAL+":"+str(p)],cwd=ROOT))
def game(a,b,x,y):return {"mandante":a,"visitante":b,"placar_mandante":x,"placar_visitante":y}
def row(name,p=44,v=11,sg=-8,gp=42,j=38):return {"time":name,"pontos":p,"vitorias":v,"sg":sg,"gp":gp,"jogos":j,"empates":p-3*v,"derrotas":j-v-(p-3*v),"gc":gp-sg}
def doc_for(rows,cards):return {"standings":[{**r,"ca":cards[r["time"]][0],"cv":cards[r["time"]][1]} for r in rows]}
class HF2(unittest.TestCase):
    def setUp(self):
        self.doc=h.validate(read(h.PATH));self.rows=read("tabela.json")["tabela"];self.results=read("resultados.json")["resultados"]
    def test_seed_complete(self):
        self.assertTrue(h.same_facts(self.rows,self.doc["standings"]))
        cards={x["time"]:(x["ca"],x["cv"]) for x in self.doc["standings"]}
        self.assertEqual(cards["Mirassol"],(95,10));self.assertEqual(cards["Grêmio"],(96,10))
        self.assertEqual(len(verify()["sha256"]),8)
    def test_strict_parser(self):
        fields=("pontos","jogos","vitorias","empates","derrotas","gp","gc","sg","ca","cv")
        header="<tr>"+"".join("<th>"+x+"</th>" for x in ("Classificação","PTS Pontos","J Jogos","V Vitórias","E Empates","D Derrotas","GP Gols Prós","GC Gols Contras","SG Saldos de Gols","CA Cartões Amarelos","CV Cartões Vermelhos"))+"</tr>"
        html="<table>"+header+"".join("<tr><td>"+str(x["pos"])+" | 0 | "+x["time"]+" | "+x["time"]+"</td>"+"".join("<td>"+str(x[k])+"</td>" for k in fields)+"</tr>" for x in self.doc["standings"])+"</table>"
        self.assertEqual(parse_standings(html,True),self.doc["standings"])
        for bad in (html.replace("CV Cartões Vermelhos","XX"),html.replace("CA Cartões Amarelos","CV Cartões Vermelhos",1),html.replace("<td>95</td>","<td>—</td>",1)):
            with self.assertRaises(ValueError):parse_standings(bad,True)
    def test_primary_order(self):
        rows=[row("A",44,11,-8,42),row("B",45,11,-9,42),row("C",44,12,-9,42),row("D",44,11,-7,42),row("E",44,11,-8,43)]
        self.assertEqual([x["time"] for x in h.rank(rows,[])],["B","C","D","E","A"])
    def test_h2h_points_then_goal_difference(self):
        rows=[row("A"),row("B")];doc=doc_for(rows,{"A":(99,10),"B":(2,0)})
        self.assertEqual(h.rank(rows,[game("A","B",3,0),game("B","A",1,0)],doc)[0]["time"],"A")
        self.assertEqual(h.rank(rows,[game("A","B",1,0),game("B","A",1,1)],doc)[0]["time"],"A")
        self.assertEqual(h.rank(rows,[game("A","B",1,0)],doc)[0]["desempate_pendente"]["criterio"],"confronto_direto")
    def test_multi_and_cards_lottery(self):
        rows=[row("A"),row("B"),row("C")];games=[game("A","B",4,0),game("B","A",0,0)]
        doc=doc_for(rows,{"A":(1,2),"B":(3,1),"C":(2,1)})
        self.assertEqual([x["time"] for x in h.rank(rows,games,doc)],["C","B","A"])
        doc=doc_for(rows,{"A":(1,2),"B":(2,1),"C":(2,1)})
        ordered=h.rank(rows,games,doc)
        self.assertEqual([x["desempate_pendente"]["criterio"] for x in ordered[:2]],["sorteio","sorteio"])
        self.assertEqual(ordered[0]["desempate_pendente"]["fim"],2)
    def test_actual_r38_conditional(self):
        rows=copy.deepcopy(self.rows);a=next(x for x in rows if x["time"]=="Grêmio");b=next(x for x in rows if x["time"]=="Mirassol")
        a.update(jogos=38,pontos=44,vitorias=11,gp=42,sg=-8);b.update(jogos=38,derrotas=16,gc=50,sg=-8)
        games=self.results+[game("Grêmio","Mirassol",1,0)]
        self.assertEqual(h.h2h(games,"Grêmio","Mirassol"),0)
        tied=[x for x in h.rank(rows,games,self.doc) if x["time"] in {"Grêmio","Mirassol"}]
        self.assertTrue(all(x["desempate_pendente"]["criterio"]=="disciplina" for x in tied))
        fresh=doc_for(rows,{x["time"]:(95 if x["time"]=="Mirassol" else 96,10) for x in rows})
        tied=[x for x in h.rank(rows,games,fresh) if x["time"] in {"Grêmio","Mirassol"}]
        self.assertEqual([x["time"] for x in tied],["Mirassol","Grêmio"])
    def test_r1_provider_and_anchor(self):
        stat=lambda ca,cv:{"statistics":[{"name":"yellowCards","displayValue":str(ca)},{"name":"redCards","value":cv}]}
        cards=h.provider_cards(stat(2,0),stat(3,1))
        self.assertTrue(h.valid_provider(cards))
        self.assertIsNone(h.provider_cards(stat(2,0),{"statistics":[]}))
        rows=copy.deepcopy(self.rows);a=next(x for x in rows if x["time"]=="Grêmio");b=next(x for x in rows if x["time"]=="Mirassol")
        a.update(jogos=38,pontos=44,vitorias=11,gp=42,sg=-8);b.update(jogos=38,derrotas=16,gc=50,sg=-8)
        final={**game("Grêmio","Mirassol",1,0),"rodada":38,"event_id":"401841347","estado":"post","disciplina_espn":cards}
        games=self.results+[final]
        self.assertEqual(h.provisional_totals(rows,games,self.doc)["Grêmio"],{"ca":98,"cv":10})
        tied=[x for x in h.rank(rows,games,self.doc) if x["time"] in {"Grêmio","Mirassol"}]
        self.assertEqual([x["time"] for x in tied],["Grêmio","Mirassol"])
        self.assertTrue(all(x["desempate_provisorio"]=="ESPN" for x in tied))
        self.assertEqual(h.provisional_totals(rows,games+[final],self.doc),{})
        missing={k:v for k,v in final.items() if k!="disciplina_espn"}
        h.retain_provider(missing,final);self.assertEqual(missing["disciplina_espn"],cards)
        mismatch={**missing,"placar_mandante":2};mismatch.pop("disciplina_espn")
        h.retain_provider(mismatch,final);self.assertNotIn("disciplina_espn",mismatch)
    def test_proof_and_regression(self):
        final=[{**x,"jogos":38} for x in self.doc["standings"]]
        p={"standings":final,"discipline_schema":1,"discipline":h.discipline_rows(final)}
        self.assertTrue(h.proof_valid(p));p["discipline"][0]["ca"]=None;self.assertFalse(h.proof_valid(p))
        table={"tabela":copy.deepcopy(self.rows)}
        self.assertFalse(h.apply_official(table,{"resultados":self.results},self.doc))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"dados-br").mkdir();h.write_json(root/h.PATH,self.doc)
            stale=copy.deepcopy(self.doc);stale["standings"][0]["pontos"]-=1
            original=(root/h.PATH).read_bytes()
            with self.assertRaises(ValueError):h.save_if_current(root,table,{"resultados":self.results},stale)
            self.assertEqual((root/h.PATH).read_bytes(),original)
if __name__=="__main__":unittest.main()
