# Charity risk dashboard (England & Wales)

A daily, auto-updating risk dashboard for registered charities with latest income over £500k, built from the Charity Commission's register extract (Open Government Licence v3). It is a static site on GitHub Pages and is not indexed by search engines.

**Method first.** Every score shows its reasons, all thresholds live in one config file, and the method is back-tested against later removals from the register (`docs/stage3_validation.md`). The score **ranks** risk better than chance (AUC ≈ 0.69). It is **not** a prediction: even in Severe, about 98% of charities were not removed within two years.

## Layout
| Path | What |
|---|---|
| `config/scoring.toml` | **All** weights, thresholds and band cut-offs. Every change is logged with its evidence in `docs/config_changelog.md`. |
| `config/proposals/` | Alternative configs tested in the back-test |
| `src/charityrisk/` | `features.py` (data → one row per charity, current or point-in-time), `scoring.py` (pure rules + reasons), `backtest.py`, `snapshots.py`, `risers.py`, `trends.py`, `regions.py`, `download.py`, `export.py` |
| `scripts/pipeline.py` | The daily run: download → score → snapshot → risers → trends → site data |
| `scripts/build_site.py` | Copies `web/` into `site/`, writes `robots.txt`, refuses to build if any page lacks `noindex` |
| `scripts/validation/` | `backtest.py`; `sample_check.py` (figures vs public register pages) |
| `scripts/explore/` | Stage 1: schema check against the Data Definition, profiling |
| `data/snapshots/` | **Committed history.** `scores/` and `trustees/`, each a monthly `base/` plus daily `changes/` |
| `data/reference/postcode_region.parquet` | Committed cache of postcode → region lookups |
| `docs/` | Stage write-ups, config changelog, and `reference/Data_Definition.docx` |
| `.github/workflows/daily.yml` | Daily GitHub Actions run |

The raw extract is never committed. It goes into `work/`, which is git-ignored, and each table's raw files are deleted as soon as it's converted.

## Run locally
```bash
pip install -r requirements.txt
python -m pytest -q                        # 60 tests: scoring rules, snapshots, risers, postcodes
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

## Daily automation
`.github/workflows/daily.yml` runs at 05:23 UTC every day, and can also be started manually from the Actions tab. Each run:
1. Runs the tests.
2. Downloads the extract from `ccewuksprdoneregsadata1.blob.core.windows.net` (the only host it needs).
3. Scores every in-scope charity.
4. **Guard:** if the in-scope count drops more than 10% from the previous snapshot, the run aborts without writing anything, so a partial extract can't pollute the history.
5. Writes that day's snapshots. They are append-only: an existing date is never rewritten.
6. Rebuilds risers, trends and site data, and deploys to Pages.
7. Commits only `data/snapshots/` and `data/reference/`.

Daily data commits also keep the repository active, so GitHub won't disable the schedule (it does this after 60 days without activity).

### Snapshots
- Each kind is stored as a full monthly copy plus a file of rows **added / changed / removed** since the previous run. `snapshots.scores_on(date)` and `trustees_on(date)` rebuild any day exactly, and the tests check this.
- Size is about 1.3 MB per monthly base plus small daily files, roughly 16 MB a year. A day with no register changes writes an empty change file.
- **Scores** store each day's band, factor scores and config version, plus the register flags that are only published as a current state (reporting status, insolvency, administration), so they become back-testable over time.
- **Trustees** store ids, chair flag, person/organisation type and appointment date, **not names**. A trustee who disappears while their charity is still in scope is a real departure, and that becomes the measured turnover factor once enough history builds up.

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
