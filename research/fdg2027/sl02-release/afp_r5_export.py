"""Read verified R4.1 encrypted evidence; independently reproduce squad scores.
No raw statistics or individual minutes in public output."""
import collections as C,hashlib,json,math,os,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/"afp-r4-final"))
import export as prior
from afp_r4_public import r4_payload
from afp_r5_public import project,encode,FILE
sys.path.insert(0,str(HERE.parent/"afp-r4"))
import universal as u
def derive(w):
    raw=r4_payload();d=json.loads(raw);private=json.loads((w/"private.json").read_text())["rows"]
    ordered=sorted(private,key=lambda r:(r["name"].casefold(),r["id"]))
    pub=d["seasons"]["2026"]["rows"]
    assert len(ordered)==len(pub)==740
    for i,(r,p) in enumerate(zip(ordered,pub),1):
        assert p["key"]=="p"+str(i) and p["name"]==r["name"] and p["rating"]==r["performance"] and set(p["clubs"])=={s["club"] for s in r["stints"]}
    refs=u.references(private);groups=C.defaultdict(list)
    for r in private:
        for st in r["stints"]:
            # Recompute stint-specific technical rating, not the career aggregate.
            u.rate(st,refs);groups[st["club"]].append(st)
    rows=[]
    for club,ss in sorted(groups.items()):
        known=[s for s in ss if type(s["minutes"]) in (int,float) and s["minutes"]>0]
        rated=[s for s in known if s["performance"] is not None]
        den=sum(s["minutes"] for s in rated);total=sum(s["minutes"] for s in known)
        assert den>0 and total>=den
        rows.append({"club":club,"rating":round(sum(s["performance"]*s["minutes"] for s in rated)/den,5),"participants":len(ss),"rated":len(rated),"known_minutes_coverage":round(100*den/total,4),"unknown_minutes_stints":len(ss)-len(known)})
    result={"schema":1,"source_sha256":hashlib.sha256(raw).hexdigest(),"source_run":46185362992,"as_of":d["as_of"],"rows":rows}
    project(raw,result);return encode(result)
if __name__=="__main__":
    os.umask(0o077);w=Path(sys.argv[2]).resolve()
    if sys.argv[1]=="download":prior.download(w)
    elif sys.argv[1]=="export":
        blob=derive(w);FILE.write_bytes(blob);print("AFP-R5 verified squad snapshot:",blob.decode())
    elif sys.argv[1]=="verify":
        assert derive(w)==FILE.read_bytes();print("AFP-R5 independent encrypted source reproduction PASS")
