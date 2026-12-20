"""Site-only deploys: reuse the data from the last deploy instead of re-running the pipeline.

  reuse  PREV_SITE  -> check PREV_SITE/data/meta.json is the data that is live now, then copy PREV_SITE/data to site/data
  verify PREV_SITE  -> after build_site.py, check site/data is byte-for-byte identical to PREV_SITE/data

The live check stops a stale or wrong artifact from silently rolling the data back or forward.
"""
import argparse
import hashlib
import json
import shutil
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LIVE_URL = "https://apghd.github.io/Charitycrisis/data/meta.json"
IDENTITY = ("generated_utc", "extract_date", "config_version")   # fields that say which data build this is


def fetch_live(url=LIVE_URL):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "charity-risk-deploy"}), timeout=30) as r:
        return json.load(r)


def check_matches_live(prev_meta, live_meta):
    """Return a list of differences (empty when the artifact holds the data that is live)."""
    return [f"{k}: artifact {prev_meta.get(k)!r} vs live {live_meta.get(k)!r}" for k in IDENTITY if prev_meta.get(k) != live_meta.get(k)]


def tree_digest(root):
    root = Path(root)
    h = hashlib.sha256()
    for p in sorted(x for x in root.rglob("*") if x.is_file()):
        h.update(str(p.relative_to(root)).encode()); h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def reuse(prev_site, out_data, live_meta=None):
    prev_data = Path(prev_site) / "data"
    if not (prev_data / "meta.json").exists():
        raise SystemExit(f"No data in the previous deploy at {prev_data}")
    diffs = check_matches_live(json.loads((prev_data / "meta.json").read_text()), live_meta if live_meta is not None else fetch_live())
    if diffs:
        raise SystemExit("Refusing site-only deploy: the artifact is not the data that is live now:\n  " + "\n  ".join(diffs))
    out_data = Path(out_data)
    if out_data.exists():
        shutil.rmtree(out_data)
    shutil.copytree(prev_data, out_data)
    return out_data


def verify(prev_site, out_data):
    a, b = tree_digest(Path(prev_site) / "data"), tree_digest(out_data)
    if a != b:
        raise SystemExit("Site data differs from the previous deploy; a site-only deploy must not change data")
    return a


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["reuse", "verify"])
    ap.add_argument("prev_site", type=Path)
    ap.add_argument("--site-data", type=Path, default=ROOT / "site" / "data")
    a = ap.parse_args()
    if a.cmd == "reuse":
        print(f"Reusing previous data -> {reuse(a.prev_site, a.site_data)}")
    else:
        print(f"Data unchanged (sha256 {verify(a.prev_site, a.site_data)[:12]})")
