"""Production boundary: checkpoint recovery, safe public candidate, no raw publication."""
import hashlib,json,os,subprocess,sys,zipfile,io,datetime as dt
from pathlib import Path
from ledger import Ledger,gh
from pipeline import setup,collect_candidate,save,a,ROOT,encode
sys.path.insert(0,str(Path(__file__).resolve().parent.parent/"sl02-release"))
from afp_r6_public import validate,FILE
def official():
    return {str(g["event_id"]):[g["placar_mandante"],g["placar_visitante"]] for g in a.load(ROOT/"resultados.json")["resultados"]}
def recover(w,partial=False):
    pointer=Ledger().progress() if partial else Ledger().checkpoint()
    if partial and not pointer:return False
    if not pointer:
        # First controlled recovery run, pinned to the reviewed branch head.
        run=46321546446
        meta=gh([f'repos/{os.environ["GITHUB_REPOSITORY"]}/actions/runs/{run}'])
        if meta["conclusion"]!="success" or meta["head_sha"]!="e50af4a1a41a87c337e854b08d504e37e93f9687":return False
        arts=gh([f'repos/{os.environ["GITHUB_REPOSITORY"]}/actions/runs/{run}/artifacts'])["artifacts"]
        ar=[x for x in arts if x["name"]=="afp-r6-private-checkpoint" and not x["expired"]]
        if len(ar)!=1:return False
        pointer={"artifact_id":ar[0]["id"],"digest":ar[0]["digest"],"run_id":run}
    repo=os.environ["GITHUB_REPOSITORY"];aid=int(pointer["artifact_id"])
    m=gh([f"repos/{repo}/actions/artifacts/{aid}"])
    assert not m["expired"] and m["name"]==("afp-r6-private-progress" if partial else "afp-r6-private-checkpoint") and m["digest"]==pointer["digest"] and m["workflow_run"]["id"]==pointer["run_id"]
    raw=subprocess.check_output(["gh","api",f"repos/{repo}/actions/artifacts/{aid}/zip"],timeout=180)
    assert hashlib.sha256(raw).hexdigest()==m["digest"].removeprefix("sha256:")
    name="progress.json" if partial else "checkpoint.json"
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        assert z.namelist()==[name+".gpg"]
        (w/(name+".gpg")).write_bytes(z.read(name+".gpg"))
    subprocess.run(["gpg","--batch","--yes","--pinentry-mode","loopback","--passphrase-fd","0","--output",str(w/name),"--decrypt",str(w/(name+".gpg"))],input=os.environ["ARCHIVE_KEY"].encode()+b"\n",check=True,capture_output=True)
    return True
def normalize_snapshot(c):
    d=c["snapshot"]
    if "official_finals" not in d:
        # Initial private run predates the public contract. Recover public IDs
        # solely from the catalog + current official score, not from private IDs.
        bypair={a.key_public(g):g for g in a.load(ROOT/"resultados.json")["resultados"]}
        mapped={}
        for f in c["state"]["catalog"]["2026"].values():
            g=bypair[a.key_provider(f)]
            assert (a.b.get(f,"goals","home"),a.b.get(f,"goals","away"))==(g["placar_mandante"],g["placar_visitante"])
            mapped[str(g["event_id"])]=[g["placar_mandante"],g["placar_visitante"]]
        d["official_finals"]=mapped;d["identity_unresolved"]=len(c["identity"]["crosswalk_unresolved"]);d["changes"]=c["changes"]
    validate(d)
    return d
def certify(w):
    p=w/"candidate-private.json"
    if not p.exists():return False
    c=a.load(p);d=normalize_snapshot(c)
    # Prevent publishing older/mismatched scores as the latest revision.
    assert d["official_finals"]==official(),"candidate awaits newer FINAL"
    if FILE.exists():
        old=validate(a.load(FILE))
        assert set(old["official_finals"])<=set(d["official_finals"])
        assert {x["key"] for x in old["seasons"]["2026"]["rows"]}<={x["key"] for x in d["seasons"]["2026"]["rows"]}
        assert d["seasons"]["2026"]["coverage"]["detailed"]>=old["seasons"]["2026"]["coverage"]["detailed"]
    save(p,c)
    (w/"approved-snapshot.json").write_bytes(encode(d))
    save(w/"candidate-report.json",{"status":"CERTIFIED_DERIVED_CANDIDATE","finals":len(d["official_finals"]),"players":len(d["seasons"]["2026"]["rows"]),"detailed":d["seasons"]["2026"]["coverage"]["detailed"],"sha256":hashlib.sha256(encode(d)).hexdigest()})
    return True
def main(w,mode):
    state,season,private,keys=setup(w)
    prior=a.load(w/"checkpoint.json") if recover(w) else None
    if prior:
        state,keys=prior["state"],prior["keys"]
        old=normalize_snapshot(prior)
        # A certified revision can be reused without spending quota. Once a day
        # retry old detail gaps even if the official FINAL set did not change.
        if old.get("official_finals")==official() and (old["seasons"]["2026"]["coverage"]["detailed"]==len(official()) or dt.datetime.now(dt.timezone.utc)-dt.datetime.fromisoformat(old["as_of"])<dt.timedelta(hours=24)):
            save(w/"candidate-private.json",prior);certify(w);return
    # Same authorized collector in the isolated PR; no write to main.
    if mode=="pr":
        pr=gh([f'repos/{os.environ["GITHUB_REPOSITORY"]}/pulls/95'])
        # A superseded queued CI may not consume the shared quota.
        head=subprocess.check_output(["git","rev-parse","HEAD^2"],text=True).strip()
        assert pr["head"]["sha"]==head,"superseded PR; do not collect"
    recover(w,partial=True)
    report=collect_candidate(w,state,private,keys,prior,season)
    save(w/"candidate-report.json",report)
    if report["status"]=="CANDIDATE_PRIVATE":certify(w)
    elif report["status"]=="DEFERRED":
        print("AFP-R6 DEFERRED:",report.get("reason","quota or subscription guard"))
    elif mode=="pr":raise RuntimeError("R6 actual candidate not certified: "+str(report["status"]))
if __name__=="__main__":
    os.umask(0o077)
    main(Path(sys.argv[1]).resolve(),sys.argv[2])
