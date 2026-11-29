# Charity risk dashboard (England & Wales)

A daily, auto-updating risk dashboard for registered charities with latest income over £500k, built from the Charity Commission's full register extract. It is a static site on GitHub Pages and is not indexed by search engines.

**Accuracy and a transparent method come first.** Every score shows its reasons, all thresholds live in one config file, and the method has been back-tested against later removals from the register. Read `docs/stage3_validation.md` before relying on it: the score ranks risk better than chance (AUC ≈ 0.68) but is **not** a prediction.

## Layout
| Path | What |
|---|---|
| `config/scoring.toml` | **All** weights, thresholds and band cut-offs. Changes are logged in `docs/config_changelog.md`. |
| `config/proposals/` | Alternative configs tested in the back-test but not adopted |
| `src/charityrisk/` | `features.py` (data → one row per charity, current or point-in-time), `scoring.py` (pure scoring rules + reasons), `backtest.py`, `snapshots.py`, `risers.py`, `trends.py`, `regions.py`, `download.py`, `export.py` |
| `scripts/pipeline.py` | The daily run: download → score → snapshot → risers → trends → site data |
| `scripts/build_site.py` | Copies `web/` into `site/`, adds `robots.txt`, and refuses to build if any page lacks `noindex` |
| `scripts/validation/` | `backtest.py`, `sample_check.py` (compares figures with the public register pages) |
| `scripts/explore/` | Stage 1 data-profiling queries |
| `data/snapshots/` | **Committed** dated history: `scores/` and `trustees/`, each as `base/` (monthly full copy) + `changes/YYYY/` (daily diff) |
| `data/reference/postcode_region.parquet` | Committed cache of postcode → region lookups |
| `docs/` | Stage write-ups: field mapping, scoring, validation, config changelog |
| `.github/workflows/daily.yml` | Daily GitHub Actions run |

The raw extract is never committed. It is downloaded into `work/` (git-ignored) and deleted as each table is converted.

## Run it locally
```bash
pip install -r requirements.txt
python -m pytest -q                                  # scoring and snapshot tests
python scripts/pipeline.py                           # downloads the extract (~230 MB zipped, ~4 GB unzipped, processed one table at a time)
python scripts/build_site.py                         # assembles site/
python -m http.server -d site 8000                   # browse http://localhost:8000
```
To re-run without downloading again, use `python scripts/pipeline.py --parquet-dir work/parquet`.
To avoid calling postcodes.io, add `--no-api`; postcodes not already cached then fall back to approximate postcode areas.

Validation:
```bash
python scripts/validation/backtest.py work/parquet out/bt 24 2023,2024                 # live config
python scripts/validation/backtest.py work/parquet out/bt 24 2023,2024 config/proposals/A_no_deficit_floors.toml
python scripts/score.py work/parquet out/scores.parquet && \
python scripts/validation/sample_check.py work/parquet out/scores.parquet out/sample   # 10 charities vs register pages
```

## Daily automation
`.github/workflows/daily.yml` runs at 05:23 UTC every day, and can also be started manually from the Actions tab ("Run workflow"). Each run:
1. Runs the tests.
2. Downloads the 8 extract tables it needs from `ccewuksprdoneregsadata1.blob.core.windows.net`.
3. Re-scores every in-scope charity.
4. Writes that day's snapshots. They are append-only: an existing date is never overwritten. If the in-scope count falls more than 10% below the previous snapshot, the run **aborts** without writing, because a partial extract shouldn't pollute the history.
5. Rebuilds risers, trends and site data, and deploys to Pages.
6. Commits only `data/snapshots/` and `data/reference/`.

**One-time setup on GitHub:**
1. Merge this work into the default branch. Scheduled workflows only run there.
2. Go to Settings → Pages → Build and deployment → Source: **GitHub Actions**.
3. Go to Settings → Actions → General → Workflow permissions: **Read and write**, so the workflow can commit snapshots. If the default branch is protected, allow `github-actions[bot]` to push or the commit step will fail.
4. GitHub Pages on a private repository needs a paid plan; on a free plan the repository must be public. The pages carry `noindex` and `robots.txt` disallows crawling, but anyone with the URL can view the site.

**Monitoring:** GitHub emails the repository owner when a scheduled run fails. If the Commission changes the extract format (column renames), the run will fail loudly rather than publish wrong scores.

## Changing the scoring
1. Edit `config/scoring.toml` and bump its `version`.
2. Run the tests and the back-test (above). Compare AUC and failure rate by band with `docs/stage3_validation.md`.
3. Record the change and its evidence in `docs/config_changelog.md`.

Snapshots store `config_version`. A change of version shows up as a jump in the risers view and is labelled there. Don't read a jump at a version change as a real change in risk.

## Data notes (summary; details in `docs/`)
- **Source:** the Charity Commission register extract (OGL v3). Scope: registered main charities (`linked_charity_number = 0`) with `latest_income > £500k`, about 15.4k.
- **Accounts lag:** accounts are due 10 months after year end, so a "current" score mostly reflects accounts for years ended 12–20 months ago.
- **Not in the extract:** live regulatory alerts, unpublished inquiries, insolvency of *removed* charities, and past trustee boards. That's why the daily trustee snapshots exist.
- **Region** is the region of the registered contact postcode (ONS, via postcodes.io), so it's often the head office. 4.5% of in-scope charities have no usable postcode and are shown as "Unknown".
