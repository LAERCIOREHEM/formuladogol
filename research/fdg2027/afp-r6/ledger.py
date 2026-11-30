"""Durable fail-closed reservation ledger. Public branch stores counts/time only.
CAS via GitHub contents SHA; reservations are charged before calling provider.
Rolling 24h prevents reset-time ambiguity; no refund after crash.
"""
import base64,datetime as dt,json,os,subprocess,time,uuid
BRANCH="fdg-ops/afp-r6-budget"
PATH="ops/afp-r6-budget.json"
LIMIT=80
WINDOW=86400
SHARED_RESERVE=150
def check(d,now):
    if d.get("schema")!=1 or not isinstance(d.get("reservations"),list):raise ValueError("ledger schema")
    rows=d["reservations"]
    if any(type(x.get("at")) is not int or x["at"]>now+60 or type(x.get("id")) is not str for x in rows):raise ValueError("ledger corruption")
    if len({x["id"] for x in rows})!=len(rows):raise ValueError("ledger duplicate")
    return [x for x in rows if x["at"]>now-WINDOW]
def transition(d,now,token):
    rows=check(d,now)
    if len(rows)>=LIMIT:raise RuntimeError("R6 80-call rolling budget exhausted")
    if sum(x["at"]>now-60 for x in rows)>=5:raise RuntimeError("R6 minute budget exhausted")
    if token in {x["id"] for x in rows}:raise RuntimeError("duplicate reservation")
    return {**d,"reservations":rows+[{"at":now,"id":token}]}
def gh(args,body=None):
    p=subprocess.run(["gh","api",*args],input=None if body is None else json.dumps(body),capture_output=True,text=True,timeout=30)
    if p.returncode:raise RuntimeError("durable GitHub ledger operation failed")
    return json.loads(p.stdout)
class Ledger:
    def __init__(self):
        repo=os.environ.get("GITHUB_REPOSITORY")
        if repo!="LAERCIOREHEM/formuladogol" or not os.environ.get("GH_TOKEN"):raise RuntimeError("ledger context")
        self.endpoint=f"repos/{repo}/contents/{PATH}"
    def read(self):
        r=gh([self.endpoint+"?ref="+BRANCH]);d=json.loads(base64.b64decode(r["content"]));check(d,int(time.time()));return d,r["sha"]
    def write(self,d,sha,message):
        gh(["--method","PUT",self.endpoint,"--input","-"],{"branch":BRANCH,"sha":sha,"message":message,"content":base64.b64encode((json.dumps(d,separators=(",",":"))+"\n").encode()).decode()})
    def reserve(self):
        d,sha=self.read();n=transition(d,int(time.time()),uuid.uuid4().hex)
        self.write(n,sha,"ops(afp): reserve one provider call before request")
    def available(self):
        d,_=self.read();return LIMIT-len(check(d,int(time.time())))
    def progress(self):
        d,_=self.read();return d.get("progress")
    def set_progress(self,pointer):
        d,sha=self.read();d["progress"]=pointer;self.write(d,sha,"ops(afp): register encrypted resumable collection")
    def checkpoint(self):
        d,_=self.read();return d.get("checkpoint")
    def set_checkpoint(self,pointer):
        d,sha=self.read();d["checkpoint"]=pointer;self.write(d,sha,"ops(afp): register encrypted checkpoint")
def test():
    d={"schema":1,"reservations":[],"checkpoint":None}
    for i in range(80):d=transition(d,100000+i*13,str(i))
    try:transition(d,101100,"extra")
    except RuntimeError:pass
    else:raise AssertionError("budget exceeded")
    assert len(check(d,200000))==0
    print("AFP-R6 durable ledger transition PASS")
if __name__=="__main__":test()
