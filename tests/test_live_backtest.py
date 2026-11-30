import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from charityrisk.config import load_config  # noqa: E402


def test_published_backtest_matches_live_config():
    """The methodology page shows these figures; they must come from the config actually in use.
    If this fails: python scripts/validation/update_live_backtest.py <parquet_dir>"""
    bt = json.loads((ROOT / "docs" / "validation" / "live_backtest.json").read_text())
    assert bt["config_version"] == load_config()["version"]
    assert [b["band"] for b in bt["primary"]["by_band"]] == ["Low", "Moderate", "High", "Severe"]
