#!/usr/bin/env python3
"""SC-R5: integrate real closure gates into one deterministic public contract.
No sports API, simulation, notification or provider writes. Recovery only diagnoses
the desired vs published revision; the existing main workflow owns dispatch.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import subprocess
import re
import os
import tempfile
from pathlib import Path
from urllib.error import HTTPError
from af_season_freeze import ROOT, OFFICIAL_PROOF, inspect, read, factual_revision
import sc_r2_publish as r2
import sc_r3_archive as r3
import sc_r4_preseason as r4
from sc_r2_dossier import SOURCES as DOSSIER_SOURCES
from sc_r2_analytics import E1, E3
from editorial_delivery import Remote, REQUIRED, find, check_article, deliver_group, smtp_connect

PATH = "dados-br/season-lifecycle.json"
ARCHIVE = r3.ROUTE + "/manifest.json"
PRESEASON = r4.ROUTE + "/manifest.json"
ANALYTICS = "analises/" + r2.MANIFEST

def require(ok, message):
    if not ok:
        raise ValueError("SC-R5: " + message)

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def encoded(doc):
    return (json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode()

def readiness(root):
    # Research evidence is not an authorization to activate any engine.
    refs = {
        "registry": "research/fdg2027/e01/season-registry.json",
        "protocol": "research/fdg2027/e08/protocol.json",
        "cost": "research/fdg2027/e11/policy.json",
        "candidate": "research/fdg2027/e12/release-candidate.json",
        "chain": "research/fdg2027/e12/source-lock.json",
    }
    registry, protocol, cost, candidate, chain = (read(root, refs[k]) for k in refs)
    expected = {"E01", "E02-R3", "E02-R4", *("E%02d" % n for n in range(3, 12))}
    require({x["stage"] for x in chain["runs"]} == expected and len(chain["runs"]) == 12,
            "incomplete research source lock")
    require(len(chain["artifacts"]) == 24 and len({x["id"] for x in chain["artifacts"]}) == 24
            and all(re.fullmatch(r"[0-9a-f]{64}", x["sha256"]) for x in chain["artifacts"]),
            "research artifact pin set invalid")
    require(all((root / x["path"]).is_file() for x in chain["runs"]), "research workflow missing")
    require(registry["production_write_enabled"] is False
            and registry["public_switch_enabled"] is False
            and registry["seasons"]["2027"]["status"] == "planned"
            and registry["seasons"]["2027"]["public_read"] is False,
            "research registry unexpectedly active")
    require(protocol["production_ready"] is False and protocol["lineup"]["operational"] is False
            and cost["production_ready"] is False and cost["striker"]["live_enabled"] is False,
            "research protocol or paid live adapter unexpectedly enabled")
    require(candidate["decision"] == "NO_GO"
            and candidate["active_model"] == "AF-Previsão 1.3"
            and candidate["candidate_mode"] == "shadow-only"
            and candidate["activation_authorized"] is False
            and candidate["promotion_authorized"] is False
            and candidate["prospective"]["cohort_started"] is False
            and all(candidate["flags"][key] is False for key in
                    ("public_switch", "production_write", "lineup_enabled", "live_adapter_enabled", "report_delivery_enabled")),
            "research candidate unexpectedly enabled")
    return {"decision": "NO_GO", "scope": "research evidence only",
            "prospective": "NOT_STARTED",
            "historical_chain": {"runs_pinned": 12, "artifacts_pinned": 24, "scope": "E12 recorded evidence; archive retention not rechecked"},
            "live_rights_quota_rollback": "NOT_CERTIFIED_BY_THIS_CHECK",
            "evidence_sha256": {rel: digest((root / rel).read_bytes()) for rel in refs.values()}}

def desired(root=ROOT):
    facts = inspect(root)
    preseason = r4.build(root)
    official = facts["official_closure_certified"]
    sporting = preseason.get("sporting_release",False)
    require(facts["concluded"] + facts["remaining"] == 380, "factual partition")
    require(preseason["closure_2026"] == facts["state"], "preseason factual gate")
    require(preseason["forecast_hashes"] == facts["sha256"], "preseason forecast pins")
    require(preseason["af2"] == "shadow" and preseason["af_lineup"] == "off"
            and preseason["sporting_activation"] is False
            and preseason["forecast_activation"] is False, "unauthorized model activation")
    if official:
        raw = (root / OFFICIAL_PROOF).read_bytes()
        require(raw == subprocess.check_output(["git", "show", "HEAD:" + OFFICIAL_PROOF], cwd=root),
                "uncommitted official proof")
        proof_hash = digest(raw)
    else:
        proof_hash = None
    counts = {k: v["confirmados_esportivamente"] for k, v in preseason["divisions"].items()}
    if preseason["display_default"] == 2027:
        ids = [c["id"] for v in preseason["divisions"].values() for c in v["clubes"]]
        require((official or sporting) and counts == {"A": 20, "B": 20}
                and len(ids) == len(set(ids)) == 40, "presentation without 40 distinct official sporting identities")
    else:
        require(preseason["display_default"] == 2026, "invalid display season")
    return {"schema": 1, "competition": "BRA-A", "factual_season": 2026,
            "factual_state": facts["state"], "finals": facts["concluded"],
            "remaining": facts["remaining"], "official_reconciled": official,"sporting_release": sporting,
            "factual_revision": factual_revision(read(root, "resultados.json"), read(root, "tabela.json")),
            "official_proof_sha256": proof_hash, "display_default": preseason["display_default"],
            "forecast": {"state": "FROZEN", "model": "AF-Previsão 1.3",
                         "concluded": 370, "remaining": 10, "simulations": 2000000,
                         "revision": facts["forecast_revision"], "sha256": facts["sha256"]},
            "preseason": {"state": preseason["state"], "confirmed": counts,
                          "administrative_state": preseason["administrative_state"],
                          "calendar_state": preseason["calendar_state"],
                          "manifest_sha256": digest(r4.output_files(preseason)[PRESEASON])},
            "activation": {"af2": "shadow", "af_lineup": "off", "sporting_2027": False,
                           "mathematics_2027": False},
            "readiness_2027": readiness(root),
            "documentary_inputs": {rel: digest((root / rel).read_bytes()) if (root / rel).is_file() else None
                                    for rel in sorted(set(DOSSIER_SOURCES) | {E1,E3})},
            "scope": "factual closure and presentation; no model activation"}

def build(site, root=ROOT):
    doc = desired(root)
    archive = read(site, ARCHIVE)
    preseason = read(site, PRESEASON)
    require(archive["state"] == doc["factual_state"] and archive["concluded"] == doc["finals"]
            and archive["remaining"] == doc["remaining"], "archive factual mismatch")
    require(archive["forecast"]["revision"] == doc["forecast"]["revision"] and
            {k:v["sha256"] for k,v in archive["forecast"]["files"].items()} == doc["forecast"]["sha256"],
            "archive forecast mismatch")
    require(bool(archive["current_revision"]) == doc["official_reconciled"], "archive official gate")
    require(digest((site / PRESEASON).read_bytes()) == doc["preseason"]["manifest_sha256"]
            and preseason["display_default"] == doc["display_default"], "stale preseason")
    analytics = r2.verify_local(site)
    require((analytics is not None) == (doc["official_reconciled"] or doc["sporting_release"]), "editorial release gate mismatch")
    refs = [ARCHIVE, PRESEASON]
    if analytics is not None:
        require(analytics["factual_revision"] == doc["factual_revision"]
                and analytics["forecast_revision"] == doc["forecast"]["revision"], "analytics revision mismatch")
        versions = [v for v in archive["versions"] if v["revision"] == archive["current_revision"]]
        require(doc["sporting_release"] or (len(versions) == 1 and versions[0]["factual_revision"] == doc["factual_revision"]),
                "current archive revision mismatch")
        refs.append(ANALYTICS)
    doc["archive"] = {"current_revision": archive["current_revision"],
                      "historical_revisions": [v["revision"] for v in archive["versions"]]}
    doc["analytics"] = {"state": analytics["state"] if analytics else "WAITING_FINAL",
                        "coverage_status": analytics["status"] if analytics else None,
                        "delivery_gate": "PUBLIC_CERTIFICATION_THEN_EXISTING_CAS_LEDGER" if analytics and doc["official_reconciled"] else "BLOCKED"}
    doc["components"] = {rel: digest((site / rel).read_bytes()) for rel in refs}
    doc["integrity"] = "COMPONENTS_STAGED_NOT_RUNTIME_CERTIFIED"
    return doc

def stage(site, root=ROOT):
    doc = build(site, root)
    path = site / PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(encoded(doc))
    print("SC-R5 STAGE", doc["factual_state"], "display", doc["display_default"], digest(encoded(doc)))
    return doc

def verify(site, root=ROOT):
    doc = build(site, root)
    require((site / PATH).read_bytes() == encoded(doc), "integrated manifest byte mismatch")
    return doc

def public(site, root=ROOT, fetch=r3.public_bytes):
    doc = verify(site, root)
    # SC-R2, SC-R3 and SC-R4 real public checks precede this step in Pages.
    # Repeat only the small central manifest and component manifests, not big forecasts.
    require(fetch(PATH) == encoded(doc), "public lifecycle mismatch")
    for rel, expected in doc["components"].items():
        loader = fetch if rel != PRESEASON or fetch is not r3.public_bytes else r4.remote
        require(digest(loader(rel)) == expected, "public component mismatch " + rel)
    print("SC-R5 LIVE PASS", doc["factual_state"], "display", doc["display_default"], digest(encoded(doc)))
    return doc

REVISION_KEYS = ("schema", "factual_state", "factual_revision", "official_proof_sha256", "sporting_release",
                 "display_default", "forecast", "preseason", "activation", "readiness_2027", "documentary_inputs")

def same_revision(current, expected):
    return isinstance(current, dict) and all(current.get(k)==expected[k] for k in REVISION_KEYS)

def public_components(doc, fetch):
    components=doc.get("components")
    require(isinstance(components,dict) and set(components)=={ARCHIVE,PRESEASON,ANALYTICS},
            "incomplete official public component set")
    for rel,expected in components.items():
        require(isinstance(expected,str) and re.fullmatch(r"[0-9a-f]{64}",expected),"invalid public component digest")
        require(digest(fetch(rel))==expected,"public component bytes mismatch "+rel)

def recovery_needed(root=ROOT, fetch=r3.public_bytes):
    if not inspect(root)["official_closure_certified"]:
        return False
    expected=desired(root)
    try:
        raw=fetch(PATH)
    except HTTPError as exc:
        if exc.code==404:return True
        raise
    try:
        current=json.loads(raw)
    except (ValueError,TypeError):
        return True
    if not same_revision(current,expected):return True
    # A transport or redirect failure is not evidence for a redeploy.
    components=current.get("components")
    if not isinstance(components,dict) or set(components)!={ARCHIVE,PRESEASON,ANALYTICS}:return True
    for rel,expected_hash in components.items():
        try:raw=fetch(rel)
        except HTTPError as exc:
            if exc.code==404:return True
            raise
        if digest(raw)!=expected_hash:return True
    return False

def notify_recovery(root=ROOT, fetch=r3.public_bytes, env=None, store=None, connect=smtp_connect):
    """Bounded backstop: recover only new SMTP items from real certified bytes.
    No Pages rebuild, paid sports calls, synthetic sends, or automatic replay
    of an ambiguous delivery. The production workflow owns credentials.
    """
    if not inspect(root)["official_closure_certified"]:return "waiting_final"
    env=dict(os.environ) if env is None else env
    if store is None and any(not env.get(k,"").strip() for k in REQUIRED):return "configuration_unavailable"
    expected=desired(root);current_raw=fetch(PATH);current=json.loads(current_raw)
    if not same_revision(current,expected):return "publication_pending"
    public_components(current,fetch)
    raw=fetch(ANALYTICS);manifest=json.loads(raw)
    require(digest(raw)==current["components"][ANALYTICS]
            and manifest.get("factual_revision")==expected["factual_revision"]
            and manifest.get("forecast_revision")==expected["forecast"]["revision"],
            "outbox public revision mismatch")
    articles=manifest.get("artigos",[])
    require(isinstance(articles,list) and 2<=len(articles)<=3
            and {a["slug"] for a in articles}<={r2.R38,r2.RETRO,r2.AUDIT},"invalid public outbox")
    for a in articles:check_article(a)
    store=Remote(env) if store is None else store
    ledger,_=store.read()
    if not any(find(ledger,check_article(a))[0]=="new" for a in articles):
        if any(find(ledger,check_article(a))[0]=="reserved" for a in articles):
            print("::warning::SC-R5 ambiguous outbox reservations retained; no replay")
        return "nothing_pending"
    files=manifest.get("files",{})
    require(isinstance(files,dict) and {r2.R38,r2.RETRO}<=set(files)<=r2.OWNED-{r2.MANIFEST},
            "invalid outbox file set")
    covers=manifest.get("covers",{})
    require(isinstance(covers,dict) and set(covers)<=set(r2.COVER_FILES),
            "invalid outbox cover set")
    with tempfile.TemporaryDirectory(prefix="sc-r5-outbox-") as tmp:
        site=Path(tmp);folder=site/"analises";folder.mkdir()
        (folder/r2.MANIFEST).write_bytes(raw)
        for name in (*files,*covers):
            (folder/name).write_bytes(fetch("analises/"+name))
        verified=r2.verify_local(site)
        require(verified==manifest and fetch(PATH)==current_raw,"outbox superseded")
        return deliver_group(articles,store,env,
            confirm=lambda a,run:digest(fetch("analises/"+a["slug"]))==a["sha256"],connect=connect)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("stage", "verify", "public", "recovery-needed", "notify-recovery"))
    parser.add_argument("--site-root", type=Path)
    args = parser.parse_args()
    if args.action == "recovery-needed":
        print("true" if recovery_needed() else "false")
    elif args.action == "notify-recovery":
        print("SC-R5 outbox recovery:",notify_recovery())
    else:
        if args.site_root is None:
            parser.error("--site-root is required")
        {"stage": stage, "verify": verify, "public": public}[args.action](args.site_root)

if __name__ == "__main__":
    main()
