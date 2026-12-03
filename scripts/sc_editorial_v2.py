"""FDG-EDITORIAL-2.0: original reporting and editorial illustrations from audited local sources.
No network, model execution, source-data writes or retrospective forecast invention.
"""
from collections import Counter, defaultdict
from datetime import datetime
from html import escape
from statistics import mean
from decimal import Decimal
import re
from af_season_freeze import read, key, CBF_URL
from sc_r2_analytics import cuts
from gerar_acuracia_af_previsao import build_timelines

VERSION="FDG-EDITORIAL-2.0"
TITLES={
 "r38":"Um cartão amarelo, quatro despedidas e a última noite do Brasileirão",
 "retrospectiva":"O Brasileirão 2026 por dentro: o futebol, as arquibancadas e as cifras",
 "auditoria":"O futuro estava escrito? O que a matemática acertou e o futebol desmentiu"}
DECKS={
 "r38":"A rodada decisiva, as campanhas que terminaram no abismo e o desempate que atravessou 38 jogos.",
 "retrospectiva":"Os protagonistas, a economia das arquibancadas, as grandes recuperações e as descobertas de 380 partidas.",
 "auditoria":"Uma investigação das previsões originais, dos placares cravados, das surpresas e da evolução das projeções."}
GE="https://ge.globo.com/gato-mestre/noticia/2026/11/29/ranking-de-premiacoes-titulo-da-libertadores-coloca-palmeiras-com-o-triplo-do-flamengo-2o-colocado.ghtml"
TV="https://www.umdoisesportes.com.br/campeonatos/brasileirao/brasileirao-2026-quanto-cada-clube-recebera-premiacao/"
def esc(v):return escape(str(v),quote=True)
def num(v,dec=0):
    if v is None:return "não disponível"
    return f"{v:,.{dec}f}".replace(",","_").replace(".",",").replace("_",".")
def money(v):return "R$ "+num(v,2)
def millions(v):return "R$ "+num(v/1e6,2)+" milhões"
def p(s):return "<p>"+esc(s)+"</p>"
def lead(s):return '<p class="ed-lead">'+esc(s)+'</p>'
def section(title,*paragraphs):return "<section><h2>"+esc(title)+"</h2>"+"".join(p(x) for x in paragraphs)+"</section>"
def link(path,label):return '<a href="'+esc(path)+'">'+esc(label)+'</a>'
def note(s):return '<aside class="ed-note">'+p(s)+'</aside>'
def score(f):
    return f'{key(f)[1]} {f["placar_mandante"]} × {f["placar_visitante"]} {key(f)[2]}'
def ps(v):return f'{v["mandante"]} × {v["visitante"]}'
def fixture(r):return r["mandante"]+" × "+r["visitante"]
def date(s):
    try:return datetime.fromisoformat(s.replace("Z","+00:00")).strftime("%d/%m/%Y")
    except (ValueError,AttributeError):return "data indisponível"
def pct(v):return num(v,2)+"%"
def facts(d):
    t=d["classification"];by={x["time"]:x for x in t}; f=d["finals"]
    return t,by,f,{k:{x["time"]:x for x in v} for k,v in cuts(f,list(by)).items()}
def coverage(root,d):
    try:
        a=read(root,"dados-br/estatisticas-competicao.json");q=read(root,"dados-br/auditoria-reconciliacao-publicos.json")
        ids={str(x["event_id"]):x for x in d["finals"]}
        rows=a["jogos"]
        if len(rows)!=len(ids) or set(str(x["event_id"]) for x in rows)!=set(ids) or q["total_divergencias"]!=0:return None
        for x in rows:
            f=ids[str(x["event_id"])]
            if (x["mandante"],x["visitante"],x["placar_mandante"],x["placar_visitante"])!=(key(f)[1],key(f)[2],f["placar_mandante"],f["placar_visitante"]):return None
        return a
    except (KeyError,TypeError,ValueError,OSError):return None
COVER_META={
 "r38":("38 RODADAS","d1feafdf6d8bc24c2b6daaf47c9d75ac4bfed4df969cdf00709e47d12e0b4551"),
 "retrospectiva":("1.011 GOLS","d592b6f201c16cd9d5e8ddc291bb25e6645983cca9281b8dd3084e34f15e4a6b"),
 "auditoria":("30 PLACARES","f5994ff0b8df9000b100b6b1d03580dedd795a375ec5502510e2f3f0c97e56b1"),
}
def cover_name(kind):
    return "sc-r2-2026-cover-"+kind+"-"+COVER_META[kind][1][:12]+".webp"
def cover_source(root,kind):
    return root/"scripts"/"editorial-assets"/"2026"/(kind+".webp")
def figure(kind,headline,sub,root=None):
    # Historical/synthetic datasets keep their dynamic vector cover when the
    # approved image is absent or the embedded numeric headline differs.
    if root is not None and headline==COVER_META[kind][0] and cover_source(root,kind).is_file():
        return '<figure class="ed-cover"><img src="/analises/'+cover_name(kind)+'" alt="'+esc(headline+" — "+sub)+'" width="1672" height="941" fetchpriority="high" decoding="async"><figcaption>Ilustração editorial gerada por IA · Fórmula do GOL. Não é fotografia documental.</figcaption></figure>'
    # Hand-authored vector art; not documentary photography. No licensed third-party assets.
    palette={"r38":("#102d35","#f5c94e"),"retrospectiva":("#122e44","#6ee7b7"),"auditoria":("#272649","#8ad7fa")}
    bg,accent=palette[kind]
    if kind=="r38":
        art='<path d="M720 345 L990 115 L1110 340 L910 470 Z" fill="#ffffff" opacity=".07"/><g transform="translate(875 94) rotate(-13 95 138)"><rect width="190" height="275" rx="22" fill="'+accent+'"/><rect x="18" y="18" width="154" height="239" rx="13" fill="none" stroke="#101c24" stroke-width="3" opacity=".35"/></g><path d="M680 460H1200M840 0V480" stroke="#fff" opacity=".12"/>'
    elif kind=="retrospectiva":
        art='<g fill="none" stroke="#fff" opacity=".23" stroke-width="2"><ellipse cx="930" cy="340" rx="245" ry="135"/><ellipse cx="930" cy="340" rx="205" ry="105"/><ellipse cx="930" cy="340" rx="165" ry="75"/></g><rect x="825" y="297" width="210" height="86" rx="4" fill="'+accent+'" opacity=".65"/><path d="M930 297V383 M825 340H1035" stroke="#fff" stroke-width="2"/><circle cx="930" cy="340" r="20" fill="none" stroke="#fff" stroke-width="2"/><g fill="'+accent+'" opacity=".7"><circle cx="760" cy="245" r="5"/><circle cx="790" cy="225" r="5"/><circle cx="840" cy="212" r="5"/><circle cx="890" cy="206" r="5"/><circle cx="950" cy="205" r="5"/><circle cx="1000" cy="212" r="5"/><circle cx="1060" cy="233" r="5"/><circle cx="1100" cy="255" r="5"/></g>'
    else:
        art='<g fill="none" stroke="#fff" opacity=".17"><path d="M710 80V420H1150M710 145H1150M710 210H1150M710 275H1150M710 340H1150M780 80V420M860 80V420M940 80V420M1020 80V420M1100 80V420"/></g><path d="M710 150L780 190L860 115L940 245L1020 290L1100 365" fill="none" stroke="'+accent+'" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/><circle cx="1100" cy="365" r="22" fill="'+accent+'"/>'
    svg='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 480" role="img" aria-label="'+esc(headline+" — "+sub)+'"><rect width="1200" height="480" rx="16" fill="'+bg+'"/><path d="M0 440L1200 80V480H0Z" fill="#fff" opacity=".04"/>'+art+'<text x="48" y="67" fill="'+accent+'" font-family="system-ui,sans-serif" font-weight="700" font-size="28" letter-spacing="4">FÓRMULA DO GOL · 2026</text><text x="48" y="230" fill="#fff" font-family="system-ui,sans-serif" font-weight="800" font-size="100">'+esc(headline)+'</text><text x="50" y="290" fill="'+accent+'" font-family="system-ui,sans-serif" font-size="35" font-weight="600">'+esc(sub)+'</text><text x="50" y="425" fill="#fff" opacity=".7" font-family="system-ui,sans-serif" font-size="23">ESPECIAL DE ENCERRAMENTO</text></svg>'
    return '<figure class="ed-cover">'+svg+'<figcaption>Ilustração editorial original · Fórmula do GOL. Não é fotografia de um jogo.</figcaption></figure>'
def bar_chart(title,rows,unit,maximum=None):
    maximum=maximum or max((v for _,v in rows),default=1) or 1
    return '<figure class="ed-chart"><figcaption><strong>'+esc(title)+'</strong></figcaption>'+''.join('<div class="ed-bar"><span>'+esc(k)+'</span><div aria-hidden="true"><i style="width:'+str(max(0,min(100,100*v/maximum)))+'%"></i></div><b>'+esc(num(v,1 if isinstance(v,float) else 0)+unit)+'</b></div>' for k,v in rows)+'</figure>'
def fact_cards(items):
    return '<div class="ed-facts">'+''.join('<div><strong>'+esc(v)+'</strong><span>'+esc(k)+'</span></div>' for k,v in items)+'</div>'
def sources(*items):
    return '<section class="ed-sources"><h2>Como apuramos</h2>'+p("A reportagem usa os registros preservados do Fórmula do GOL, conciliados com a classificação oficial. As capas são ilustrações editoriais próprias; as versões fotorrealistas são geradas por IA e não representam fotografias documentais.")+"<p>"+" · ".join(link(u,l) for u,l in items)+"</p></section>"
CSS="""
body{margin:0;background:#f5f3ef;color:#172d36;font:16px/1.6 system-ui,sans-serif}
main.ed-special{--ed-ink:#172d36;--ed-bg:#f5f3ef;--ed-paper:#fff;--ed-muted:#52646b;--ed-accent:#09634c;--ed-border:#d9e0db;max-width:1040px;margin:0 auto;padding:24px clamp(12px,4vw,40px) 48px;color:var(--ed-ink);box-sizing:border-box}
html[data-fdg-release-theme=dark] body{background:#101a24;color:#e8edf0}
html[data-fdg-release-theme=dark] main.ed-special{--ed-ink:#e8edf0;--ed-bg:#101a24;--ed-paper:#172632;--ed-muted:#b0c2cc;--ed-accent:#6ee7b7;--ed-border:#354550}
.ed-special *{box-sizing:border-box;min-width:0}
.ed-special .ed-header{border-bottom:1px solid var(--ed-border);padding:12px 0 24px}
.ed-special .ed-kicker{font-size:.78rem;font-weight:800;letter-spacing:.12em;color:var(--ed-accent);text-transform:uppercase}
.ed-special h1{font:800 clamp(2rem,5.5vw,4rem)/1.06 Georgia,serif;letter-spacing:-.035em;margin:.35em 0;overflow-wrap:anywhere}
.ed-special .ed-deck{font-size:clamp(1.05rem,2.2vw,1.36rem);line-height:1.45;color:var(--ed-muted);margin:12px 0}
.ed-special .ed-byline,.ed-special figcaption{font-size:.8rem;color:var(--ed-muted)}
.ed-special nav{display:flex;flex-wrap:wrap;gap:7px 12px;font-size:.82rem;margin-top:15px;line-height:1.5}
.ed-special a{color:var(--ed-accent);text-underline-offset:3px}
.ed-special .ed-story{max-width:780px;margin:auto}
.ed-special .ed-story p{font:clamp(1rem,1.9vw,1.13rem)/1.78 Georgia,serif;margin:1em 0;overflow-wrap:anywhere}
.ed-special .ed-story .ed-lead{font-size:clamp(1.23rem,2.5vw,1.55rem);line-height:1.55;font-weight:600}
.ed-special h2{font:700 clamp(1.5rem,3vw,2.15rem)/1.2 Georgia,serif;margin:1.6em 0 .5em;letter-spacing:-.025em}
.ed-special h3{font-size:1.1rem;margin:.9em 0 .3em}
.ed-special figure{margin:24px 0}
.ed-special svg{display:block;width:100%;height:auto}
.ed-special .ed-cover img{display:block;width:100%;height:auto;border-radius:6px;object-fit:contain}
.ed-special .ed-cover figcaption{margin:7px 0}
.ed-special .ed-facts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,150px),1fr));gap:10px;margin:24px 0}
.ed-special .ed-facts>div,.ed-special .ed-note,.ed-special .ed-chart,.ed-special details{background:var(--ed-paper);border:1px solid var(--ed-border);padding:16px;border-radius:10px}
.ed-special .ed-facts strong{display:block;font-size:clamp(1.25rem,3vw,1.95rem);line-height:1.2;color:var(--ed-accent);overflow-wrap:anywhere}
.ed-special .ed-facts span{font-size:.82rem;color:var(--ed-muted)}
.ed-special .ed-note{border-left:4px solid var(--ed-accent)}
.ed-special .ed-note p{margin:0;font-size:1rem}
.ed-special .ed-bar{display:grid;grid-template-columns:minmax(72px,1.2fr) minmax(30px,2fr) minmax(40px,auto);align-items:center;gap:8px;margin:9px 0;font-size:.83rem}
.ed-special .ed-bar>div{background:var(--ed-border);height:12px;border-radius:3px;overflow:hidden}
.ed-special .ed-bar i{background:var(--ed-accent);height:100%;display:block}
.ed-special .ed-bar b{font-variant-numeric:tabular-nums;text-align:right;white-space:nowrap}
.ed-special .ed-match{border-bottom:1px solid var(--ed-border);padding:10px 0}
.ed-special .ed-match h3{margin:0}
.ed-special .ed-match p{margin:.35em 0}
.ed-special details{margin:15px 0}
.ed-special summary{cursor:pointer;font-weight:700;color:var(--ed-accent)}
.ed-special ol{padding-left:1.5em}
.ed-special li{margin:.65em 0;overflow-wrap:anywhere}
.ed-special .ed-sources{border-top:1px solid var(--ed-border);margin-top:35px}
.ed-special .ed-sources p{font: .9rem/1.6 system-ui,sans-serif}
@media(max-width:380px){.ed-special .ed-bar{gap:5px;font-size:.75rem}.ed-special .ed-chart{padding:10px}}
"""
def page(title,kind,body,slug,official):
    desc=DECKS[kind]
    return '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><link rel="canonical" href="https://formuladogol.com.br/'+esc(slug)+'"><title>'+esc(title)+' | Fórmula do GOL</title><meta name="description" content="'+esc(desc)+'"><meta property="og:title" content="'+esc(title)+'"><meta property="og:description" content="'+esc(desc)+'"><style>'+CSS+'</style></head><body><main class="ed-special" data-editorial-version="'+VERSION+'"><header class="ed-header"><div class="ed-kicker">Fórmula do GOL / Especial 2026</div><h1>'+esc(title)+'</h1><p class="ed-deck">'+esc(desc)+'</p><p class="ed-byline">Redação Fórmula do GOL · Dezembro de 2026 · '+("classificação oficial reconciliada" if official else "fechamento esportivo; CBF pendente")+'</p><nav></nav></header><article class="ed-story">'+body+'</article></main></body></html>'

def goals_for(f,details):
    x=details.get(str(f["event_id"]),{})
    g=x.get("gols") or []
    if (x.get("mandante"),x.get("visitante"),x.get("placar_mandante"),x.get("placar_visitante"))!=(key(f)[1],key(f)[2],f["placar_mandante"],f["placar_visitante"]):return []
    if len(g)!=f["placar_mandante"]+f["placar_visitante"]:return []
    return g
def minute(g):
    nums=re.findall(r"\d+",str(g.get("minuto","")))
    return sum(map(int,nums[:2])) if nums else -1
def goal_text(g):return f'{g.get("jogador") or "Gol"} ({g.get("time") or "equipe"}, {g.get("minuto") or "minuto não informado"})'
def r38(d,root,continental):
    t,by,f,c=facts(d); games=d["r38"]; top=t[0]; down=t[-4:]
    det=read(root,"dados-br/jogos-detalhes.json")["jogos"]
    prev=defaultdict(int)
    for g in f:
        if g["rodada"]==38:continue
        _,a,b=key(g);h,v=g["placar_mandante"],g["placar_visitante"]
        prev[a]+=3 if h>v else int(h==v);prev[b]+=3 if v>h else int(h==v)
    goals=sum(x["placar_mandante"]+x["placar_visitante"] for x in games)
    out=figure("r38","38 RODADAS","O peso do último apito",root)+lead(f'O campeonato terminou com {top["time"]} campeão, {top["pontos"]} pontos e quatro despedidas. Os dez confrontos da última rodada produziram {goals} gols. A maior parte dos clubes já sabia que o saldo de uma temporada não caberia em noventa minutos; para quem estava na fronteira da Série B, porém, cada resultado ainda tinha consequências.')
    out+=section("Uma última noite que valeu uma temporada",f'{top["time"]} terminou {top["pontos"]-t[1]["pontos"]} pontos à frente de {t[1]["time"]}. O limite da permanência ficou entre {t[15]["time"]}, com {t[15]["pontos"]}, e {t[16]["time"]}, com {t[16]["pontos"]}. Esta distância não é uma abstração: equivale a menos do que uma vitória durante 38 jogos. A campanha inteira, e não apenas o último domingo ou a última quarta-feira, explica quem ficou e quem caiu.')
    cards={x["time"]:x for x in d["official_discipline"]}
    a,b=t[14],t[15]
    if a["time"]=="Mirassol" and b["time"]=="Grêmio" and a["pontos"]==b["pontos"] and a["gp"]==b["gp"] and a["gc"]==b["gc"] and a["vitorias"]==b["vitorias"]:
        if cards and cards[a["time"]]["cv"]==cards[b["time"]]["cv"] and cards[b["time"]]["ca"]-cards[a["time"]]["ca"]==1:
            out+=section("Um amarelo. Foi tudo o que separou Mirassol e Grêmio.","Onze vitórias, onze empates, dezesseis derrotas, 42 gols marcados, 50 sofridos e 44 pontos. Depois de uma temporada inteira, os dois chegaram ao mesmo saldo de menos oito. Nem os dez cartões vermelhos de cada lado conseguiram separá-los.","A CBF confirmou 96 amarelos para o Mirassol e 97 para o Grêmio. A diferença de um cartão decidiu o 15º e o 16º lugares, não o descenso. O Grêmio ganhou o confronto da última rodada por 1 a 0; o confronto direto no campeonato não desfez a igualdade. O rebaixamento foi decidido pela distância de um ponto para o Botafogo.","A disciplina é parte do regulamento, e não um detalhe estético na classificação. O episódio mostra por que não se pode tratar dados disciplinares provisórios como se fossem oficiais.")
            out+=fact_cards([("Mirassol · amarelos","96"),("Grêmio · amarelos","97"),("Diferença","1 cartão")])
        else:out+=note("Mirassol e Grêmio igualaram os critérios esportivos iniciais; a confirmação disciplinar depende da documentação oficial disponível nesta revisão.")
    out+=section("A conta das quatro despedidas","A última rodada fornece a imagem mais visível da queda, mas a explicação está distribuída por meses. Para cada rebaixado, o contraste entre os turnos e os pontos que faltaram para a permanência revela uma história diferente.")
    for team in down:
        n=team["time"]; first=c["turno"][n]; second=c["returno"][n]; home=c["mandante"][n]; away=c["visitante"][n]; match=next(x for x in games if n in key(x)[1:])
        out+=section(n+" — "+str(team["pontos"])+" pontos",f'{score(match)} foi o desfecho. O clube chegou à última rodada com {prev[n]} pontos e acabou {t[15]["pontos"]-team["pontos"]} abaixo do 16º. No turno fez {first["pontos"]}; no returno, {second["pontos"]}. Em casa somou {home["pontos"]}, fora {away["pontos"]}. Foram {team["gc"]} gols sofridos e {team["derrotas"]} derrotas.',f'O contraste entre os dois turnos e entre os mandos permite localizar onde a campanha perdeu terreno. Não se pode imputar a queda a uma única partida: mudar o resultado de um confronto também mudaria a campanha do adversário.')
    out+=section("Os dez jogos, em suas próprias histórias","A sequência abaixo é a dos lances dentro de cada partida, não uma cronologia sincronizada dos dez estádios. Os minutos de jogo não são timestamps reais; não atribuímos uma mudança de classificação a um instante que a base não documenta.")
    for g in games:
        _,a,b=key(g);h,v=g["placar_mandante"],g["placar_visitante"]
        gg=goals_for(g,det); sentence=f'{a} entrou com {prev[a]} pontos e terminou com {by[a]["pontos"]} ({by[a]["pos"]}º); {b}, com {prev[b]} e {by[b]["pontos"]} ({by[b]["pos"]}º).'
        if gg:sentence+=" Gols na ordem registrada: "+"; ".join(goal_text(x) for x in sorted(gg,key=minute))+"."
        elif h+v==0:sentence+=" O empate sem gols deixou um ponto para cada lado."
        else:sentence+=" A ficha de eventos não foi conciliada para esta revisão; o placar é a referência."
        out+='<div class="ed-match"><h3>'+esc(score(g))+'</h3>'+p(sentence)+'</div>'
    out+=section("O futuro começa antes de 2027","O campeonato fechou suas contas esportivas, mas a temporada de copas ainda determina detalhes das competições continentais. O caso do Grêmio é especialmente interessante: permanência no limite e possibilidade de disputar o torneio mais importante do continente não são acontecimentos incompatíveis.")
    out+=continental
    out+=p("Novorizontino, Juventude, Fortaleza e Vila Nova fazem parte da composição esportiva de 2027 quando confirmados no manifesto próprio. A nova Série A começa do zero; os pontos de 2026 pertencem ao arquivo histórico.")
    out+='<p>'+link("/estatisticas.html#stats/table/2027-a","Conheça a Série A 2027")+' · '+link("/estatisticas.html#stats/table/2027-b","Conheça a Série B 2027")+' · '+link("/analises/sc-r2-2026-auditoria.html","A última rodada sob a lente do AF-Previsão")+'</p>'
    return out+sources((CBF_URL,"Classificação CBF"),("/estatisticas.html#stats/table","Classificação e estatísticas"),("/analises/sc-r2-2026-painel.html","Painel científico"))

def retrospective(d,root,extras):
    t,by,f,c=facts(d); total=sum(x["placar_mandante"]+x["placar_visitante"] for x in f);a=coverage(root,d)
    out=figure("retrospectiva",num(total)+" GOLS","Um ano de futebol em números",root)+lead(f'Uma temporada não se resume à fotografia da classificação. Foram {len(f)} partidas, {num(total)} gols e vinte trajetórias diferentes. O título de {t[0]["time"]} é o grande fato esportivo; a transformação das campanhas, o comportamento das torcidas e o valor econômico do espetáculo contam histórias que não aparecem na coluna de pontos.')
    first=c["turno"];second=c["returno"];home=c["mandante"];away=c["visitante"]
    delta=sorted(by,key=lambda x:second[x]["pontos"]-first[x]["pontos"],reverse=True)
    out+=section("O campeonato que mudou de direção",f'{max(first,key=lambda n:first[n]["pontos"])} liderou o recorte de pontos do primeiro turno. {max(second,key=lambda n:second[n]["pontos"])} foi o destaque do returno. {delta[0]} ganhou {second[delta[0]]["pontos"]-first[delta[0]]["pontos"]} pontos de uma metade para a outra, enquanto {delta[-1]} variou {second[delta[-1]]["pontos"]-first[delta[-1]]["pontos"]} pontos. O mesmo campeonato, com os mesmos adversários, revelou uma hierarquia diferente na segunda metade.',"Os recortes são definidos pelas rodadas 1 a 19 e 20 a 38, não por datas de calendário; os adiamentos não deslocam partidas de um turno para o outro. O recorte de pontos não substitui os critérios oficiais de classificação.")
    out+=bar_chart("As maiores pontuações no returno",[(n,second[n]["pontos"]) for n in sorted(by,key=lambda n:-second[n]["pontos"])[:6]]," pts",57)
    if a:
        public=a["publico"]; rows=a["jogos"]; allp=sum(x["publico"] or 0 for x in rows); allr=sum(Decimal(str(x["renda"] or 0)) for x in rows)
        assert allp==public["total_publico"] and abs(float(allr)-public["renda_total"])<.011
        out+=section("O Brasileirão das arquibancadas",f'{num(allp)} entradas de espectadores, não pessoas únicas, e {money(allr)} em bilheteria bruta. A média de {num(allp/public["jogos_com_publico"])} torcedores por partida com público informado revela a escala do espetáculo. A renda é a soma dos valores documentados, sem estimar os campos ausentes.',"A bilheteria não é o lucro do clube. Aluguel, operação, segurança, impostos, taxas e contratos de estádio podem reduzir a quantia efetivamente recebida. Também não se deve somar esta receita à de televisão como se ambas tivessem a mesma cobertura contábil.")
        out+=fact_cards([("Público total",num(allp)),("Renda bruta",millions(float(allr))),("Cobertura público/renda",str(public["jogos_com_publico"])+"/"+str(len(rows)))])
        clubs={}
        for n in by:
            rr=[x for x in rows if x["mandante"]==n];pp=[x for x in rr if x["publico"] is not None];rev=[x for x in rr if x["renda"] is not None]
            both=[x for x in rr if x["publico_pagante"] and x["renda"] is not None]
            clubs[n]=(sum(x["publico"] for x in pp),sum(Decimal(str(x["renda"])) for x in rev),len(pp),len(rev),sum(x["publico_pagante"] for x in both),sum(Decimal(str(x["renda"])) for x in both),len(both))
        best=sorted(clubs,key=lambda n:-clubs[n][0]);rev=sorted(clubs,key=lambda n:-clubs[n][1])
        out+=section("O poder da torcida e o poder do caixa",f'{best[0]} teve o maior público acumulado como mandante: {num(clubs[best[0]][0])} entradas. {rev[0]} liderou a arrecadação bruta de seus jogos em casa, com {money(clubs[rev[0]][1])}. Uma torcida numerosa e uma bilheteria expressiva são grandezas relacionadas, mas o preço e a composição dos ingressos também importam.')
        out+=bar_chart("Cinco maiores rendas brutas dos mandantes",[(n,float(clubs[n][1])/1e6) for n in rev[:5]]," mi")
        hi=max((x for x in rows if x["publico"] is not None),key=lambda x:x["publico"]);lo=min((x for x in rows if x["publico"] is not None),key=lambda x:x["publico"]); richest=max((x for x in rows if x["renda"] is not None),key=lambda x:x["renda"])
        out+=section("Os extremos do espetáculo",f'A maior plateia registrada foi {num(hi["publico"])} em {hi["mandante"]} × {hi["visitante"]}, no {hi["estadio"]}, R{hi["rodada"]}. A menor foi {num(lo["publico"])} em {lo["mandante"]} × {lo["visitante"]}. A maior renda individual foi {money(richest["renda"])} no jogo {richest["mandante"]} × {richest["visitante"]}. O contraste ilustra a heterogeneidade do mercado de estádios brasileiro, sem permitir inferir taxa de ocupação quando a capacidade operacional não está disponível.')
        both=[x for x in rows if x["publico_pagante"] and x["renda"] is not None]
        if both:out+=p(f'Em {len(both)} jogos com pagantes e renda simultaneamente informados, a razão agregada entre renda bruta e pagantes foi {money(sum(x["renda"] for x in both)/sum(x["publico_pagante"] for x in both))}. É uma razão de receitas, não o preço de um ingresso específico. As partidas sem pagantes não entram no cálculo.')
        out+=section("Quanto cada clube ganhou? O que se sabe e o que não se sabe","É possível apurar quanto cada mandante arrecadou em bilheteria bruta, mas não atribuir esse total integralmente ao caixa do clube. A classificação também influencia os contratos de transmissão, cuja distribuição depende do bloco comercial, audiência, deduções e outros componentes. Não encontramos uma tabela definitiva de valores líquidos por colocação de 2026.")
        out+='<p>O '+link(TV,"UmDois Esportes (25/09/2026)")+' descreve a divisão de direitos de transmissão: a parcela de desempenho representa 30% em ambos os blocos, com critérios diferentes nas demais parcelas. O '+link(GE,"ge/Gato Mestre (29/11/2026)")+' registrou prêmios de outras competições, sem a parcela final do Brasileiro: Palmeiras R$ 246,94 milhões, Flamengo R$ 83,10 milhões, Fluminense R$ 66,99 milhões e Grêmio R$ 61,84 milhões. São valores de um levantamento anterior ao fim do ano, não receitas exclusivas da Série A.</p>'
    else:
        clubs={}
        out+=note("A cobertura documental de público/renda não corresponde integralmente aos resultados desta revisão. Não publicamos totais ou rankings econômicos a partir de bases incompatíveis.")
    s=extras.get("supplements");rank=extras.get("rankings")
    if s:
        leaders=s["leaders"];g=leaders["artilharia"];ass=leaders["assistencias"]
        if g and ass:
            maxg=max(x["gols"] for x in g);maxa=max(x["assistencias"] for x in ass)
            scorers=[x for x in g if x["gols"]==maxg];passers=[x for x in ass if x["assistencias"]==maxa]
            out+=section("Os homens que deram nome aos gols",f'A artilharia pertence a '+", ".join(f'{x["nome"]} ({x["time"]})' for x in scorers)+f', com {maxg} gols. '+", ".join(f'{x["nome"]} marcou em média {num(x["media_por_jogo"],2)} por aparição' for x in scorers)+". A igualdade no total não implica uma igualdade de frequência.",f'Na criação, '+", ".join(f'{x["nome"]} ({x["time"]})' for x in passers)+f' lidera com {maxa} assistências. A métrica identifica o último passe registrado que originou o gol; não mede todas as chances criadas ou a qualidade do trabalho sem bola.')
            out+=bar_chart("Artilharia — cinco primeiros",[(x["nome"],x["gols"]) for x in g[:5]]," gols")
            out+=bar_chart("Assistências — cinco primeiros",[(x["nome"],x["assistencias"]) for x in ass[:5]],"",maxa)
            combined=defaultdict(lambda:[0,0])
            for x in g:combined[(x["nome"],x["time"])][0]+=x["gols"]
            for x in ass:combined[(x["nome"],x["time"])][1]+=x["assistencias"]
            n,v=max(combined.items(),key=lambda kv:sum(kv[1]))
            out+=p(f'{n[0]}, do {n[1]}, lidera ou divide a liderança no cruzamento por nome e clube de gols e assistências: {v[0]} gols e {v[1]} passes para gol, {sum(v)} participações. Trata-se de uma soma descritiva, sem ponderar a dificuldade de cada lance.')
        if rank:
            out+=section("O jogo além do placar","O AF-Score sintetiza dimensões de desempenho coletivo. A classificação premia pontos, não domínio territorial nem qualidade de chances. Por isso, divergências entre os dois rankings são uma pauta, não um erro automático. O AF-Player e o AF-Squad ainda são experimentais, com cobertura parcial; não se atribui a eles o prêmio definitivo de melhor jogador ou elenco.")
    # Dated, cross-competition prizes reported by ge/Gato Mestre, not Série A distributions.
    prizes={"Palmeiras":246938048,"Flamengo":83100624,"Fluminense":66993632,"Grêmio":61837760,"Corinthians":55872928,"Atlético-MG":50561600,"Vasco da Gama":45976800,"Cruzeiro":38208448,"Mirassol":36162864,"Santos":24757280,"Botafogo":21874240,"São Paulo":16771680,"Bragantino":15313200,"Vitória":14900000,"Internacional":9000000,"Chapecoense":5650000,"Remo":5200000,"Bahia":5171200,"Athletico-PR":5000000,"Coritiba":2000000}
    angles={
      "Flamengo":"O título nasceu de uma campanha que cresceu no returno: o time combinou regularidade fora de casa com produção ofensiva. A disputa pelo primeiro lugar não terminou como começou.",
      "Palmeiras":"A liderança do primeiro turno mostrou a força de uma campanha que depois perdeu velocidade. O vice-campeonato não apaga a conquista continental, mas são duas histórias esportivas distintas.",
      "Cruzeiro":"A arrancada do returno transformou a disputa pelo pódio. O melhor recorte da segunda metade foi construído sem que a campanha inteira tivesse a mesma consistência.",
      "Fluminense":"O peso dos jogos em casa explica parte importante da campanha. Comparar o desempenho no mando com o visitante ajuda a entender a distância para os dois primeiros.",
      "Bahia":"A campanha tem uma característica pouco vistosa e valiosa em pontos corridos: consistência. O quinto lugar resultou do equilíbrio entre as metades, não de uma única arrancada.",
      "Athletico-PR":"O ataque produziu números de destaque, com um protagonista na disputa pela artilharia. O recorte do segundo turno, porém, mostra o custo da perda de pontos na reta final.",
      "Santos":"A reação após a metade da temporada transformou o horizonte do clube. A goleada sobre o Botafogo encerrou uma campanha cujo retorno à parte alta se explica sobretudo pelo segundo turno.",
      "Bragantino":"A força como mandante contrasta com a colheita menor fora de casa. Essa assimetria ajuda a explicar por que a equipe não sustentou o mesmo ritmo em todos os recortes.",
      "Vasco da Gama":"O salto do returno foi um dos movimentos mais relevantes do campeonato. O primeiro turno não foi uma boa medida do que a equipe conseguiria produzir na segunda metade.",
      "Atlético-MG":"O contraste entre casa e fora é uma chave para interpretar a posição intermediária. A equipe somou pontos suficientes para permanecer distante da fronteira final do descenso.",
      "São Paulo":"A campanha foi muito mais produtiva em casa. O desempenho visitante, em comparação, ajuda a dimensionar os pontos que separaram o clube do grupo superior.",
      "Corinthians":"O rendimento do primeiro turno não se repetiu na segunda metade. A vitória da última rodada, embora expressiva, chegou tarde para mudar substancialmente a trajetória acumulada.",
      "Coritiba":"A diferença entre o desempenho medido e o resultado na tabela merece atenção. Josué foi um personagem de criação destacado no levantamento de assistências.",
      "Vitória":"O mando de campo foi o grande sustentáculo da permanência. O contraste entre as pontuações em casa e fora expõe uma vulnerabilidade para a próxima temporada.",
      "Mirassol":"Poucos finais poderiam ser tão apertados: a igualdade esportiva com o Grêmio avançou até os critérios disciplinares. A permanência foi conquistada por pontos; o cartão decidiu a ordem entre ambos.",
      "Grêmio":"A permanência por margem estreita convive com uma campanha de Copa do Brasil que abre uma perspectiva continental. O caso ilustra a independência dos caminhos competitivos.",
      "Botafogo":"O declínio entre os turnos e a quantidade de gols sofridos no segundo recorte explicam mais do que a goleada final isoladamente. A queda não se resume a noventa minutos.",
      "Internacional":"A recuperação necessária não veio. O saldo de gols menos negativo que o de outros rebaixados não compensa a pontuação: a tabela prioriza pontos e vitórias.",
      "Remo":"A queda de rendimento no returno agravou uma campanha que já exigia reação. O público do último jogo também mostra que presença da torcida não se converte automaticamente em resultado.",
      "Chapecoense":"A segunda metade foi mais produtiva que a primeira, mas a distância acumulada não foi revertida. O caso ilustra o custo de um início muito abaixo da média."
    }
    # Specific story angles require the actual 2026 final classification; synthetic
    # fixtures and a future factual correction must not inherit fixed prose.
    canonical=[("Flamengo",82),("Palmeiras",75),("Cruzeiro",72),("Fluminense",63),("Bahia",60),("Athletico-PR",58),("Santos",56),("Bragantino",53),("Vasco da Gama",53),("Atlético-MG",52),("São Paulo",49),("Corinthians",47),("Coritiba",47),("Vitória",44),("Mirassol",44),("Grêmio",44),("Botafogo",43),("Internacional",41),("Remo",32),("Chapecoense",25)]
    real=[(x["time"],x["pontos"]) for x in t]==canonical and d["official_closure"] and a is not None
    out+=section("Vinte clubes, vinte maneiras de viver o mesmo ano","Abaixo, um balanço individual. Cada parágrafo combina pontos, desempenho nos dois turnos e diferença de mando; quando disponível, também a bilheteria bruta dos jogos como mandante.")
    for x in t:
        n=x["time"];a1=first[n];a2=second[n];dh=home[n]["pontos"]-away[n]["pontos"]
        gap=a2["pontos"]-a1["pontos"]
        theme=("A consistência entre as duas metades foi a marca do clube." if gap==0 else "O segundo turno foi o motor da reação." if gap>0 else "A perda de rendimento na segunda metade marcou a trajetória.")
        extra=f' A bilheteria bruta de seus {clubs[n][3]} jogos com renda informada somou {money(clubs[n][1])}, com {num(clubs[n][0])} entradas registradas.' if n in clubs else ""
        if real and n in prizes:extra+=f' Em prêmios de outras competições, o levantamento do ge de 29/11 registrava {money(prizes[n])}; não inclui a distribuição final da Série A.'
        if real:theme=angles[n]
        out+='<div class="ed-match"><h3>'+esc(f'{x["pos"]}º · {n}')+'</h3>'+p(f'{x["pontos"]} pontos, {x["vitorias"]} vitórias e {x["gp"]} gols marcados. {theme} Foram {a1["pontos"]} pontos no turno e {a2["pontos"]} no returno. {home[n]["pontos"]} em casa e {away[n]["pontos"]} fora: uma diferença de {abs(dh)} pontos entre os dois recortes. A defesa sofreu {x["gc"]} gols, para um saldo de {x["sg"]:+d}.'+extra)+'</div>'
    out+=section("As descobertas escondidas nos 380 placares","Os recordes são levantados a partir de todos os resultados e não de uma seleção de partidas famosas. Quando há empate no recorde, citamos os clubes ou partidas conjuntamente.")
    freq=Counter((x["placar_mandante"],x["placar_visitante"]) for x in f); hv=sum(v for (h,a),v in freq.items() if h>a);av=sum(v for (h,a),v in freq.items() if h<a);draw=len(f)-hv-av
    records=[]
    records.extend([f'{hv} vitórias de mandantes ({pct(100*hv/len(f))}).',f'{av} vitórias de visitantes ({pct(100*av/len(f))}).',f'{draw} empates ({pct(100*draw/len(f))}).',f'{freq[(0,0)]} empates sem gols.',f'{sum(v for (h,a),v in freq.items() if h+a>=4)} partidas com quatro gols ou mais.',f'{sum(v for (h,a),v in freq.items() if abs(h-a)>=3)} partidas decididas por pelo menos três gols.',f'{sum(h*v for (h,a),v in freq.items())} gols dos mandantes.',f'{sum(a*v for (h,a),v in freq.items())} gols dos visitantes.',f'Média de {num(total/len(f),2)} gols por jogo.'])
    for (hg,ag),v in freq.most_common(8):records.append(f'O placar {hg} × {ag} ocorreu {v} vezes.')
    for field,label,reverse in [("gp","Melhor ataque",True),("gc","Melhor defesa",False),("gc","Defesa mais vazada",True),("gp","Menor produção ofensiva",False),("vitorias","Mais vitórias",True),("empates","Mais empates",True),("derrotas","Mais derrotas",True),("sg","Maior saldo",True)]:
        val=(max if reverse else min)(x[field] for x in t);records.append(f'{label}: '+", ".join(x["time"] for x in t if x[field]==val)+f' ({val}).')
    for label,group in [("turno",first),("returno",second),("mandante",home),("visitante",away)]:
        for fn,qual in [(max,"maior"),(min,"menor")]:
            val=fn(x["pontos"] for x in group.values());records.append(f'{qual.capitalize()} pontuação no recorte {label}: '+", ".join(n for n,x in group.items() if x["pontos"]==val)+f' ({val} pontos).')
    if s:
        for field,label in [("vitorias","Vitórias seguidas"),("invencibilidade","Invencibilidade"),("sem_vencer","Jejum de vitórias"),("derrotas","Derrotas seguidas")]:
            v=max(x[field] for x in s["streaks"].values());records.append(label+": "+", ".join(n for n,x in s["streaks"].items() if x[field]==v)+f' — {v} jogos.')
        for field,label in [("mais_gols","Maior número de gols"),("maior_margem","Maior margem")]:
            rr=s["records"][field];records.append(label+": "+"; ".join(f'{x["mandante"]} {x["placar"][0]} × {x["placar"][1]} {x["visitante"]} (R{x["rodada"]})' for x in rr)+".")
    det=read(root,"dados-br/jogos-detalhes.json")["jogos"];valid=[(x,goals_for(x,det)) for x in f];valid=[(x,g) for x,g in valid if g or x["placar_mandante"]+x["placar_visitante"]==0]
    if len(valid)==len(f):
        late=sum(minute(g)>=90 for _,gg in valid for g in gg);early=sum(0<=minute(g)<=10 for _,gg in valid for g in gg)
        records.extend([f'{late} gols registrados a partir do minuto 90, incluindo acréscimos.',f'{early} gols registrados até o minuto 10.'])
        firstwins=turnarounds=0
        for x,gg in valid:
            if not gg:continue
            _,hn,an=key(x);h,v=x["placar_mandante"],x["placar_visitante"];winner=hn if h>v else an if v>h else None
            scorer=sorted(gg,key=minute)[0].get("time")
            firstwins+=int(winner is not None and scorer==winner);turnarounds+=int(winner is not None and scorer in (hn,an) and scorer!=winner)
        records.extend([f'{firstwins} vitórias da equipe que marcou primeiro.',f'{turnarounds} vitórias de equipes que sofreram o primeiro gol.'])
    if a:
        records.extend([f'{num(public["total_publico"])} entradas no total.',f'{money(public["renda_total"])} de renda bruta documentada.',f'Maior público individual: {num(hi["publico"])}.',f'Menor público individual: {num(lo["publico"])}.',f'Maior renda individual: {money(richest["renda"])}.',f'{len(both)} partidas com renda e pagantes simultaneamente informados.'])
    records.extend([f'{sum(v for (hg,ag),v in freq.items() if hg==0 or ag==0)} partidas em que pelo menos um time não marcou.',f'{sum(v for (hg,ag),v in freq.items() if hg>0 and ag>0)} partidas com gols dos dois lados.',f'{sum(v for (hg,ag),v in freq.items() if abs(hg-ag)==1)} partidas decididas por um gol.',f'{sum(v for (hg,ag),v in freq.items() if hg+ag>=5)} partidas com cinco gols ou mais.'])
    if d["official_discipline"]:
        cards=d["official_discipline"];records.extend([f'{sum(x["ca"] for x in cards)} cartões amarelos oficiais.',f'{sum(x["cv"] for x in cards)} cartões vermelhos oficiais.',"Mais amarelos: "+", ".join(x["time"] for x in cards if x["ca"]==max(y["ca"] for y in cards))+".","Mais vermelhos: "+", ".join(x["time"] for x in cards if x["cv"]==max(y["cv"] for y in cards))+"."])
    out+='<details open><summary>'+str(len(records))+' descobertas e recordes do campeonato</summary><ol>'+''.join('<li>'+esc(x)+'</li>' for x in records)+'</ol></details>'
    return out+sources((CBF_URL,"Tabela oficial"),("/dados-br/estatisticas-competicao.json","Base de estatísticas e bilheterias"),("/dados-br/lideres-jogadores.json","Artilharia e assistências"),("/dados-br/auditoria-reconciliacao-publicos.json","Auditoria de público e renda"))

def prediction(d,root,a,position):
    m=a["metrics"];rows=a["matches"];n=m["jogos"];actual={x["time"]:x["pos"] for x in d["classification"]};r38=[x for x in rows if x["rodada"]==38]
    out=figure("auditoria",str(m["placares_exatos"])+" PLACARES","O teste da matemática",root)+lead(f'Não existe retrospectiva honesta de um modelo de previsão sem o registro do que ele disse antes de a bola rolar. Em 2026, {n} das 380 partidas têm essa prova documental. O AF-Previsão acertou {m["acertos_ved_top1"]} desfechos entre {m["previsoes_ved_top1_avaliaveis"]} avaliáveis e {m["placares_exatos"]} placares exatos. Os demais jogos não foram transformados retrospectivamente em previsões.')
    out+=fact_cards([("V/E/D agregado",pct(m["taxa_ved_top1_pct"])),("Placar exato",pct(m["taxa_placar_exato_pct"])),("Top 3",pct(m["taxa_top3_pct"]))])
    out+=section("Acertar o vencedor é uma coisa. Acertar o placar é outra.","O desfecho agrega todas as possibilidades de vitória de cada lado e de empate; o placar modal é a combinação individual de gols de maior probabilidade. Uma equipe pode ser favorita e, ainda assim, o 1 a 1 ser o placar isolado mais provável. Comparar as duas taxas como se fossem a mesma previsão seria uma distorção.",f'Dos {n} confrontos, o placar real esteve entre os três mais prováveis em {m["top3_confirmados"]} ocasiões. Os erros do modelo também fazem parte do balanço: {m["previsoes_ved_top1_avaliaveis"]-m["acertos_ved_top1"]} desfechos agregados não foram acertados e {n-m["placares_exatos"]} placares modais não se concretizaram. A amostra documental não é aleatória; os percentuais não são uma promessa para 2027.')
    out+=section("O último teste: dez jogos e nenhuma segunda chance",f'Na rodada 38, a coorte inclui {len(r38)} partidas. O algoritmo acertou {sum(x["acerto_ved_top1"] is True for x in r38)} desfechos agregados, {sum(x["acerto_exato"] for x in r38)} placares modais e {sum(x["acerto_top3"] for x in r38)} resultados no Top 3. As previsões abaixo foram preservadas antes do jogo, não alteradas depois da conclusão.')
    for x in r38:
        out+='<div class="ed-match"><h3>'+esc(fixture(x))+'</h3>'+p(f'Previsto: {ps(x["placar_modal"])}; real: {ps(x["placar_final"])}. '+("Placar exato. " if x["acerto_exato"] else "Placar modal diferente. ")+("Desfecho agregado correto. " if x["acerto_ved_top1"] else "Desfecho agregado não acertado ou não avaliável. ")+("Resultado no Top 3." if x["acerto_top3"] else "Resultado fora do Top 3."))+'</div>'
    exact=sorted((x for x in rows if x["acerto_exato"]),key=lambda x:(x["probabilidade_modal_pct"],x["rodada"]))
    if exact:
        e=exact[0];out+=section("Os placares cravados",f'O acerto exato com menor probabilidade modal atribuída foi {fixture(e)} (R{e["rodada"]}), {ps(e["placar_final"])}, com {pct(e["probabilidade_modal_pct"])}. Um placar exato raramente é provável em termos absolutos: acertá-lo não demonstra certeza anterior ao jogo.')
        out+='<details><summary>Todos os '+str(len(exact))+' placares exatos, com prova Git</summary><ol>'+''.join('<li>'+esc(f'R{x["rodada"]} · {fixture(x)} · {ps(x["placar_final"])} · {pct(x["probabilidade_modal_pct"])}')+' · '+link("https://github.com/LAERCIOREHEM/formuladogol/commit/"+x["commit_prova"],"snapshot")+'</li>' for x in exact)+'</ol></details>'
    misses=sorted((x for x in rows if x["acerto_ved_top1"] is False),key=lambda x:-max(x["p_ved"].values()))
    if misses:
        out+=section("As zebras que o modelo não viu","A seleção a seguir ordena os erros pelo grau de confiança atribuído ao desfecho favorito. Um resultado improvável não é impossível, e um único erro não prova má calibração.")
        for x in misses[:5]:
            out+=p(f'R{x["rodada"]}, {fixture(x)}: a categoria favorita ({x["palpite_ved_top1"]}) recebeu {pct(100*max(x["p_ved"].values()))}; aconteceu {ps(x["placar_final"])} ({x["resultado_ved_observado"]}).')
    full=[(int(k),v) for k,v in a["by_round"].items() if v["jogos"]==10]
    if full:
        best=max(v["taxa_ved_top1_pct"] for _,v in full);worst=min(v["taxa_ved_top1_pct"] for _,v in full)
        out+=section("O termômetro da temporada",f'Entre rodadas com dez previsões avaliadas, o melhor percentual de desfechos foi {pct(best)}, na(s) rodada(s) '+", ".join(str(k) for k,v in full if v["taxa_ved_top1_pct"]==best)+f'; o menor, {pct(worst)}, na(s) rodada(s) '+", ".join(str(k) for k,v in full if v["taxa_ved_top1_pct"]==worst)+". Rodadas incompletas não disputam esse recorde. Não atribuímos as diferenças a uma mudança de algoritmo sem evidência.")
        out+=bar_chart("Desfechos certos por rodada completa",[(f"R{k}",v["taxa_ved_top1_pct"]) for k,v in sorted(full)],"%",100)
    hist=read(root,"dados-br/historico-probabilidades.json");snap=hist["snapshots"];timelines=build_timelines(hist)
    out+=section("Quando o campeão virou favorito?",f'O primeiro snapshot global preservado no histórico é de {date(snap[0]["gerado_em"])}. Há {len(snap)} registros encadeados até {date(snap[-1]["gerado_em"])}. Não existe nesta base uma previsão de janeiro que autorize afirmar que o campeão ou os rebaixados foram cravados antes do início do campeonato.')
    champion=d["classification"][0]["time"];flips=[];last=None
    for ss in snap:
        cs=[x for x in ss["clubes"] if isinstance(x.get("campeao_pct"),(int,float))]
        if not cs:continue
        best=max(x["campeao_pct"] for x in cs);fav=tuple(sorted(x["clube"] for x in cs if x["campeao_pct"]==best))
        if fav!=last:flips.append((ss["gerado_em"],fav,best));last=fav
    for timestamp,fav,best in flips:
        out+=p(f'{date(timestamp)} — favoritismo ao título: '+", ".join(fav)+f', {pct(best)}. É a primeira observação disponível desta mudança, não o instante exato em que a probabilidade se alterou.')
    if snap:
        first_champ=next((ss for ss in snap if any(x["clube"]==champion and x.get("campeao_pct")==max(y.get("campeao_pct") or 0 for y in ss["clubes"]) for x in ss["clubes"])),None)
        if first_champ:out+=p(f'{champion} apareceu pela primeira vez como favorito ou cofavorito nos registros em {date(first_champ["gerado_em"])}.')
        for team in [x["time"] for x in d["classification"][-4:]]:
            risk=[(ss["gerado_em"],x["rebaixamento_pct"]) for ss in snap for x in ss["clubes"] if x["clube"]==team and isinstance(x.get("rebaixamento_pct"),(int,float))]
            if risk:out+=p(f'{team}: risco de queda de {pct(risk[0][1])} no primeiro registro ({date(risk[0][0])}) e {pct(risk[-1][1])} no último ({date(risk[-1][0])}).')
    out+=section("A posição de cada clube: primeiro acerto, último acerto e estabilidade","A posição projetada é a classificação projetada inteira publicada; não arredondamos a posição média para criar um acerto. O primeiro acerto pode ser transitório, enquanto o acerto sustentado é a primeira observação a partir da qual todos os registros posteriores mantêm a posição final. A antecedência é medida por jogos ainda não disputados pelo clube, não por número de rodadas de calendário.")
    entries=[]
    for team,pos in actual.items():
        rr=[x for x in timelines.get(team,[]) if isinstance(x.get("posicao_projetada"),int) and 1<=x["jogos_atuais"]<=37]
        if not rr:continue
        hits=[x for x in rr if x["posicao_projetada"]==pos]
        durable=next((x for i,x in enumerate(rr) if all(y["posicao_projetada"]==pos for y in rr[i:])),None)
        entries.append((team,pos,rr[0],rr[-1],hits,durable))
    if entries:
        early=min((v for v in entries if v[4]),key=lambda v:v[4][0]["gerado_em"],default=None)
        latest=max((v for v in entries if v[4]),key=lambda v:v[4][0]["gerado_em"],default=None)
        if early and latest:
            out+=p(f'O primeiro acerto registrado mais antigo entre os clubes analisáveis foi {early[0]} ({early[1]}º), em {date(early[4][0]["gerado_em"])}. O primeiro acerto mais tardio foi {latest[0]} ({latest[1]}º), em {date(latest[4][0]["gerado_em"])}. Empates de data podem ocorrer; a lista abaixo conserva todos os clubes.')
        out+=p(f'A primeira e a última projeção elegível de cada clube acertaram respectivamente {sum(v[2]["posicao_projetada"]==v[1] for v in entries)} e {sum(v[3]["posicao_projetada"]==v[1] for v in entries)} posições, entre {len(entries)} clubes. O histórico é íntegro no congelamento, mas a anterioridade de cada snapshot global não recebe a mesma certificação por partida do E1/E3.')
    for team,pos,first,last,hits,durable in entries:
        intro=f'{team} terminou em {pos}º. Em {date(first["gerado_em"])} (após {first["jogos_atuais"]} jogos), a posição projetada era {first["posicao_projetada"]}ª; a última foi {last["posicao_projetada"]}ª.'
        hit=(f' Primeiro acerto: {date(hits[0]["gerado_em"])}, com {38-hits[0]["jogos_atuais"]} partidas ainda por disputar.' if hits else " A posição exata não apareceu nos registros elegíveis.")
        stay=(f' Acerto sustentado desde {date(durable["gerado_em"])} (após {durable["jogos_atuais"]} jogos).' if durable else " Não houve acerto mantido até a última projeção.")
        out+='<div class="ed-match"><h3>'+esc(team)+'</h3>'+p(intro+hit+stay)+'</div>'
    if entries:
        misses0=sorted(entries,key=lambda v:-abs(v[2]["posicao_projetada"]-v[1]))
        out+=p("Os maiores desvios na primeira projeção elegível foram "+ "; ".join(f'{v[0]}: {v[2]["posicao_projetada"]}º estimado contra {v[1]}º final' for v in misses0[:5])+". A diferença mede posição, não qualidade do modelo em cada partida.")
    out+=section("AF-Score: fotografia do desempenho, não previsão","O histórico AF-Score 2.0 é recalculado a partir de resultados e boxscores por amostras iguais de jogos. É legítimo comparar a posição desse ranking com o resultado final, mas não chamar essa comparação de previsão originalmente publicada no início do ano.")
    try:
        hs=read(root,"dados-br/historico-ranking-desempenho.json")["snapshots"]
        first=next(x for x in hs if x.get("jogos_por_clube")==5 and x.get("fechado"));r=first["ranking"]
        comparisons=[(x["time"],x["pos"],actual[x["time"]]) for x in r if x["time"] in actual]
        exacts=[n for n,s,f in comparisons if s==f];largest=sorted(comparisons,key=lambda x:-abs(x[1]-x[2]))[:5]
        out+=p(f'Após cinco partidas por clube, {len(exacts)} dos {len(comparisons)} lugares no ranking recalculado coincidiam com a posição final. '+(", ".join(exacts)+"." if exacts else "Nenhum clube coincidiu exatamente.")+" Os maiores desvios foram "+ "; ".join(f'{n}: {s}º no AF-Score, {f}º na tabela final' for n,s,f in largest)+". Essa é uma análise retrospectiva de desempenho, sem alegação de prognóstico contemporâneo.")
        af_history=defaultdict(list)
        for snap in sorted(hs,key=lambda z:z.get("jogos_por_clube") or 0):
            games=snap.get("jogos_por_clube")
            if not snap.get("fechado") or not isinstance(games,int) or not 5<=games<=37:continue
            for x in snap["ranking"]:
                if x["time"] in actual:af_history[x["time"]].append((games,x["pos"]))
        out+='<details><summary>AF-Score histórico: quando cada clube coincidiu com a posição final</summary><ol>'
        for team,pos in actual.items():
            series=af_history.get(team,[]);hits=[g for g,v in series if v==pos]
            if not series:continue
            out+='<li>'+esc(f'{team}: primeiro marco {series[0][1]}º após {series[0][0]} jogos; '+(f'primeira coincidência após {hits[0]} jogos; última após {hits[-1]} jogos.' if hits else 'nenhuma coincidência até o marco de 37 jogos.')+f' Posição final {pos}º.')+'</li>'
        out+='</ol></details>'
        current=read(root,"dados-br/ranking-desempenho.json")["ranking"]
        if all(x["jogos"]==38 for x in current):
            ordered=sorted(current,key=lambda x:-x["score"]);comp=[(x["time"],1+sum(y["score"]>x["score"] for y in ordered),actual[x["time"]]) for x in ordered]
            out+=p("No balanço final, os maiores contrastes entre desempenho e pontos foram "+ "; ".join(f'{n}: {s}º no índice, {f}º na tabela' for n,s,f in sorted(comp,key=lambda x:-abs(x[1]-x[2]))[:5])+". Isso permite levantar hipóteses sobre conversão de desempenho em pontos, mas não prova suas causas.")
    except (KeyError,StopIteration,TypeError,OSError):out+=note("A série comparável de AF-Score não está disponível para esta revisão.")
    milestones=[x for x in position["milestones"] if x["posicao"]["mae"] is not None and x["posicao"]["n"]==20]
    if milestones:
        first,last=milestones[0],milestones[-1]
        out+=section("O futuro ficou menos incerto",f'O erro médio absoluto da posição esperada caiu de {num(first["posicao"]["mae"],2)} após {first["apos_jogos"]} partidas por clube para {num(last["posicao"]["mae"],2)} após {last["apos_jogos"]}. A diminuição de incerteza à medida que restam menos jogos é natural; não é prova isolada de superioridade estatística.')
    out+=section("O veredito, sem propaganda",f'O Brier multiclasse dividido por três foi {num(m["brier_multiclasse_div3"],4)} e o Log Loss {num(m["log_loss"],4)}. Valores menores indicam previsões probabilísticas melhores nessas métricas. A comparação metodológica, a calibração, os intervalos e os denominadores por recorte permanecem no painel científico. Esta reportagem não extrapola a coorte nem garante resultado futuro.')
    return out+sources(("/analises/sc-r2-2026-painel.html","Painel científico completo"),("/analises/sc-r2-2026-metricas.json","Métricas auditadas"),("/dados-br/historico-probabilidades.json","Histórico congelado"),("/dados-br/historico-ranking-desempenho.json","Histórico AF-Score"))
