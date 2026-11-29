"""Region of each charity's registered contact postcode.

Primary source: postcodes.io bulk lookup (open data derived from the ONS Postcode Directory,
OGL). Results are cached in data/reference/postcode_region.parquet, so each daily run only
looks up postcodes not seen before; failed lookups are not cached and are retried later.
Fallback when a lookup fails: the postcode *area*'s majority region (region_source='area',
approximate). Region = ONS region (England), 'Wales', or 'Outside England & Wales'.
This is where the charity's registered address is (often its HQ), not where it works.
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
AREAS = {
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
AREA_TO_REGION = {a: r for r, s in AREAS.items() for a in s.split()}


def normalise(pc) -> str | None:
    if not isinstance(pc, str):
        return None
    s = re.sub(r"[^A-Z0-9]", "", pc.upper())
    if not re.fullmatch(r"[A-Z]{1,2}[0-9][A-Z0-9]?[0-9][A-Z]{2}", s):
        return None
    return f"{s[:-3]} {s[-3:]}"


def area_region(pc) -> str | None:
    if not isinstance(pc, str):
        return None
    m = re.match(r"[A-Z]{1,2}", pc)
    return AREA_TO_REGION.get(m.group(0)) if m else None


def _region(res: dict | None) -> str | None:
    if not res:
        return None
    country = res.get("country")
    if country == "England":
        return res.get("region")
    if country == "Wales":
        return "Wales"
    return "Outside England & Wales" if country else None


def lookup(postcodes: list[str], batch: int = 100) -> dict[str, str | None]:
    out: dict[str, str | None] = {}
    for i in range(0, len(postcodes), batch):
        body = json.dumps({"postcodes": postcodes[i:i + batch]}).encode()
        req = urllib.request.Request(API, data=body, headers={"Content-Type": "application/json",
                                                              "User-Agent": "charity-risk-dashboard"})
        data = {"result": []}
        for attempt in range(3):
            try:
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = json.load(r)
                break
            except Exception:  # noqa: BLE001
                time.sleep(2 * (attempt + 1))
        for item in data.get("result") or []:
            out[item["query"]] = _region(item.get("result"))
        time.sleep(0.2)
    return out


def assign_regions(postcodes: pd.Series, cache_path: Path, use_api: bool = True) -> pd.DataFrame:
    norm = postcodes.map(normalise)
    cache = (pd.read_parquet(cache_path) if cache_path.exists()
             else pd.DataFrame({"postcode": pd.Series(dtype=str), "region": pd.Series(dtype=str), "looked_up": pd.Series(dtype=str)}))
    todo = sorted(set(norm.dropna()) - set(cache.postcode))
    if todo and use_api:
        res = lookup(todo)
        new = pd.DataFrame({"postcode": todo, "region": [res.get(p) for p in todo], "looked_up": dt.date.today().isoformat()})
        cache = pd.concat([cache, new[new.region.notna()]], ignore_index=True).drop_duplicates("postcode", keep="last")
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache.sort_values("postcode").to_parquet(cache_path, index=False)
    region = norm.map(dict(zip(cache.postcode, cache.region)))
    source = pd.Series("ons", index=norm.index).where(region.notna())
    fb = region.isna()
    region = region.where(~fb, norm.map(area_region))
    source = source.where(~(fb & region.notna()), "area")
    return pd.DataFrame({"postcode": norm, "region": region.fillna("Unknown"), "region_source": source.fillna("none")})
