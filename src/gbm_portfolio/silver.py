from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, Tuple

import pandas as pd

from .utils import ensure_dir, parse_money, parse_percent, safe_float, write_table


def _norm_col(c: str) -> str:
    return (
        str(c)
        .strip()
        .lower()
        .replace(" ", "_")
        .replace("/", "_")
        .replace(".", "")
        .replace("%", "pct")
        .replace("__", "_")
    )


def _rename_columns(df: pd.DataFrame) -> pd.DataFrame:
    mapping = {}
    for c in df.columns:
        nc = _norm_col(c)
        mapping[c] = nc

    df2 = df.rename(columns=mapping)

    # Common variants we expect
    # emisora_fondo -> ticker
    if "emisora_fondo" in df2.columns:
        df2 = df2.rename(columns={"emisora_fondo": "ticker"})
    # titulos -> quantity
    if "títulos" in df2.columns:
        df2 = df2.rename(columns={"títulos": "quantity"})
    if "titulos" in df2.columns:
        df2 = df2.rename(columns={"titulos": "quantity"})
    return df2


@dataclass
class SilverOutputs:
    positions: pd.DataFrame
    holdings: pd.DataFrame
    cash: pd.DataFrame


def build_silver_tables(bronze_holdings: pd.DataFrame, bronze_cash: pd.DataFrame) -> SilverOutputs:
    h = _rename_columns(bronze_holdings.copy())
    c = _rename_columns(bronze_cash.copy())

    # Normalize base columns
    h["ticker"] = h["ticker"].astype(str).str.strip().str.upper()
    h["quantity"] = h.get("quantity").apply(safe_float)

    # Parse numeric fields
    col_map_money = {
        "costo_promedio": "avg_cost",
        "precio_mercado": "price",
        "valor_mercado": "market_value",
        "imp_x_cto": "implied_cost_basis",
    }
    for src, dst in col_map_money.items():
        if src in h.columns:
            h[dst] = h[src].apply(parse_money)
        else:
            h[dst] = None

    # percents
    if "pct_var_hist" in h.columns:
        h["var_hist_pct"] = h["pct_var_hist"].apply(parse_percent)
    elif "pct_var_hist_" in h.columns:
        h["var_hist_pct"] = h["pct_var_hist_"].apply(parse_percent)
    else:
        # try to find something that matches var hist
        candidates = [col for col in h.columns if "var" in col and "hist" in col]
        h["var_hist_pct"] = h[candidates[0]].apply(parse_percent) if candidates else None

    candidates = [col for col in h.columns if "var" in col and ("dia" in col or "day" in col)]
    h["var_day_pct"] = h[candidates[0]].apply(parse_percent) if candidates else None

    candidates = [col for col in h.columns if "cartera" in col or "pct_cartera" in col]
    h["weight"] = h[candidates[0]].apply(parse_percent) if candidates else None

    # Derived
    h["calc_cost_basis"] = h["quantity"] * h["avg_cost"]
    h["cost_basis"] = h["implied_cost_basis"].fillna(h["calc_cost_basis"])
    h["unrealized_pnl"] = h["market_value"] - h["cost_basis"]
    h["unrealized_pnl_pct"] = h.apply(
        lambda r: (r["unrealized_pnl"] / r["cost_basis"]) if r["cost_basis"] and r["cost_basis"] != 0 else None,
        axis=1,
    )

    # Canonical columns
    holdings = h[[
        "as_of_date","portfolio_id","ticker","quantity","avg_cost","price",
        "market_value","cost_basis","unrealized_pnl","unrealized_pnl_pct","weight",
        "var_day_pct","var_hist_pct"
    ]].copy()
    holdings["asset_type"] = "equity"

    # Cash table
    c["ticker"] = c.get("ticker", c.iloc[:, 2]).astype(str).str.strip().str.upper()
    # value_mercado is the cash value in USD in your export
    cash_value = None
    for cand in ["valor_mercado", "valor_mercado_", "market_value"]:
        if cand in c.columns:
            cash_value = c[cand].apply(parse_money)
            break
    if cash_value is None:
        # try any column containing 'valor'
        cand = [x for x in c.columns if "valor" in x]
        cash_value = c[cand[0]].apply(parse_money) if cand else None

    cash = pd.DataFrame({
        "as_of_date": c["as_of_date"].astype(str),
        "portfolio_id": c["portfolio_id"].astype(str),
        "cash_usd": cash_value,
    })
    cash["asset_type"] = "cash"
    cash["ticker"] = "CASH"

    # Combined positions (cash as row)
    positions = pd.concat([
        holdings.assign(market_value_usd=holdings["market_value"]),
        cash.rename(columns={"cash_usd": "market_value_usd"}).assign(
            quantity=None, avg_cost=None, price=None, cost_basis=None,
            unrealized_pnl=None, unrealized_pnl_pct=None, weight=None,
            var_day_pct=None, var_hist_pct=None
        )[["as_of_date","portfolio_id","ticker","asset_type","quantity","avg_cost","price",
           "market_value_usd","cost_basis","unrealized_pnl","unrealized_pnl_pct","weight","var_day_pct","var_hist_pct"]]
    ], ignore_index=True)

    return SilverOutputs(positions=positions, holdings=holdings, cash=cash)


def write_silver_tables(
    data_root: Path,
    portfolio_id: str,
    as_of: date,
    outputs: SilverOutputs,
    prefer_parquet: bool = True,
    also_write_csv: bool = True,
) -> Dict:
    out_dir = ensure_dir(data_root / "silver" / portfolio_id / f"as_of={as_of.isoformat()}")
    written = {}
    written["holdings"] = write_table(outputs.holdings, out_dir / "holdings", prefer_parquet, also_write_csv)
    written["cash"] = write_table(outputs.cash, out_dir / "cash", prefer_parquet, also_write_csv)
    written["positions"] = write_table(outputs.positions, out_dir / "positions", prefer_parquet, also_write_csv)
    return written
