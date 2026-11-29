"""Download the extract to Parquet. Usage: python scripts/fetch_extract.py <out_dir> [table ...]  (default: all 13)"""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from charityrisk.download import ALL_TABLES, fetch_all  # noqa: E402

fetch_all(Path(sys.argv[1]), sys.argv[2:] or ALL_TABLES)
