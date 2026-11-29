import concurrent.futures, hashlib, html, json, re, urllib.parse, urllib.request
from pathlib import Path
from html.parser import HTMLParser
OUT=Path("r7-brand-evidence");OUT.mkdir(exist_ok=True)
SOURCES={
"globo":["https://somos.globo.com/marcas/"],
"sportv":["https://somos.globo.com/marcas/"],
"premiere":["https://somos.globo.com/marcas/"],
"ge-tv":["https://somos.globo.com/marcas/","https://globoads.globo.com/para-o-seu-negocio/produtos-e-solucoes-globo/ge-tv"],
"cazetv":["https://www.casacazetv.com.br/","https://commons.wikimedia.org/wiki/File:Caz%C3%A9TV_wordmark.svg"],
"prime-video":["https://press.aboutamazon.com/logos","https://www.primevideo.com/"],
"record":["https://record.r7.com/record-apresenta-logomarca-atualizada-e-moderna-06112023/","https://record.r7.com/"],
"sbt":["https://www.sbt.com.br/institucional"],
"espn":["https://espn.design/","https://espnpressroom.com/feature/espns-new-brand-identity-built-for-how-fans-live-sports/","https://www.espn.com.br/"],
"disney-plus":["https://press.disneyplus.com/about/disney-plus-logo-2024"],
"paramount-plus":["https://www.paramountplus.com/br/"]}
# Round 2: named copies with explicit original attribution, plus official distributor asset.
SOURCES["globo"] += ["https://commons.wikimedia.org/wiki/File:TV_Globo_logo_(April_2025).png","https://commons.wikimedia.org/wiki/File:TV_Globo_2025.svg"]
SOURCES["sportv"] += ["https://commons.wikimedia.org/wiki/File:SporTV_2021.png","https://commons.wikimedia.org/wiki/File:Logotipo_do_SporTV_(2021).svg"]
SOURCES["premiere"] += ["https://commons.wikimedia.org/wiki/File:Premiere_(2017)_logo.png","https://commons.wikimedia.org/wiki/File:Logotipo_do_Premiere_(2017).svg"]
SOURCES["ge-tv"] += ["https://commons.wikimedia.org/wiki/File:GE_TV_logo.png","https://commons.wikimedia.org/wiki/File:Logo_GE_TV.svg"]
SOURCES["record"] += ["https://commons.wikimedia.org/wiki/File:Logomarca_da_Record_(2023).webp"]
SOURCES["espn"] += ["https://commons.wikimedia.org/wiki/File:ESPN_wordmark.svg"]
DIRECT={
"sportv":[("https://commons.wikimedia.org/wiki/File:Logotipo_do_SporTV_(2021).svg","https://mondrian.claro.com.br/channels/default/sportv.svg")],
"disney-plus":[("https://press.disneyplus.com/about/disney-plus-logo-2024","https://lumiere-a.akamaihd.net/v1/images/a8e5567d1658de062d95d079ebf536b0_4096x2309_6dedcc02.png?region=0,3,4096,2304")],
"paramount-plus":[("https://www.paramountplus.com/br/","https://wwwimage-us.pplusstatic.com/base/files/cbs_page_attribute/33/18/6/image_da86bcff-040c-4c35-9029-c18dd033115e.svg")],
"cazetv":[("https://commons.wikimedia.org/wiki/File:Caz%C3%A9TV_wordmark.svg","https://upload.wikimedia.org/wikipedia/commons/9/9b/Caz%C3%A9TV_wordmark.svg")]}
# Targeted final provenance comparison, not a blanket approval.
SOURCES={k:SOURCES[k] for k in ("globo","record","espn")}
SOURCES["globo"] += ["https://guiademarcas.globo/Public/marca/1","https://redeglobo.globo.com/"]
SOURCES["espn"] += ["https://commons.wikimedia.org/wiki/File:ESPN_wordmark.svg","https://support.espn.com/hc/en-us/articles/360039139792-What-does-ESPN-stand-for"]
DIRECT={
"globo":[("https://somos.globo.com/marcas/","https://mondrian.claro.com.br/channels/default/globo.svg"),("https://somos.globo.com/marcas/","https://mondrian.claro.com.br/channels/default/tv-globo.svg")],
"record":[("https://record.r7.com/record-apresenta-logomarca-atualizada-e-moderna-06112023/","https://mondrian.claro.com.br/channels/default/record.svg"),("https://record.r7.com/","https://mondrian.claro.com.br/channels/default/record-tv.svg")],
"espn":[("https://commons.wikimedia.org/wiki/File:ESPN_wordmark.svg","https://thumb.wikimedia.org/wikipedia/commons/thumb/2/2f/ESPN_wordmark.svg/330px-ESPN_wordmark.svg.png?utm_campaign=index&utm_content=thumbnail&utm_source=commons.wikimedia.org"),("https://espnpressroom.com/feature/espns-new-brand-identity-built-for-how-fans-live-sports/","https://mondrian.claro.com.br/channels/default/espn.svg")]}
HOSTS=("claro.com.br","globo.com","glbimg.com","globoads.com","casacazetv.com.br","wikimedia.org","aboutamazon.com","amazon.com","media-amazon.com","primevideo.com","r7.com","record.com.br","sbt.com.br","espn.com","espn.com.br","espncdn.com","espn.design","espnpressroom.com","disneyplus.com","akamaihd.net","paramountplus.com","pplusstatic.com","paramountpressexpress.com","paramount.com")
def allowed(u):
    p=urllib.parse.urlsplit(u)
    return p.scheme=="https" and not p.username and not p.password and p.port in (None,443) and any(p.hostname==h or (p.hostname or "").endswith("."+h) for h in HOSTS)
class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        if not allowed(newurl):raise ValueError("redirect blocked")
        return super().redirect_request(req,fp,code,msg,headers,newurl)
opener=urllib.request.build_opener(Redirect())
def fetch(url,limit):
    if not allowed(url):raise ValueError("host blocked")
    req=urllib.request.Request(url,headers={"User-Agent":"FDG brand provenance audit/1.0 (public source retrieval)","Accept":"*/*"})
    with opener.open(req,timeout=12) as f:
        data=f.read(limit+1)
        if len(data)>limit:raise ValueError("size limit")
        return data,f.headers.get_content_type(),f.geturl()
class Parser(HTMLParser):
    def __init__(self):super().__init__();self.items=[]
    def handle_starttag(self,tag,attrs):
        a=dict(attrs);desc=" ".join(str(a.get(k,"")) for k in ("alt","title","aria-label","class","id"))
        for k in ("src","data-src","href","content","srcset"):
            v=a.get(k,"")
            if v and k=="srcset":v=v.split(",")[0].strip().split(" ")[0]
            if v and re.search(r"\.(?:svg|png|webp|jpe?g)(?:[?#]|$)",v,re.I):self.items.append((v,desc))
def rank(brand,url,desc):
    s=urllib.parse.unquote(url+" "+desc).lower()
    names={"globo":["globo"],"ge-tv":["ge-tv","getv","ge tv","ge_tv"],"sportv":["sportv","spor tv"],"prime-video":["prime video","prime_video","prime-video","primevideo"],"disney-plus":["disney+","disney-plus","disneyplus","disney"],"paramount-plus":["paramount+","paramount","pplus"],"cazetv":["cazé","caze"],"record":["record"],"sbt":["sbt"],"espn":["espn"],"premiere":["premiere"]}[brand]
    return 5*any(x in s for x in names)+3*("logo" in s or "marca" in s)+int(".svg" in s)
def collect(brand):
    results=[];candidates=[(99,p,u,"direct official page link or attributed source") for p,u in DIRECT.get(brand,[])]
    for page in SOURCES[brand]:
        try:
            data,ct,final=fetch(page,5_000_000)
            p=Parser();p.feed(data.decode("utf8","replace"))
            for v in re.findall(r'https?://[^"\'\s<>\\]+?\.(?:svg|png|webp|jpe?g)(?:\?[^"\'\s<>\\]*)?',data.decode("utf8","replace"),re.I):p.items.append((html.unescape(v),"embedded URL"))
            for v,desc in p.items:
                u=urllib.parse.urljoin(final,v);score=rank(brand,u,desc)
                if "commons.wikimedia.org/wiki/File:" in page and ("thumb.wikimedia.org" in u or "upload.wikimedia.org" in u) and score>=5:score+=10
                if allowed(u) and score>=5:candidates.append((score,page,u,desc[:180]))
        except Exception as e:results.append({"page":page,"error":str(e)})
    seen=set();count=0
    for score,page,url,desc in sorted(candidates,reverse=True):
        if url in seen:continue
        seen.add(url)
        if count>=8:break
        count+=1
        try:
            raw,ct,final=fetch(url,8_000_000)
            if not ct.startswith("image/"):raise ValueError("not an image: "+ct)
            suffix={"image/svg+xml":".svg","image/png":".png","image/webp":".webp","image/jpeg":".jpg"}.get(ct)
            if not suffix:raise ValueError("unsupported image: "+ct)
            name=f"{brand}-{count:02d}{suffix}";(OUT/name).write_bytes(raw)
            results.append({"file":name,"page":page,"url":url,"final_url":final,"description":desc,"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"score":score,"status":"candidate_not_approved"})
        except Exception as e:results.append({"page":page,"url":url,"error":str(e)})
    return brand,results
with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
    report=dict(pool.map(collect,SOURCES))
(OUT/"report.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
for brand,records in report.items():
    print(brand, json.dumps(records,ensure_ascii=False))
print("Candidate retrieval only; no automatic approval or deploy.")
