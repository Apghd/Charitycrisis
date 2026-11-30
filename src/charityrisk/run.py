"""Score a feature frame."""
import pandas as pd

from .config import size_band
from .features import build_features
from .scoring import score_charity, years


def score_frame(feat: pd.DataFrame, cfg: dict) -> pd.DataFrame:
    rows = []
    for f in feat.to_dict("records"):
        s = score_charity(f, cfg)
        ys = years(f)
        income = ys[0]["income"] if ys else None
        s.update(organisation_number=f["organisation_number"], registered_charity_number=f["registered_charity_number"],
                 charity_name=f["charity_name"], latest_income=income, size_band=size_band(income, cfg) or "Not known",
                 latest_fy_end=ys[0]["end_date"] if ys else None)
        rows.append(s)
    out = pd.DataFrame(rows)
    out["config_version"] = cfg["version"]
    return out


def score_population(con, cfg, as_of, point_in_time: bool):
    feat = build_features(con, as_of, point_in_time, cfg)
    return feat, score_frame(feat, cfg)
