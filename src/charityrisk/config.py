import tomllib
from pathlib import Path

DEFAULT = Path(__file__).resolve().parents[2] / "config" / "scoring.toml"


def load_config(path: str | Path = DEFAULT) -> dict:
    with open(path, "rb") as fh:
        cfg = tomllib.load(fh)
    total = sum(cfg["weights"].values())
    if abs(total - 1.0) > 1e-6:
        raise ValueError(f"weights must sum to 1.0, got {total}")
    return cfg


def size_band(income, cfg: dict) -> str | None:
    if income is None or income != income:
        return None
    label = None
    for name, lo in sorted(cfg["size_bands"].items(), key=lambda kv: kv[1]):
        if income >= lo:
            label = name
    return label
