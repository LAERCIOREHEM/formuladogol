#!/usr/bin/env python3
"""Offline PMDG gate: structure, local links, handoff markers; no network."""
from pathlib import Path
import argparse, re, subprocess, sys
ROOT=Path(__file__).resolve().parents[2]
NAMES="README PROJECT_CONTEXT CURRENT_STATE ARCHITECTURE BUSINESS_RULES DECISIONS CHANGELOG ROADMAP OPERATIONAL_RULES API_INTEGRATIONS KNOWN_ISSUES TESTING SECURITY RUNBOOK SESSION_HANDOFF".split()
REQUIRED=[ROOT/"docs"/(n+".md") for n in NAMES]+[ROOT/"README.md",ROOT/"AGENTS.md",ROOT/"CLAUDE.md",ROOT/".github/pull_request_template.md"]
LINK=re.compile(r"(?<!!)\[[^\]\n]+\]\(([^)\s]+)\)")
def local_target(file, url):
    if re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:",url) or url.startswith(("#","//")):
        return None
    return (file.parent/url.split("#",1)[0]).resolve()
def validate():
    errors=[]
    for f in REQUIRED:
        if not f.is_file() or not f.read_text(encoding="utf-8").strip():
            errors.append("missing/empty: "+str(f.relative_to(ROOT))); continue
        for u in LINK.findall(f.read_text(encoding="utf-8")):
            t=local_target(f,u)
            if t is not None and (not t.is_relative_to(ROOT) or not t.exists()):
                errors.append(f"{f.relative_to(ROOT)}: invalid local target {u}")
    hand=ROOT/"docs/SESSION_HANDOFF.md"
    if hand.exists():
        txt=hand.read_text(encoding="utf-8")
        for marker in ("Base verificada","Branches e PRs","Próxima ação","Restrições e autorizações","Testes e referências"):
            if marker not in txt: errors.append("handoff missing: "+marker)
    return errors
def check_diff(base):
    changed=set(subprocess.check_output(["git","diff","--name-only",base+"...HEAD"],cwd=ROOT,text=True).splitlines())
    # Scope executable paths; generated JSON/assets and docs-only work exempt.
    code=[p for p in changed if not p.startswith("docs/") and (p.startswith(("cloudflare/","scripts/","js/","css/","research/","supabase/")) or p.endswith((".py",".html",".js",".css",".sql",".yml",".yaml"))) and p.endswith((".py",".js",".mjs",".ts",".html",".css",".sql",".yml",".yaml")) and not p.startswith("tests/") and p!=".github/workflows/pmdg-docs.yml"]
    if code:
        return ["behavior change needs docs update: "+p for p in ("docs/CURRENT_STATE.md","docs/SESSION_HANDOFF.md") if p not in changed]
    return []
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--base");args=parser.parse_args()
    assert local_target(ROOT/"README.md","https://example.org") is None
    assert local_target(ROOT/"README.md","#section") is None
    assert local_target(ROOT/"README.md","docs/README.md")==ROOT/"docs/README.md"
    errors=validate()
    if args.base: errors+=check_diff(args.base)
    if errors: print("\n".join(errors),file=sys.stderr);return 1
    print(f"PMDG PASS: {len(REQUIRED)} required documents, local links and handoff markers; no external requests.")
    return 0
if __name__=="__main__": raise SystemExit(main())
