# Charity risk dashboard (England & Wales)

A project of [Eastside People](https://eastsidepeople.org), experts in charity change and transformation.

A monthly, auto-updating risk dashboard for registered charities with latest income over £500k, built from the Charity Commission's register extract (Open Government Licence v3). It is a static site on GitHub Pages and is not indexed by search engines.

**Method first.** Every score shows its reasons, all thresholds live in one config file, and the method is back-tested against later removals from the register (`docs/stage3_validation.md`). The score **ranks** risk better than chance (AUC ≈ 0.70). It is **not** a prediction: even in Severe, about 96% of charities were not removed from the register at all within two years, and 98% were not removed as failures. The methodology page reads these figures from `docs/validation/live_backtest.json`; regenerate that file with `python scripts/validation/update_live_backtest.py work/parquet` after any config change (a test fails if it is stale).

## Layout
| Path | What |
|---|---|
| `config/scoring.toml` | **All** weights, thresholds and band cut-offs. Every change is logged with its evidence in `docs/config_changelog.md`. |
| `config/proposals/` | Alternative configs tested in the back-test |
| `src/charityrisk/` | `features.py` (data → one row per charity, current or point-in-time), `scoring.py` (pure rules + reasons), `backtest.py`, `snapshots.py`, `risers.py`, `trends.py`, `regions.py`, `download.py`, `export.py` |
| `scripts/pipeline.py` | The monthly run: download → score → snapshot → archive → risers → trends → site data |
| `scripts/build_site.py` | Copies `web/` into `site/`, writes `robots.txt`, refuses to build if any page lacks `noindex` |
| `scripts/validation/` | `backtest.py`; `sample_check.py` (figures vs public register pages) |
| `scripts/explore/` | Stage 1: schema check against the Data Definition, profiling |
| `data/snapshots/` | **Committed history.** `scores/` and `trustees/`, each a full copy per month (`base/`) plus a change file per run (`changes/`) |
| `data/archive/` | **Committed monthly archive**: `YYYY-MM.json.gz` (ranking + factor scores, ~0.6 MB) and `index.json`; published on the Archives page |
| `data/reference/postcode_region.parquet` | Committed cache of postcode → region lookups |
| `BACKLOG.md` | Changes we might make, and what we decided about them |
| `docs/` | Stage write-ups, config changelog, and `reference/Data_Definition.docx` |
| `web/` | The dashboard: five pages plus `assets/` (no frameworks or external scripts) |
| `.github/workflows/monthly.yml` | Monthly GitHub Actions run (1st of the month) |

The raw extract is never committed. It goes into `work/`, which is git-ignored, and each table's raw files are deleted as soon as it's converted.

## Run locally
```bash
pip install -r requirements.txt
python -m pytest -q                        # scoring rules, snapshots, risers, postcodes, back-test freshness
python scripts/pipeline.py                 # downloads 8 tables (~230 MB zipped), scores, snapshots, writes site/data
python scripts/build_site.py               # assembles site/
python -m http.server -d site 8000         # http://localhost:8000
```
- `--parquet-dir work/parquet` reuses a previous download.
- `--no-api` skips postcode lookups: uncached postcodes then fall back to the approximate postcode area.

Validation:
```bash
python scripts/score.py work/parquet out/scores.parquet
python scripts/validation/backtest.py work/parquet out/bt --months 24 --cohorts 2023,2024
python scripts/validation/sample_check.py work/parquet out/scores.parquet out/sample      # ~4 minutes, rate-limited
```

## Dashboard pages
| Page | What it shows |
|---|---|
| `index.html` | Ranked list with search (name or charity number) and filters for band, size, cause and region. Rank is always the position among all charities. The filtered list can be downloaded as CSV, and filters are kept in the URL so a view can be shared. |
| `charity.html?no=<charity number>` (older `?org=<organisation_number>` links still work) | Band, score, rank and summary; each factor's score with its reasons; 5-year income and expenditure chart (with table view); Part B balance sheet; profile; link to the official register entry |
| `trends.html` | Deficit share and median free reserves by accounts year (incomplete years marked hollow and explained); risk-band shares at like-for-like point-in-time dates; group comparison. Breakdowns: size, cause, region. |
| `risers.html` | Biggest score rises over the last 30 days and by calendar month, from the committed snapshots, with the factors that drove each rise |
| `methodology.html` | Method, live weights and thresholds (read from the deployed config), validation results, limitations |
| `archives.html` | Each month's ranking and factor scores as published on the 1st, kept unchanged: search, filter by band, download CSV, and compare two months (band movements, biggest rises and falls, charities entering or leaving scope). Per-charity detail pages are not archived. |

Every page carries `<meta name="robots" content="noindex, nofollow">`, and `build_site.py` refuses to build if any page lacks the tag. **This tag is what keeps the site out of search results.** A `robots.txt` is also published, but crawlers only read `robots.txt` at the root of a domain (`apghd.github.io/robots.txt`), and a project site at `/Charitycrisis/` cannot place a file there. To make it effective, either create a repository named `apghd.github.io` containing a `robots.txt` with `User-agent: *` / `Disallow: /Charitycrisis/`, or serve the site from a custom domain. Charts follow a validated palette: income and spending use colourblind-safe series colours, and bands use a single-hue ramp that runs light to dark in order of severity. Every chart has a table view, and every band is labelled in text, not by colour alone. Pages work at phone width and in dark mode.

## Monthly automation
`.github/workflows/monthly.yml` runs at 05:23 UTC on the **1st of each month**, with the 2nd and 3rd as automatic retries in case GitHub skips or delays a scheduled run (a retry exits at once if that month's archive already exists). It can also be started manually from the Actions tab, where **site-only** is the default: it redeploys the pages with the data already live (taken from the last deploy and checked against the live `meta.json`), so a wording or layout change never moves the data. Choose **full-update** to refresh the data outside the schedule, or dispatch with `gh api -X POST repos/Apghd/Charitycrisis/actions/workflows/monthly.yml/dispatches -f ref=main -f "inputs[mode]=full-update"`. Changes to scoring, the pipeline or the shape of the data files need a full update. Runs from any branch other than main build and test but never publish or commit. A full update runs these steps:
1. Runs the tests.
2. Downloads the extract from `ccewuksprdoneregsadata1.blob.core.windows.net` (the only host it needs).
3. Scores every in-scope charity, counting trustee resignations against earlier snapshots.
4. **Guard:** if the in-scope count drops more than 10% from the previous snapshot, the run aborts without writing anything, so a partial extract can't pollute the history.
5. Writes the snapshots and the month's archive file. Both are append-only: an existing date or month is never rewritten.
6. Rebuilds risers, trends and site data, and deploys to Pages.
7. Commits only `data/snapshots/`, `data/archive/` and `data/reference/`.

Monthly data commits keep the repository active, so GitHub won't disable the schedule (it does this after 60 days without activity). The site shows an "Out of date" warning if its data is more than 35 days old.

### Snapshots
- Each kind is stored as a full monthly copy plus a file of rows **added / changed / removed** since the previous run. `snapshots.scores_on(date)` and `trustees_on(date)` rebuild any day exactly, and the tests check this.
- Size is about 1.3 MB per monthly snapshot, roughly 16 MB a year, plus about 0.6 MB a month for the archive.
- **Scores** store each month's band, factor scores and config version, plus the register flags that are only published as a current state (reporting status, insolvency, administration), so they become back-testable over time.
- **Trustees** store ids, chair flag, person/organisation type and appointment date, **not names**. A trustee who disappears while their charity is still in scope counts as a resignation; the trustee factor flags 2+ resignations in 12 months and/or a board of 5 or fewer. Tracking began on 29 Nov 2026.

## Score scale and the Insolvent category
Scores run from **0 (very low risk) to 100 (insolvent)**. Bands: Low, Moderate, High and Severe come from the weighted score and band rules (Severe tops out at 99.9). **Insolvent** is a separate category: any charity the Charity Commission register shows as insolvent or in administration gets exactly **100**, with the note "The Charity Commission register shows this charity as insolvent or in administration." These settings live in the `[insolvent]` section of `config/scoring.toml`.

## Changing the scoring
1. Edit `config/scoring.toml` and bump `version`.
2. Run the tests and the back-test, and compare with `docs/stage3_validation.md`.
3. Record the change and its evidence in `docs/config_changelog.md`.

The risers view labels any rise that spans a change of config version as "scoring method changed", so a method change isn't mistaken for a change in risk.

## Data notes
- **Scope:** registered main charities (`linked_charity_number = 0`) with `latest_income` over £500k, about 15.4k.
- **Accounts lag:** accounts are due 10 months after year end, so "current" scores mostly reflect accounts for years that ended 12–20 months ago. The trends show the latest year's completeness: FY2026 is only 12% filed.
- **Not in the extract:** regulatory alerts, unpublished or closed inquiries, insolvency of *removed* charities, and past trustee boards.
- **Region** is the region of the registered contact postcode (ONS data via postcodes.io), so usually the head office. 4.5% of in-scope charities have no usable postcode and show as "Unknown".
