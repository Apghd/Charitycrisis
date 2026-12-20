import datetime as dt
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from charityrisk.trends import band_dates  # noqa: E402

D = dt.date


def test_each_november_appears_without_editing_code():
    # 1 Jan 2027: Nov 2026 is 33 days back, so it is shown (the bug: it was missing)
    assert band_dates(D(2027, 1, 1)) == [D(2023, 11, 29), D(2024, 11, 29), D(2025, 11, 29), D(2026, 11, 29), D(2027, 1, 1)]
    # a year on, 2027 and the following years arrive by themselves
    assert band_dates(D(2028, 1, 1))[-3:] == [D(2026, 11, 29), D(2027, 11, 29), D(2028, 1, 1)]


def test_a_november_next_to_the_current_extract_is_not_duplicated():
    # December runs: today's extract stands in for 29 Nov of the same year
    assert band_dates(D(2026, 12, 3)) == [D(2023, 11, 29), D(2024, 11, 29), D(2025, 11, 29), D(2026, 12, 3)]


def test_boundary_and_order():
    assert D(2026, 11, 29) not in band_dates(D(2026, 12, 27))            # exactly 28 days: merged
    assert D(2026, 11, 29) in band_dates(D(2026, 12, 28))                # 29 days: kept
    for today in (D(2026, 12, 3), D(2027, 1, 1), D(2027, 11, 29), D(2030, 6, 15)):
        ds = band_dates(today)
        assert ds == sorted(set(ds)) and ds[-1] == today and ds[0] == D(2023, 11, 29)


def test_beneficiary_dimension_counts_a_charity_in_each_group_and_skips_undeclared():
    import pandas as pd
    from charityrisk.config import load_config
    from charityrisk.trends import _dims, tidy_label

    cfg = load_config()
    df = pd.DataFrame({"organisation_number": [1, 2, 3], "income": [6e5, 2e6, 9e6], "band": ["Low", "High", "Low"]})
    attrs = pd.DataFrame({"organisation_number": [1, 2, 3], "region": ["London"] * 3, "causes": [["Animals"]] * 3,
                          "beneficiaries": [["Children/young People", "Elderly/old People"], ["Children/young People"], None]})
    b = _dims(df, attrs, cfg)
    b = b[b.dimension == "Beneficiary"]
    assert sorted(b.group) == ["Children/young people", "Children/young people", "Elderly/old people"]   # charity 1 in two groups
    assert 3 not in set(b.organisation_number)                                                           # none declared: not a group
    assert tidy_label("People Of A Particular Ethnic Or Racial Origin") == "People of a particular ethnic or racial origin"
    assert tidy_label(None) is None
    # without beneficiary data the other dimensions are unaffected
    assert "Beneficiary" not in set(_dims(df, attrs.drop(columns="beneficiaries"), cfg).dimension)
