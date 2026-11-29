"""Compare extract figures for a sample of charities with their public register pages.

Usage: python scripts/validation/sample_check.py <parquet_dir> <scores.parquet> <out_dir> [n=10] [seed=7]

Fetches 3 public pages per charity (overview, financial history, assets and
liabilities) with a pause between requests, parses the displayed tables, and
writes a comparison (Markdown + CSV). Pages show rounded figures (e.g. £3.02m),
so a match means "equal after rounding to the page's precision".
"""
from __future__ import annotations

import datetime as dt
import html
import re
import sys
import time
import urllib.request
from pathlib import Path

import duckdb
import pandas as pd

BASE = "https://register-of-charities.charitycommission.gov.uk/en/charity-search/-/charity-details/{org}/{page}"
UA = "charity-risk-dashboard validation script (low volume)"


def fetch_text(org: int, page: str) -> str:
    req = urllib.request.Request(BASE.format(org=org, page=page), headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read().decode("utf-8", "replace")
    raw = re.sub(r"<script.*?</script>|<style.*?</style>", " ", raw, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))


MONEY = r"(-?£-?[\d,.]+[km]?|N/A)"


def parse_money(tok: str) -> tuple[float | None, float]:
    """Return (value, rounding tolerance)."""
    if tok == "N/A":
        return None, 0
    neg = "-" in tok
    t = tok.replace("-", "").replace("£", "").replace(",", "")
    mult = 1e6 if t.endswith("m") else 1e3 if t.endswith("k") else 1
    num = t.rstrip("km")
    dec = len(num.split(".")[1]) if "." in num else 0
    v = float(num) * mult * (-1 if neg else 1)
    return v, 0.5 * mult / (10 ** dec) + 0.51


def parse_table(text: str, labels: list[str]) -> tuple[list[dt.date], dict[str, list]]:
    m = re.search(r"data table below\. (?:Financial period end date Income / Expenditure|Asset / Liability) ((?:\d\d/\d\d/\d{4} ?)+)", text)
    if not m:
        return [], {}
    dates = [dt.datetime.strptime(d, "%d/%m/%Y").date() for d in m.group(1).split()]
    out = {}
    for lab in labels:
        mm = re.search(re.escape(lab) + " " + " ".join([MONEY] * len(dates)), text[m.end():])
        if mm:
            out[lab] = [parse_money(g) for g in mm.groups()]
    return dates, out


def parse_overview(text: str) -> dict:
    d = {}
    for key, pat in [("employees", r"(\d[\d,]*) Employee"), ("trustees", r"(\d[\d,]*) Trustee\(s\)")]:
        m = re.search(pat, text)
        d[key] = int(m.group(1).replace(",", "")) if m else None
    m = re.search(r"Charity number: \d+ (Charity reporting is [^.]*?\)|[^.]{0,80}?(?:overdue|late|default)[^.]{0,40})", text, flags=re.I)
    d["reporting_text"] = m.group(1).strip() if m else None
    return d


FIN_MAP = {  # register label -> (source, column)
    "Total gross income": ("ar", "total_gross_income"),
    "Total expenditure": ("ar", "total_gross_expenditure"),
    "Income - Donations and legacies": ("pb", "income_donations_and_legacies"),
    "Income - Charitable activities": ("pb", "income_charitable_activities"),
    "Income - Investment": ("pb", "income_investments"),
    "Expenditure - Charitable activities": ("pb", "expenditure_charitable_expenditure"),
    "Income from government grants": ("pa", "income_from_government_grants"),
}
ASSET_MAP = {
    "Own use assets": "assets_own_use",
    "Long-term investments": "assets_long_term_investment",
    "Other assets": "assets_other_assets",
    "Defined benefit pension scheme asset or liability": "defined_benefit_pension_scheme",
    "Total liabilities": "assets_total_liabilities",
}
STATUS_WORDS = {"Submission Received": "on time", "Submission Received Late": "late",
                "Submission Overdue": "overdue", "Submission Double Default": "default"}


def pick_sample(scores: pd.DataFrame, n: int, seed: int) -> pd.DataFrame:
    per = {"Severe": 3, "High": 3, "Moderate": 2, "Low": 2}
    parts = [scores[scores.band == b].sample(min(k, (scores.band == b).sum()), random_state=seed) for b, k in per.items()]
    return pd.concat(parts).head(n)


def main():
    pq, scores_path, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    n = int(sys.argv[4]) if len(sys.argv) > 4 else 10
    seed = int(sys.argv[5]) if len(sys.argv) > 5 else 7
    out.mkdir(parents=True, exist_ok=True)
    scores = pd.read_parquet(scores_path)
    sample = pick_sample(scores, n, seed)
    con = duckdb.connect()
    rows, summary = [], []
    for _, s in sample.iterrows():
        org = int(s.organisation_number)
        ar = con.execute(f"select fin_period_end_date::DATE d, * from '{pq}/charity_annual_return_history.parquet' where organisation_number={org}").df()
        pb = con.execute(f"select fin_period_end_date::DATE d, * from '{pq}/charity_annual_return_partb.parquet' where organisation_number={org}").df()
        pa = con.execute(f"select fin_period_end_date::DATE d, * from '{pq}/charity_annual_return_parta.parquet' where organisation_number={org}").df()
        ch = con.execute(f"select charity_reporting_status from '{pq}/charity.parquet' where organisation_number={org}").fetchone()[0]
        ntr = con.execute(f"select count(*) from '{pq}/charity_trustee.parquet' where organisation_number={org} and linked_charity_number=0").fetchone()[0]
        for df_ in (ar, pb, pa):
            df_["d"] = pd.to_datetime(df_["d"]).dt.date
        src = {"ar": ar, "pb": pb, "pa": pa}
        try:
            fin_t = fetch_text(org, "financial-history"); time.sleep(3)
            ass_t = fetch_text(org, "assets-and-liabilities"); time.sleep(3)
            ov_t = fetch_text(org, "charity-overview"); time.sleep(3)
        except Exception as e:  # noqa: BLE001
            summary.append(dict(charity=s.charity_name, regno=s.registered_charity_number, error=str(e)[:80]))
            continue
        checks = []
        dates, fin = parse_table(fin_t, list(FIN_MAP))
        for lab, vals in fin.items():
            sname, col = FIN_MAP[lab]
            for d, (v, tol) in zip(dates, vals):
                df = src[sname]
                hit = df[df.d == d]
                ours = None if hit.empty else hit.iloc[0][col]
                ours = None if pd.isna(ours) else float(ours)
                if v is None and ours is None:
                    continue
                if sname == "pb" and hit.empty:
                    continue  # Part B not filed for that year (income under £500k) – not comparable
                ok = (v is None and ours in (None, 0.0)) or (v is not None and ours is not None and abs(v - ours) <= tol)
                checks.append(dict(item=lab, period=d, register=v, extract=ours, match=ok))
        dates_a, ass = parse_table(ass_t, list(ASSET_MAP))
        for lab, vals in ass.items():
            for d, (v, tol) in zip(dates_a, vals):
                hit = pb[pb.d == d]
                if hit.empty:
                    continue
                ours = hit.iloc[0][ASSET_MAP[lab]]
                ours = None if pd.isna(ours) else float(ours)
                ok = (v is None and ours in (None, 0.0)) or (v is not None and ours is not None and abs(v - ours) <= tol)
                checks.append(dict(item=lab, period=d, register=v, extract=ours, match=ok))
        ov = parse_overview(ov_t)
        latest_pb = pb.sort_values("d").tail(1)
        emp = None if latest_pb.empty or pd.isna(latest_pb.iloc[0].count_employees) else int(latest_pb.iloc[0].count_employees)
        checks.append(dict(item="Employees (latest)", period=None, register=ov["employees"], extract=emp, match=(ov["employees"] or 0) == (emp or 0)))  # page omits the line when 0
        checks.append(dict(item="Trustees (count)", period=None, register=ov["trustees"], extract=ntr, match=ov["trustees"] == ntr))
        word = STATUS_WORDS.get(ch)
        rt = (ov["reporting_text"] or "").lower()
        checks.append(dict(item="Reporting status", period=None, register=ov["reporting_text"], extract=ch,
                           match=(word in rt) if word else None))
        for c in checks:
            c.update(charity=s.charity_name, regno=s.registered_charity_number, org=org)
        rows += checks
        k = [c for c in checks if c["match"] is not None]
        summary.append(dict(charity=s.charity_name, regno=s.registered_charity_number, band=s.band,
                            score=s.overall_score, checked=len(k), matched=sum(c["match"] for c in k),
                            years_on_register=len(dates)))
        print(f"{s.registered_charity_number} {s.charity_name[:40]}: {sum(c['match'] for c in k)}/{len(k)} match", flush=True)
    det = pd.DataFrame(rows)
    det.to_csv(out / "sample_check_detail.csv", index=False)
    pd.DataFrame(summary).to_csv(out / "sample_check_summary.csv", index=False)
    mism = det[det.match == False] if not det.empty else det  # noqa: E712
    print(f"\nTOTAL {int(det.match.fillna(False).sum())}/{int(det.match.notna().sum())} checks match; mismatches: {len(mism)}")
    if len(mism):
        print(mism[["regno", "item", "period", "register", "extract"]].to_string(index=False))


if __name__ == "__main__":
    main()
