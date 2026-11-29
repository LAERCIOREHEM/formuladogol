"""Stage visually reviewed source images; never auto-approve uncertain provenance."""
import hashlib, json, io, sys
from pathlib import Path
from PIL import Image
import cairosvg
src=Path(sys.argv[1])
report=json.loads((src/"report.json").read_text())
catalog_path=Path("dados-br/emissoras.json")
catalog=json.loads(catalog_path.read_text())
root=Path("img/broadcasters");root.mkdir(parents=True,exist_ok=True)
# The contact sheet of run 46270162308 was inspected. Reject all unselected candidates.
# status distinguishes issuer/distributor assets from copies with origin still to corroborate.
picks={
"globo":("globo-01.png","10ed98227b78e5744d9fbfd774dd78e2d561156f8114f45d89f05eb28fead52d",.82,.92,False),
"sportv":("sportv-01.svg","3fcbbf468f986a3aa2e9c309b8c45e639ba5799fbc390b48dbcabc669d28f99a",1,.9,True),
"premiere":("premiere-01.png","823d4d663861616d1409d604fe5d006b63c40101ffe439ffc7e3c7595b86d03d",1,.92,False),
"ge-tv":("ge-tv-02.png","fcbac475962ae5e9dfa0faf81df2085d69288f60eb6011b9a323d64923cb9cb6",.88,.95,False),
"cazetv":("cazetv-03.png","086a2b49039aa7a3f98f819586ca0fdfc051f5f7f6a7007da3171b23227005de",.88,.9,False),
"prime-video":("prime-video-04.png","957b6969bbff380a3041a9109057369d94dd0d7dd6991e0b0cdfacbe6769d1af",1,.96,True),
"record":("record-03.webp","f771f944691079acf5a740d904b26deb73ed23d753a02828e490779d2d2496fc",.86,.95,False),
"sbt":("sbt-01.webp","0fec0724e997b10b2823439f492f81ac27cd82c737b0ed8711ef40414ccb327a",.83,.91,True),
"disney-plus":("disney-plus-01.png","f81d59e448f836f19c1b5261a113a7aa93c6eb9aced12a041988dd26bea166ce",1,.94,True),
"paramount-plus":("paramount-plus-01.svg","24ae7a6fbe078c737a94ab6fa84cb6b49509d975078bccc81e318e465e1ee93c",1,.96,True)}
for name,c in catalog["channels"].items():
    key=c["id"]
    if key not in picks:continue
    f,digest,w,h,verified=picks[key]
    raw=(src/f).read_bytes()
    assert hashlib.sha256(raw).hexdigest()==digest,(key,"source integrity")
    evidence=next(x for x in report[key] if x.get("file")==f and x.get("sha256")==digest)
    if f.endswith(".svg"):
        # Rasterize selected immutable SVGs; output contains no script or external refs.
        im=Image.open(io.BytesIO(cairosvg.svg2png(bytestring=raw,output_width=256))).convert("RGBA")
    else:im=Image.open(io.BytesIO(raw)).convert("RGBA")
    bbox=im.getchannel("A").getbbox()
    assert bbox
    im=im.crop(bbox)
    im.thumbnail((224,112),Image.Resampling.LANCZOS)
    output=root/(key+".png")
    im.save(output,optimize=True)
    variant={"path":output.as_posix(),"sha256":hashlib.sha256(output.read_bytes()).hexdigest(),"source_url":evidence["url"],"source_sha256":digest,"source_artifact_run":46270162308}
    c.update(status="verified" if verified else "pending_origin_corroboration",source_page=evidence["page"],optical={"width":w,"height":h},variants={"dark":variant,"light":variant},plate="dark" if key=="paramount-plus" else "light",asset_visual_review="contact sheet inspected, card-level visual homologation pending")
    print(name,c["status"],output,im.size,variant["sha256"])
catalog_path.write_text(json.dumps(catalog,indent=2,ensure_ascii=False)+"\n")
