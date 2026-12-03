#!/usr/bin/env python3
"""One-time seed for content/doc_added.json: the date each document first appeared on the site,
taken from git history (data/<slug>.json files, plus the inline default person in index.html).
After seeding, build.py records new documents itself with the build date. Safe to re-run: it only fills gaps."""
import json, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "content" / "doc_added.json"

def git(*a):
    return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True, check=True).stdout

def show(rev, path):
    r = subprocess.run(["git", "show", f"{rev}:{path}"], cwd=ROOT, capture_output=True)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else None

def people_from_index(txt):
    m = re.search(r'<script id="data" type="application/json">(.*?)</script>', txt, re.S)
    if not m: return []
    try: return json.loads(m.group(1).replace("<\\/", "</")).get("people", [])
    except Exception: return []

seen = json.loads(OUT.read_text()) if OUT.exists() else {}
revs = [l.split("\t") for l in git("log", "--reverse", "--format=%H\t%cs", "--", "data", "index.html").splitlines()]
print(len(revs), "commits touching data/ or index.html", file=sys.stderr)
for i, (h, day) in enumerate(revs):
    names = git("diff-tree", "--no-commit-id", "--name-only", "-r", h, "--", "data", "index.html").split()
    ppl = []
    for n in names:
        t = show(h, n)
        if not t: continue
        if n == "index.html": ppl += people_from_index(t)
        elif n.startswith("data/") and n.endswith(".json"):
            try: ppl.append(json.loads(t))
            except Exception: pass
    for p in ppl:
        slug = p.get("slug")
        for d in p.get("docs", []) or []:
            if slug and d.get("id"):
                seen.setdefault(slug, {}).setdefault(d["id"], day)
OUT.parent.mkdir(exist_ok=True)
OUT.write_text(json.dumps(seen, indent=0, sort_keys=True) + "\n")
print(sum(len(v) for v in seen.values()), "documents seeded for", len(seen), "speakers", file=sys.stderr)
