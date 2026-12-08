"""Certify the exact published awards edition and its discovery routes; read-only."""
import argparse
import hashlib
import json
import time
import urllib.request
from pathlib import Path

HOST = "https://formuladogol.com.br/"
FILES = ("analises/fdg-best-xi-2026.html", "analises/fdg-best-xi-2026.json",
         "dados-br/analises.json", "analises/index.html",
         "acervo/2026/serie-a/index.html", "sitemap.xml")
URL = "/analises/fdg-best-xi-2026.html"

def verify(site):
    page = site / FILES[0]
    if not page.is_file() and not (site / FILES[1]).is_file():
        print("FDG Awards not present in this edition")
        return
    data = json.loads((site / FILES[1]).read_bytes())
    index = json.loads((site / FILES[2]).read_bytes())
    records = [a for a in index["artigos"] if a.get("slug") == page.name]
    assert len(data["best"]) == len({a["key"] for a in data["best"]}) == 11
    assert len(data["roles"]) == 10 and all(len(x["top"]) == 3 for x in data["roles"].values())
    assert len(data["squad"]) == 20
    assert len(records) == 1 and records[0]["sha256"] == hashlib.sha256(page.read_bytes()).hexdigest()
    for rel in FILES[3:]:
        assert URL in (site / rel).read_text(encoding="utf-8"), rel
    for rel in FILES:
        expected = hashlib.sha256((site / rel).read_bytes()).hexdigest()
        public_rel = rel.removesuffix("index.html") if rel.endswith("/index.html") else rel
        for attempt in range(6):
            try:
                req = urllib.request.Request(HOST + public_rel + "?fdg_awards=" + expected[:16],
                    headers={"User-Agent": "FDG-Pages-Certification/1.0", "Cache-Control": "no-cache"})
                with urllib.request.urlopen(req, timeout=25) as response:
                    assert response.status == 200
                    assert hashlib.sha256(response.read()).hexdigest() == expected, rel
                break
            except (OSError, AssertionError):
                if attempt == 5:
                    raise
                time.sleep(5)
        print("FDG AWARDS PUBLIC SHA256 PASS", rel, expected)
    print("FDG AWARDS PUBLIC PASS: 11 winners, 30 role entries, 20 squads, six exact deployed files")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--site-root", required=True, type=Path)
    verify(p.parse_args().site_root)
