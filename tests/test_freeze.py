import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from charityrisk.freeze import freeze_trends  # noqa: E402

CFG = {"version": "test-v1"}


def test_trends_are_frozen_once_per_month_and_never_overwritten(tmp_path):
    live = tmp_path / "trends.json"
    live.write_text(json.dumps({"financial": [{"n": 1}], "bands": [{"n": 2}], "beneficiary": {"n": 3}}))
    root = tmp_path / "trends"
    assert freeze_trends(live, CFG, dt.date(2027, 1, 1), root).startswith("2027-01 written")
    doc = json.loads((root / "2027-01.json").read_text())
    assert (doc["month"], doc["extract_date"], doc["config_version"]) == ("2027-01", "2027-01-01", "test-v1")
    assert doc["financial"] == [{"n": 1}] and doc["bands"] == [{"n": 2}] and doc["beneficiary"] == {"n": 3}
    # a retry on the 2nd, with different live data, must not change the frozen copy
    live.write_text(json.dumps({"financial": [{"n": 99}], "bands": []}))
    assert freeze_trends(live, CFG, dt.date(2027, 1, 2), root) == "2027-01 exists (not overwritten)"
    assert json.loads((root / "2027-01.json").read_text())["financial"] == [{"n": 1}]
    # a new month gets its own file
    assert freeze_trends(live, CFG, dt.date(2027, 2, 1), root).startswith("2027-02 written")
    assert sorted(p.name for p in root.glob("*.json")) == ["2027-01.json", "2027-02.json"]


def test_freeze_records_its_source_when_backfilled(tmp_path):
    live = tmp_path / "t.json"; live.write_text('{"financial": [], "bands": []}')
    freeze_trends(live, CFG, dt.date(2026, 12, 3), tmp_path / "x", source="published site data")
    assert json.loads((tmp_path / "x" / "2026-12.json").read_text())["source"] == "published site data"
