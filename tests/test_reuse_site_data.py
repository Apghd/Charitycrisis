import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import reuse_site_data as r  # noqa: E402

META = {"generated_utc": "2026-12-20T18:00:00Z", "extract_date": "2026-12-20", "config_version": "2026.12-s5", "n": 3}


def prev_site(tmp_path, meta=META):
    d = tmp_path / "prev" / "data"; (d / "detail").mkdir(parents=True)
    (d / "meta.json").write_text(json.dumps(meta)); (d / "detail" / "0.json").write_text("{}")
    return tmp_path / "prev"


def test_reuse_copies_data_when_it_matches_live(tmp_path):
    prev = prev_site(tmp_path); out = tmp_path / "site" / "data"
    r.reuse(prev, out, live_meta=dict(META))
    assert (out / "detail" / "0.json").exists() and r.verify(prev, out)


def test_reuse_refuses_an_artifact_that_is_not_what_is_live(tmp_path):
    prev = prev_site(tmp_path)
    with pytest.raises(SystemExit, match="not the data that is live"):
        r.reuse(prev, tmp_path / "site" / "data", live_meta={**META, "extract_date": "2026-12-03"})
    assert not (tmp_path / "site" / "data").exists()


def test_reuse_replaces_stale_files_and_verify_catches_changes(tmp_path):
    prev = prev_site(tmp_path); out = tmp_path / "site" / "data"; out.mkdir(parents=True); (out / "stale.json").write_text("x")
    r.reuse(prev, out, live_meta=dict(META))
    assert not (out / "stale.json").exists()
    (out / "meta.json").write_text(json.dumps({**META, "n": 4}))
    with pytest.raises(SystemExit, match="must not change data"):
        r.verify(prev, out)


def test_reuse_needs_previous_data(tmp_path):
    with pytest.raises(SystemExit, match="No data"):
        r.reuse(tmp_path, tmp_path / "o", live_meta=META)
