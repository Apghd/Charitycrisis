"""Assemble site/: copy web/ (pages) next to site/data/ (written by the pipeline), add robots.txt,
and refuse to build if any HTML page lacks a noindex robots meta tag."""
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
src, out = ROOT / "web", ROOT / "site"
for p in src.rglob("*"):
    if p.is_file():
        (out / p.relative_to(src)).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(p, out / p.relative_to(src))
(out / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
(out / ".nojekyll").write_text("")
missing = [str(p.relative_to(out)) for p in out.rglob("*.html")
           if not re.search(r'<meta\s+name="robots"\s+content="[^"]*noindex', p.read_text(encoding="utf-8"), re.I)]
if missing:
    sys.exit(f"Refusing to build: pages without noindex: {missing}")
if not (out / "data" / "meta.json").exists():
    sys.exit("site/data/meta.json missing: run scripts/pipeline.py first")
print(f"Site assembled in {out}")
