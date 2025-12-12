from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Optional

import pandas as pd

from .fx import FxResult
from .utils import ensure_dir, write_table


def read_cashflows(csv_path: Path) -> pd.DataFrame:
    if not csv_path.exists():
        # Empty template
        return pd.DataFrame(columns=["date", "type", "amount", "currency", "notes"])
    df = pd.read_csv(csv_path)
    # normalize
    df["date"] = pd.to_datetime(df["date"]).dt.date.astype(str)
    df["type"] = df["type"].astype(str).str.lower().str.strip()
    df["currency"] = df["currency"].astype(str).str.upper().str.strip()
    df["amount"] = pd.to_numeric(df["amount"], errors="coerce")
    if "notes" not in df.columns:
        df["notes"] = ""
    return df


def normalize_cashflows_to_usd(
    cashflows: pd.DataFrame,
    fx_usd_mxn: FxResult,
) -> pd.DataFrame:
    """
    Converts cashflows to USD.
    - If currency=USD: amount_usd = amount
    - If currency=MXN: amount_usd = amount / fx_rate(USD->MXN)
    """
    if cashflows.empty:
        return pd.DataFrame(columns=[
            "date","type","amount","currency","amount_usd","net_flow_usd","notes"
        ])

    rate = float(fx_usd_mxn.rate)
    df = cashflows.copy()

    def to_usd(row):
        ccy = row["currency"]
        amt = row["amount"]
        if pd.isna(amt):
            return None
        if ccy == "USD":
            return float(amt)
        if ccy == "MXN":
            return float(amt) / rate
        raise ValueError(f"Unsupported cashflow currency: {ccy}")

    df["amount_usd"] = df.apply(to_usd, axis=1)

    def net_flow(row):
        t = row["type"]
        a = row["amount_usd"]
        if a is None or pd.isna(a):
            return None
        if t == "deposit":
            return float(a)
        if t == "withdrawal" or t == "withdraw":
            return -float(a)
        raise ValueError(f"Unsupported cashflow type: {t} (use deposit|withdrawal)")

    df["net_flow_usd"] = df.apply(net_flow, axis=1)
    return df


def write_cashflows_silver(
    silver_root: Path,
    portfolio_id: str,
    df: pd.DataFrame,
    prefer_parquet: bool = True,
    also_write_csv: bool = True,
) -> None:
    out_dir = ensure_dir(silver_root / "silver" / portfolio_id / "cashflows")
    write_table(df, out_dir / "cashflows_usd", prefer_parquet=prefer_parquet, also_write_csv=also_write_csv)
