"""Fail-closed broadcaster asset gate. No network, no unverified logo substitution."""
import hashlib,json,re,sys
from pathlib import Path
root=Path(__file__).resolve().parents[3]
contract=json.loads((root/"docs/implementation-contracts/FDG-UX-R7-R1.json").read_text())
catalog=json.loads((root/"dados-br/emissoras.json").read_text())
errors=[]
def require(condition,message):
    if not condition:errors.append(message)
require(len(contract["requirements"])==16 and all(x["mandatory"] for x in contract["requirements"]),"16 mandatory requirements")
require(set(catalog["channels"])==set(contract["channels"]),"canonical channel coverage")
for name,c in catalog["channels"].items():
    require(c.get("status")=="verified",name+": provenance not verified")
    optical=c.get("optical") or {}
    require(all(isinstance(optical.get(k),(int,float)) and .5<=optical[k]<=1 for k in ("width","height")),name+": optical calibration absent")
    require(bool(c.get("source_page","").startswith("https://")),name+": missing source page")
    for theme in ("dark","light"):
        a=c.get("variants",{}).get(theme,{})
        path=a.get("path","")
        if not re.fullmatch(r"img/broadcasters/[a-z0-9-]+\.(svg|png|webp)",path):
            errors.append(name+"/"+theme+": local logo missing");continue
        file=root/path
        require(bool(a.get("source_url","").startswith("https://")),name+"/"+theme+": source asset URL missing")
        if not file.is_file():errors.append(name+"/"+theme+": file missing");continue
        require(hashlib.sha256(file.read_bytes()).hexdigest()==a.get("sha256"),name+"/"+theme+": digest mismatch")
        require(0<file.stat().st_size<=150000,name+"/"+theme+": asset size")
if errors:
    print("\n".join(errors),file=sys.stderr);sys.exit(1)
print("R7-R1 asset gate PASS (not visual certification)")
