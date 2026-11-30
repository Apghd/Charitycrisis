import datetime as dt
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from charityrisk.archive import COLUMNS, read_archive, write_archive  # noqa: E402
from charityrisk.scoring import FACTOR_LABELS  # noqa: E402

CFG = {"version": "test-v1"}


def frame(scores):
    rows = []
    for i, (s, band) in enumerate(scores):
        r = {"organisation_number": 100 + i, "registered_charity_number": 1000 + i, "charity_name": f"C{i}",
             "band": band, "overall_score": s, "weighted_score": s, "size_band": "£1m–£5m", "latest_income": 2e6,
             "latest_fy_end": dt.date(2025, 3, 31)}
        r.update({f"score_{k}": 10.0 for k in FACTOR_LABELS})
        rows.append(r)
    attrs = pd.DataFrame({"organisation_number": [100 + i for i in range(len(scores))], "region": "London"})
    return pd.DataFrame(rows), attrs


def test_written_once_in_rank_order_and_indexed(tmp_path):
    sc, at = frame([(12.0, "Low"), (100.0, "Insolvent"), (55.0, "Severe")])
    assert "written" in write_archive(sc, at, CFG, dt.date(2026, 12, 1), tmp_path)
    d = read_archive(tmp_path / "2026-12.json.gz")
    assert d["columns"] == COLUMNS and d["extract_date"] == "2026-12-01" and d["config_version"] == "test-v1"
    assert [r[COLUMNS.index("band")] for r in d["rows"]] == ["Insolvent", "Severe", "Low"]
    assert [r[0] for r in d["rows"]] == [1, 2, 3]
    idx = __import__("json").loads((tmp_path / "index.json").read_text())["months"]
    assert idx[0]["month"] == "2026-12" and idx[0]["band_counts"]["Insolvent"] == 1 and idx[0]["n"] == 3


def test_never_overwritten_within_month(tmp_path):
    sc, at = frame([(12.0, "Low")])
    write_archive(sc, at, CFG, dt.date(2026, 12, 1), tmp_path)
    before = (tmp_path / "2026-12.json.gz").read_bytes()
    sc2, at2 = frame([(99.0, "Severe")])
    assert "not overwritten" in write_archive(sc2, at2, CFG, dt.date(2026, 12, 2), tmp_path)
    assert (tmp_path / "2026-12.json.gz").read_bytes() == before


def test_new_month_adds_file(tmp_path):
    sc, at = frame([(12.0, "Low")])
    write_archive(sc, at, CFG, dt.date(2026, 11, 29), tmp_path)
    write_archive(sc, at, CFG, dt.date(2026, 12, 1), tmp_path)
    idx = __import__("json").loads((tmp_path / "index.json").read_text())["months"]
    assert [m["month"] for m in idx] == ["2026-11", "2026-12"]
