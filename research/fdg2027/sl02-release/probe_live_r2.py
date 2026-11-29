"""Read-only operational endpoint smoke. One shared-cache state and one summary request."""
import json,urllib.parse,urllib.request
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
host="https://push.formuladogol.com.br"
def get(path,params):
    req=urllib.request.Request(host+path+"?"+urllib.parse.urlencode(params),headers={"Accept":"application/json","Origin":"https://formuladogol.com.br","User-Agent":"FDG-LIVE-R2-Certification/1.0"})
    with urllib.request.urlopen(req,timeout=20) as r:
        assert r.status==200
        return json.load(r)
now=datetime.now(ZoneInfo("America/Sao_Paulo"));dates=(now-timedelta(days=1)).strftime("%Y%m%d")+"-"+(now+timedelta(days=1)).strftime("%Y%m%d")
state=get("/v1/live/state",{"league":"bra.1","dates":dates})
events=state.get("data",state).get("events",[]);assert isinstance(events,list) and events,"No state evidence"
chosen=None
for event in events:
    for c in event.get("competitions",[]):
        status=c.get("status",{}).get("type",{})
        if status.get("state") not in ("in","post"):continue
        scores={x.get("homeAway"):x.get("score") for x in c.get("competitors",[])}
        try:h,a=[int(scores[x].get("value") if isinstance(scores[x],dict) else scores[x]) for x in ("home","away")]
        except (TypeError,ValueError,KeyError):continue
        item=(str(event["id"]),status["state"],h,a)
        if chosen is None or item[1]=="in":chosen=item
        if item[1]=="in":break
    if chosen and chosen[1]=="in":break
assert chosen,"No eligible live or final fixture in scoreboard"
eid,status,h,a=chosen
summary=get("/v1/live/summary",{"league":"bra.1","event":eid,"state":status,"expectedHome":h,"expectedAway":a,"expectedGoals":h+a})
facts=summary.get("facts",{});integ=facts.get("integrity",{})
assert int(summary.get("factsContractVersion",facts.get("contractVersion",0)))==3
assert int(integ.get("expectedHome",-1))==h and int(integ.get("expectedAway",-1))==a
assert integ.get("mathematicallyValid") is True
print(json.dumps({"state_events":len(events),"state_stale":state.get("stale"),"event":eid,"state":status,"score":[h,a],"facts_complete":integ.get("complete"),"source":state.get("source")},ensure_ascii=False))
assert state.get("stale") is not True,"Operational state is stale"
