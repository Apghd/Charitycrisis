import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from charityrisk.export import N_SHARDS, charity_number_lookup  # noqa: E402


def test_charity_number_lookup_maps_charity_number_to_org_in_every_shard():
    recs = [{"registered_charity_number": 1089464, "organisation_number": 3987102},   # numbers differ
            {"registered_charity_number": 1045315, "organisation_number": 1045315}]   # numbers match
    shards = charity_number_lookup(recs)
    assert len(shards) == N_SHARDS                                    # empty shards are still written
    assert shards[1089464 % N_SHARDS]["1089464"] == 3987102
    assert shards[1045315 % N_SHARDS]["1045315"] == 1045315
    assert sum(len(v) for v in shards.values()) == 2


def test_beneficiary_coverage_handles_missing_values():
    import numpy as np
    import pandas as pd
    from charityrisk.export import beneficiary_coverage
    attrs = pd.DataFrame({"organisation_number": [1, 2, 3, 4, 5],
                          "beneficiaries": [["A", "B"], np.array(["A"], dtype=object), None, float("nan"), pd.NA]})
    scores = pd.DataFrame({"organisation_number": [1, 2, 3, 4]})          # charity 5 is not in scope
    assert beneficiary_coverage(attrs, scores) == {"n": 4, "with_any_pct": 50.0, "avg_groups": 1.5}
    assert beneficiary_coverage(attrs.drop(columns="beneficiaries"), scores) is None
