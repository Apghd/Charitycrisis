"""Region of a charity's registered contact postcode.

Primary source: postcodes.io bulk lookup (open data derived from the ONS Postcode
Directory, OGL). Results are cached in data/reference/postcode_region.parquet so each
daily run only looks up postcodes not seen before. If a lookup fails (terminated or
mistyped postcode, or the service is unavailable) the postcode *area* is mapped to its
majority region; such rows are marked source='area' (approximate).

Region = ONS region for England; 'Wales' for Wales; 'Outside England & Wales' otherwise.
This is the region of the registered address (often HQ), not where the charity works.
"""
from __future__ import annotations

import datetime as dt
import json
import re
import time
import urllib.request
from pathlib import Path

import pandas as pd

API = "https://api.postcodes.io/postcodes?filter=postcode,region,country"

AREA_REGION = {
    "London": "E EC N NW SE SW W WC BR CR EN HA IG RM SM TW UB",
    "South East": "BN CT GU HP ME MK OX PO RG RH SL SO TN DA KT",
    "East of England": "AL CB CM CO IP LU NR PE SG SS WD",
    "South West": "BA BH BS DT EX GL PL SN SP TA TQ TR",
    "West Midlands": "B CV DY HR ST TF WR WS WV SY",
    "East Midlands": "DE LE LN NG NN",
    "Yorkshire and The Humber": "BD DN HD HG HU HX LS S WF YO",
    "North West": "BB BL CA CH CW FY L LA M OL PR SK WA WN",
    "North East": "DH DL NE SR TS",
    "Wales": "CF LD LL NP SA",
    "Outside England & Wales": "AB DD DG EH FK G HS IV KA KW KY ML PA PH TD ZE BT GY JE IM",
}
AREA_TO_REGION = {a: r for r, areas in AREA_REGION.items() for a in areas.split()}


def normalise(pc: str | None) -> str | None:
    if not pc or not isinstance(pc, str):
        return None
    s = re.sub(r"[^A-Z0-9]", "", pc.upper())
    if not re.fullmatch(r"[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2}", s):
        return None
    return f"{s[:-3]} {s[-3:]}"


def area_region(pc: str | None) -> str | None:
    if not isinstance(pc, str) or not pc:
        return None
    m = re.match(r"[A-Z]{1,2}", pc)
    return AREA_TO_REGION.get(m.group(0)) if m else None


def _region_from_api(res: dict | None) -> str | None:
    if not res:
        return None
    if res.get("country") == "England":
        return res.get("region")
    if res.get("country") == "Wales":
        return "Wales"
    return "Outside England & Wales" if res.get("country") else None


def lookup(postcodes: list[str], batch: int = 100) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for i in range(0, len(postcodes), batch):
        chunk = postcodes[i:i + batch]
        body = json.dumps({"postcodes": chunk}).encode()
        req = urllib.request.Request(API, data=body, headers={"Content-Type": "application/json",
                                                              "User-Agent": "charity-risk-dashboard"})
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = json.load(r)
                break
            except Exception:  # noqa: BLE001
                if attempt == 2:
                    data = {"result": []}
                time.sleep(2 * (attempt + 1))
        for item in data.get("result", []):
            out[item["query"]] = _region_from_api(item.get("result"))
        time.sleep(0.2)
    return out


def assign_regions(postcodes: pd.Series, cache_path: Path, use_api: bool = True) -> pd.DataFrame:
    """Return DataFrame [postcode_raw, postcode, region, region_source] aligned to input."""
    norm = postcodes.map(normalise)
    cache = pd.read_parquet(cache_path) if cache_path.exists() else pd.DataFrame(
        columns=["postcode", "region", "looked_up"])
    known = set(cache.postcode)
    todo = sorted({p for p in norm.dropna() if p not in known})
    if todo and use_api:
        res = lookup(todo)
        new = pd.DataFrame({"postcode": todo, "region": [res.get(p) for p in todo],
                            "looked_up": dt.date.today().isoformat()})
        # Only cache successful lookups so failures are retried on later runs.
        cache = pd.concat([cache, new[new.region.notna()]], ignore_index=True)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache.drop_duplicates("postcode", keep="last").sort_values("postcode").to_parquet(cache_path, index=False)
    m = dict(zip(cache.postcode, cache.region))
    region = norm.map(m)
    source = pd.Series(["ons"] * len(norm), index=norm.index).where(region.notna(), None)
    fb = region.isna()
    region[fb] = norm[fb].map(area_region)
    source[fb & region.notna()] = "area"
    region = region.fillna("Unknown")
    source = source.fillna("none")
    return pd.DataFrame({"postcode": norm, "region": region, "region_source": source})
