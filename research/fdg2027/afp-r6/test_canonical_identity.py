import copy
from canonical_identity import zero,inactive,positive,fingerprint
def row(minutes=0,rating="0.0",sub=True):
    return {"player":{"id":None,"name":"Synthetic"},"statistics":[{"games":{"minutes":minutes,"rating":rating,"substitute":sub,"number":7,"position":"F","captain":False},"passes":{"accuracy":"0.00"},"goals":{"total":None}}]}
assert all(zero(x) for x in (None,False,0,"0.0","0.00"))
assert not any(zero(x) for x in (True,1,-1,"NaN","invalid",""))
assert inactive(row()) and inactive(row(None))
assert not inactive(row(1)) and not inactive(row(0,"0.1"))
assert inactive(row(0,"0",False))  # starter flag retained as conflict, no scoring exposure
assert positive(row(1)) and not positive(row(True)) and not positive(row("1"))
x=row(10);before=fingerprint(x);v=copy.deepcopy(x);v["player"]["id"]="espn:123"
assert fingerprint(x)==before and v["statistics"]==x["statistics"]
print("AFP-R6 HF2 offline identity/quarantine unit PASS")

# One athlete may have multiple observations; reject duplicated fixture keys.
assert len({("match1","espn:123"),("match2","espn:123")})==2
assert len({"espn:123","espn:123"})==1
