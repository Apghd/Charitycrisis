"""Compare extract figures for a stratified sample of charities with their public register pages.

Usage: python scripts/validation/sample_check.py <parquet_dir> <scores.parquet> <out_dir> [--n 10] [--seed 7]

Fetches three public pages per charity (overview, financial history, assets and liabilities),
pausing 8 seconds (backing off on HTTP 403) between requests, parses the displayed tables and compares every figure.
Pages show rounded values (e.g. £3.02m): "match" means equal within the page's rounding.
Detail pages are keyed on organisation_number, not the registered charity number.
"""
import argparse
import datetime as dt
import html
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

import duckdb
import pandas as pd

URL = "https://register-of-charities.charitycommission.gov.uk/en/charity-search/-/charity-details/{org}/{page}"
MONEY = r"(-?£-?[\d,.]+[km]?|N/A)"
FIN = {"Total gross income": ("ar", "total_gross_income"), "Total expenditure": ("ar", "total_gross_expenditure"),
       "Income from government grants": ("pa", "income_from_government_grants"),
       "Income - Donations and legacies": ("pb", "income_donations_and_legacies"),
       "Income - Charitable activities": ("pb", "income_charitable_activities"),
       "Income - Investment": ("pb", "income_investments"),
       "Expenditure - Charitable activities": ("pb", "expenditure_charitable_expenditure")}
ASSETS = {"Own use assets": "assets_own_use", "Long-term investments": "assets_long_term_investment",
          "Other assets": "assets_other_assets", "Total liabilities": "assets_total_liabilities",
          "Defined benefit pension scheme asset or liability": "defined_benefit_pension_scheme"}
STATUS_WORD = {"Submission Received": "on time", "Submission Received Late": "late",
               "Submission Overdue": "overdue", "Submission Double Default": "default"}


PAUSE = 8  # seconds between requests; the site rate-limits faster access


def page_text(org, page):
    req = urllib.request.Request(URL.format(org=org, page=page), headers={"User-Agent": "charity-risk-dashboard validation (low volume)"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                raw = r.read().decode("utf-8", "replace")
            break
        except urllib.error.HTTPError as e:
            if e.code != 403 or attempt == 2:
                raise
            time.sleep(60 * (attempt + 1))  # back off when rate-limited
    raw = re.sub(r"<script.*?</script>|<style.*?</style>", " ", raw, flags=re.S)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", raw)))


def money(tok):
    if tok == "N/A":
        return None, 0.0
    t = tok.replace("£", "").replace(",", "")
    neg, t = "-" in t, t.replace("-", "")
    mult = 1e6 if t.endswith("m") else 1e3 if t.endswith("k") else 1
    num = t.rstrip("km")
    dec = len(num.split(".")[1]) if "." in num else 0
    return float(num) * mult * (-1 if neg else 1), 0.5 * mult / 10 ** dec + 0.51


def table(text, labels):
    m = re.search(r"data table below\. (?:Financial period end date Income / Expenditure|Asset / Liability) ((?:\d\d/\d\d/\d{4} ?)+)", text)
    if not m:
        return [], {}
    dates = [dt.datetime.strptime(d, "%d/%m/%Y").date() for d in m.group(1).split()]
    rows = {}
    for lab in labels:
        mm = re.search(re.escape(lab) + " " + " ".join([MONEY] * len(dates)), text[m.end():])
        if mm:
            rows[lab] = [money(g) for g in mm.groups()]
    return dates, rows


def same(reg, tol, ours):
    if reg is None:
        return ours in (None, 0.0)
    return ours is not None and abs(reg - ours) <= tol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("parquet_dir"); ap.add_argument("scores"); ap.add_argument("out_dir")
    ap.add_argument("--n", type=int, default=10); ap.add_argument("--seed", type=int, default=7)
    a = ap.parse_args()
    pq, out = Path(a.parquet_dir), Path(a.out_dir); out.mkdir(parents=True, exist_ok=True)
    sc = pd.read_parquet(a.scores)
    per = {"Severe": 3, "High": 3, "Moderate": 2, "Low": 2}
    sample = pd.concat([sc[sc.band == b].sample(k, random_state=a.seed) for b, k in per.items()]).head(a.n)
    con = duckdb.connect()
    detail, summary = [], []
    for _, s in sample.iterrows():
        org = int(s.organisation_number)
        src = {k: con.execute(f"SELECT * FROM '{pq}/{t}.parquet' WHERE organisation_number = {org}").df()
               for k, t in [("ar", "charity_annual_return_history"), ("pa", "charity_annual_return_parta"), ("pb", "charity_annual_return_partb")]}
        for d in src.values():
            d["d"] = pd.to_datetime(d.fin_period_end_date).dt.date
        status = con.execute(f"SELECT charity_reporting_status FROM '{pq}/charity.parquet' WHERE organisation_number = {org}").fetchone()[0]
        n_tr = con.execute(f"SELECT count(*) FROM '{pq}/charity_trustee.parquet' WHERE organisation_number = {org} AND linked_charity_number = 0").fetchone()[0]
        texts = {}
        try:
            for p in ["financial-history", "assets-and-liabilities", "charity-overview"]:
                texts[p] = page_text(org, p); time.sleep(PAUSE)
        except Exception as e:  # noqa: BLE001
            print(f"{s.registered_charity_number}: could not fetch register pages ({e}); skipped", flush=True)
            continue
        checks = []
        dates, rows = table(texts["financial-history"], list(FIN))
        for lab, vals in rows.items():
            sname, col = FIN[lab]
            for d, (v, tol) in zip(dates, vals):
                hit = src[sname][src[sname].d == d]
                if hit.empty and sname == "pb":
                    continue  # no Part B that year (income under £500k)
                ours = None if hit.empty or pd.isna(hit.iloc[0][col]) else float(hit.iloc[0][col])
                if v is None and ours is None:
                    continue
                checks.append(dict(item=lab, period=d, register=v, extract=ours, match=same(v, tol, ours)))
        dates, rows = table(texts["assets-and-liabilities"], list(ASSETS))
        for lab, vals in rows.items():
            for d, (v, tol) in zip(dates, vals):
                hit = src["pb"][src["pb"].d == d]
                if hit.empty:
                    continue
                ours = None if pd.isna(hit.iloc[0][ASSETS[lab]]) else float(hit.iloc[0][ASSETS[lab]])
                checks.append(dict(item=lab, period=d, register=v, extract=ours, match=same(v, tol, ours)))
        ov = texts["charity-overview"]
        emp = re.search(r"(\d[\d,]*) Employee", ov); trs = re.search(r"(\d[\d,]*) Trustee\(s\)", ov)
        rep = re.search(r"Charity number: \d+ ([^.]{0,120}?(?:on time|late|overdue|default)[^.]{0,20}?\))", ov, flags=re.I)
        pb_latest = src["pb"].sort_values("d").tail(1)
        ours_emp = 0 if pb_latest.empty or pd.isna(pb_latest.iloc[0].count_employees) else int(pb_latest.iloc[0].count_employees)
        reg_emp = int(emp.group(1).replace(",", "")) if emp else 0  # page omits the line when 0
        checks.append(dict(item="Employees (latest)", period=None, register=reg_emp, extract=ours_emp, match=reg_emp == ours_emp))
        reg_tr = int(trs.group(1).replace(",", "")) if trs else None
        checks.append(dict(item="Trustees", period=None, register=reg_tr, extract=n_tr, match=reg_tr == n_tr))
        word = STATUS_WORD.get(status)
        checks.append(dict(item="Reporting status", period=None, register=rep.group(1) if rep else None, extract=status,
                           match=(word in rep.group(1).lower()) if (word and rep) else None))
        fin = [c for c in checks if c["item"] in ("Total gross income", "Total expenditure")]
        by = {}
        for c in fin:
            by.setdefault(c["period"], {})[c["item"]] = c["register"]
        streak = 0
        for p in sorted(by, reverse=True):
            if (by[p].get("Total expenditure") or 0) > (by[p].get("Total gross income") or 0):
                streak += 1
            else:
                break
        latest = by[max(by)] if by else {}
        for c in checks:
            c.update(regno=s.registered_charity_number, charity=s.charity_name)
        detail += checks
        k = [c for c in checks if c["match"] is not None]
        summary.append(dict(regno=s.registered_charity_number, charity=s.charity_name, band=s.band, score=s.overall_score,
                            register_income=latest.get("Total gross income"), register_expenditure=latest.get("Total expenditure"),
                            extract_income=s.latest_income, register_deficit_streak=streak,
                            our_deficit_streak=next((int(x.split("last ")[1].split()[0]) for x in s.reasons_deficit if "last" in x and "years" in x),
                                                    1 if (s.score_deficit or 0) > 0 else 0),
                            checked=len(k), matched=sum(bool(c["match"]) for c in k)))
        print(f"{s.registered_charity_number} {s.charity_name[:40]}: {summary[-1]['matched']}/{summary[-1]['checked']}", flush=True)
    det, summ = pd.DataFrame(detail), pd.DataFrame(summary)
    det.to_csv(out / "sample_check_detail.csv", index=False); summ.to_csv(out / "sample_check_summary.csv", index=False)
    bad = det[det.match == False]  # noqa: E712
    print(f"TOTAL {int(summ.matched.sum())}/{int(summ.checked.sum())} match; {len(bad)} mismatches")
    if len(bad):
        print(bad[["regno", "item", "period", "register", "extract"]].to_string(index=False))


if __name__ == "__main__":
    main()
