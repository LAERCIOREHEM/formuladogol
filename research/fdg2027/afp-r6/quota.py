"""R6 bounded provider access. Never log credentials, account or raw sports data."""
import os,json,time,urllib.request,urllib.parse,urllib.error,datetime as dt
from ledger import Ledger,SHARED_RESERVE
from pathlib import Path
ROOT="https://v3.football.api-sports.io"
class Deferred(RuntimeError):pass
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError("redirect forbidden")
class Budget:
    def __init__(self,key,limit=80):
        if not key or not 0<=limit<=80:raise ValueError("credential or budget")
        self.key=key;self.limit=limit;self.used=0;self.last=0;self.halted=False
        self.opener=urllib.request.build_opener(NoRedirect())
        self.ledger=Ledger() if limit else None
    def _get(self,path,params):
        if path not in ("status","fixtures","fixtures/players","players"):raise ValueError("endpoint")
        req=urllib.request.Request(ROOT+"/"+path+"?"+urllib.parse.urlencode(params),headers={"x-apisports-key":self.key})
        try:
            with self.opener.open(req,timeout=25) as res:
                data=res.read(30_000_001)
                if len(data)>30_000_000:raise ValueError("response too large")
                doc=json.loads(data)
                if doc.get("errors"):raise ValueError("provider error")
                return doc,res.headers
        except (OSError,ValueError,urllib.error.URLError):
            self.halted=True
            raise RuntimeError("provider request failed; no automatic retries") from None
    def status(self):
        doc,h=self._get("status",{})
        q=doc["response"];s=q["subscription"];r=q["requests"]
        current=r["current"];limit=r["limit_day"]
        if type(current) is not int or type(limit) is not int or not 0<=current<=limit:raise ValueError("quota invalid")
        end=dt.datetime.fromisoformat(s["end"].replace("Z","+00:00"))
        return {"plan":str(s["plan"]),"active":s["active"] is True,"end":end.isoformat(),"current":current,"limit_day":limit,"remaining":limit-current,"minute_limit":int(h.get("x-ratelimit-limit","0")),"minute_remaining":int(h.get("x-ratelimit-remaining","0")),"observed_at":dt.datetime.now(dt.timezone.utc).isoformat()}
    def call(self,path,params):
        if self.halted or self.used>=self.limit or self.ledger.available()==0:raise Deferred("module quota exhausted")
        # Module ledger is independent of unrelated account usage. Provider headroom
        # reserves 150 calls for other services. Independent external clients cannot
        # be transactionally controlled by this repository; provider status is rechecked.
        wait=12-(time.monotonic()-self.last)
        if wait>0:time.sleep(wait)
        q=self.status()
        if not eligible(q):raise Deferred("shared quota, expiry or minute guard")
        self.ledger.reserve() # CAS before paid call; errors never refund a reservation
        self.used+=1;self.last=time.monotonic()
        doc,h=self._get(path,params)
        try:
            left=int(h["x-ratelimit-requests-remaining"]);minute=int(h["x-ratelimit-remaining"])
        except (KeyError,TypeError,ValueError):self.halted=True;raise RuntimeError("quota headers unavailable") from None
        if left<SHARED_RESERVE or minute<1:self.halted=True
        return doc
def eligible(q):
    return q["active"] and q["plan"].lower()=="pro" and dt.datetime.fromisoformat(q["end"])>dt.datetime.now(dt.timezone.utc) and q["limit_day"]>=7500 and q["remaining"]>SHARED_RESERVE and q["minute_remaining"]>=2
def main():
    q=Budget(os.environ.get("API_FOOTBALL_KEY",""),0).status()
    q["collection_allowed"]=eligible(q);q["paid_calls"]=0
    q["module_remaining"]=Ledger().available() if os.environ.get("GH_TOKEN") else None
    q["shared_provider_reserve"]=SHARED_RESERVE
    if q["module_remaining"] is not None:q["collection_allowed"]=q["collection_allowed"] and q["module_remaining"]>0
    Path(os.environ["AFP_QUOTA_REPORT"]).write_text(json.dumps(q,indent=2)+"\n")
    print("AFP-R6 QUOTA "+json.dumps(q,sort_keys=True))
if __name__=="__main__":main()
