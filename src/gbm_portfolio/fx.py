from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Optional, Tuple

import pandas as pd
import requests

from .utils import ensure_dir, write_table


@dataclass
class FxResult:
    as_of_date_requested: date
    as_of_date_returned: date
    base: str
    quote: str
    rate: float
    provider: str
    fetched_at_utc: str


def fetch_fx_frankfurter(base_url: str, on_date: date, base: str, quote: str, timeout: int = 20) -> Tuple[date, float]:
    url = f"{base_url}/{on_date.isoformat()}"
    resp = requests.get(url, params={"base": base, "symbols": quote}, timeout=timeout)
    resp.raise_for_status()
    j = resp.json()
    returned_date = date.fromisoformat(j["date"])
    rate = float(j["rates"][quote])
    return returned_date, rate


def get_fx_rate(
    fx_dir: Path,
    on_date: date,
    base: str,
    quote: str,
    provider: str,
    base_url: str,
    manual_rate: Optional[float],
    prefer_parquet: bool = True,
    also_write_csv: bool = True,
) -> FxResult:
    """
    Returns base->quote (e.g. USD->MXN) for given date.
    Caches results in silver/fx_rates as a single table (append-only).
    """
    ensure_dir(fx_dir)

    # cache file
    cache_path_no_ext = fx_dir / "fx_rates"
    existing = None
    if cache_path_no_ext.with_suffix(".parquet").exists():
        try:
            existing = pd.read_parquet(cache_path_no_ext.with_suffix(".parquet"))
        except Exception:
            existing = None
    elif cache_path_no_ext.with_suffix(".csv").exists():
        existing = pd.read_csv(cache_path_no_ext.with_suffix(".csv"))

    if existing is not None and not existing.empty:
        mask = (
            (existing["as_of_date_requested"] == on_date.isoformat())
            & (existing["base"] == base)
            & (existing["quote"] == quote)
            & (existing["provider"] == provider)
        )
        if mask.any():
            row = existing[mask].iloc[-1].to_dict()
            return FxResult(
                as_of_date_requested=on_date,
                as_of_date_returned=date.fromisoformat(row["as_of_date_returned"]),
                base=row["base"],
                quote=row["quote"],
                rate=float(row["rate"]),
                provider=row["provider"],
                fetched_at_utc=row["fetched_at_utc"],
            )

    fetched_at = datetime.utcnow().isoformat(timespec="seconds") + "Z"

    if manual_rate is not None:
        returned_date = on_date
        rate = float(manual_rate)
    else:
        if provider.lower() != "frankfurter":
            raise ValueError(f"Unsupported FX provider: {provider}")
        returned_date, rate = fetch_fx_frankfurter(base_url, on_date, base=base, quote=quote)

    new_row = pd.DataFrame([{
        "as_of_date_requested": on_date.isoformat(),
        "as_of_date_returned": returned_date.isoformat(),
        "base": base,
        "quote": quote,
        "rate": rate,
        "provider": provider,
        "fetched_at_utc": fetched_at,
    }])

    if existing is not None and not existing.empty:
        out = pd.concat([existing, new_row], ignore_index=True)
    else:
        out = new_row

    write_table(out, cache_path_no_ext, prefer_parquet=prefer_parquet, also_write_csv=also_write_csv)

    return FxResult(
        as_of_date_requested=on_date,
        as_of_date_returned=returned_date,
        base=base,
        quote=quote,
        rate=rate,
        provider=provider,
        fetched_at_utc=fetched_at,
    )
