#!/usr/bin/env python3
"""Read-only SC-R2 pre-final production proof; no secrets, mutations or paid providers."""
import hashlib,json,re,time,sys
from pathlib import Path
from html.parser import HTMLParser
from urllib.request import Request,urlopen
from urllib.error import HTTPError
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from af_season_freeze import inspect
SITE="https://formuladogol.com.br"
PUSH="https://push.formuladogol.com.br"
def get(url):
    req=Request(url,headers={"User-Agent":"FDG-SC-R2-Arming-Smoke/1","Cache-Control":"no-cache","Accept-Encoding":"identity"})
    try:
        with urlopen(req,timeout=35) as r:
            assert r.geturl().split("?")[0]==url.split("?")[0], "unexpected redirect"
            return r.status,r.read()
    except HTTPError as e:
        return e.code,b""
def good(url):
    status,raw=get(url)
    assert status==200,(url,status)
    return raw
def check():
    state=inspect(ROOT)
    assert state["state"]=="WAITING_FINAL" and state["concluded"]==370 and state["remaining"]==10 and not state["official_closure_certified"]
    print("SC-R1 repository: eight frozen SHA-256",json.dumps(state["sha256"],sort_keys=True),flush=True)
    # Poll only small HTML, bounded; never change preferences or send a push.
    for n in range(16):
        status,raw=get(SITE+"/alertas.html?sc_r2_arm=1")
        html=raw.decode("utf-8",errors="replace")
        if status==200 and 'id="fdg-editorial-consent"' in html and "br-push.js?v=20261201-sc-r2-editorial" in html:break
        if n==15:raise AssertionError("Alertas deployment not visible")
        time.sleep(15)
    class ConsentParser(HTMLParser):
        def __init__(self):
            super().__init__();self.inside=False;self.found=0;self.inputs=[];self.buttons=[];self.text=[]
        def handle_starttag(self,tag,attrs):
            attrs=dict(attrs)
            if tag=="section" and attrs.get("id")=="fdg-editorial-consent":
                self.inside=True;self.found+=1
            elif self.inside and tag=="input":self.inputs.append(attrs)
            elif self.inside and tag=="button":self.buttons.append(attrs)
        def handle_endtag(self,tag):
            if self.inside and tag=="section":self.inside=False
        def handle_data(self,data):
            if self.inside:self.text.append(data)
    parsed=ConsentParser();parsed.feed(html)
    assert parsed.found==1 and len(parsed.inputs)==1 and len(parsed.buttons)==1, "consent structure"
    control=parsed.inputs[0];button=parsed.buttons[0];content=" ".join(parsed.text)
    assert control.get("type")=="checkbox" and "disabled" in control and "checked" not in control, ("unsafe initial consent",control)
    assert button.get("type")=="button" and "disabled" in button and "Salvar preferência" in content, ("explicit save missing",button)
    assert "desativado por padrão" in content.lower(), "default-off notice missing"
    print("LIVE consent DOM:",json.dumps({"input":control,"button":button},ensure_ascii=False),flush=True)
    js=good(SITE+"/js/br-push.js?v=20261201-sc-r2-editorial")
    assert hashlib.sha256(js).digest()==hashlib.sha256((ROOT/"js/br-push.js").read_bytes()).digest()
    print("LIVE Alertas: consent section default off, explicit save, published JS exact SHA256",flush=True)
    status=json.loads(good(PUSH+"/v1/editorial-2026/status"))
    assert status["ok"] is True and status["version"]==1 and status["window"]=="closed"
    assert status["articles"]==0 and status["deliveries"]==[] and isinstance(status["optIns"],int) and status["optIns"]>=0
    print("LIVE editorial Worker:",json.dumps(status,sort_keys=True),flush=True)
    core=json.loads(good(SITE+"/dados-br/af-core-manifest.json"))
    assert core["forecast_state"]=="FROZEN" and core["forecast_revision"]==state["forecast_revision"] and core["forecast_concluded"]==370 and core["forecast_remaining"]==10 and core["closure_state"]=="WAITING_FINAL"
    assert core["concluidos"]==370 and core["restantes"]==10
    print("LIVE core:",json.dumps({k:core[k] for k in ("forecast_state","forecast_revision","forecast_concluded","forecast_remaining","concluidos","restantes","closure_state")}),flush=True)
    excluded={"dados-br/probabilidades-bolao.json","dados-br/auditoria-probabilidades-jogos.json"}
    for path,h in state["sha256"].items():
        if path in excluded:continue
        raw=good(SITE+"/"+path)
        assert hashlib.sha256(raw).hexdigest()==h,(path,"public hash mismatch")
        print("LIVE HASH",path,h,flush=True)
    for n in ("r38.html","retrospectiva.html","auditoria.html","painel.html","metricas.csv","metricas.json","manifest.json"):
        code,_=get(SITE+"/analises/sc-r2-2026-"+n)
        assert code in (404,410),(n,code,"premature final publication")
    print("SC-R2 LIVE ARMING PASS: Worker, Alertas, 8 repository pins, 6 public pins, 370/10 FROZEN, 7 final routes absent",flush=True)
if __name__=="__main__":check()
