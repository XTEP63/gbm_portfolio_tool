from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import pandas as pd

from .utils import ensure_dir, write_table


def _list_processed_dates(silver_root: Path, portfolio_id: str) -> List[date]:
    p = silver_root / "silver" / portfolio_id
    if not p.exists():
        return []
    dates = []
    for d in p.iterdir():
        if d.is_dir() and d.name.startswith("as_of="):
            try:
                dates.append(date.fromisoformat(d.name.split("=", 1)[1]))
            except Exception:
                pass
    return sorted(dates)


def _read_positions_for_date(silver_root: Path, portfolio_id: str, as_of: date) -> Optional[pd.DataFrame]:
    base = silver_root / "silver" / portfolio_id / f"as_of={as_of.isoformat()}" / "positions"
    if base.with_suffix(".parquet").exists():
        return pd.read_parquet(base.with_suffix(".parquet"))
    if base.with_suffix(".csv").exists():
        return pd.read_csv(base.with_suffix(".csv"))
    return None


def _read_cash_usd_for_date(silver_root: Path, portfolio_id: str, as_of: date) -> float:
    base = silver_root / "silver" / portfolio_id / f"as_of={as_of.isoformat()}" / "cash"
    if base.with_suffix(".parquet").exists():
        df = pd.read_parquet(base.with_suffix(".parquet"))
    else:
        df = pd.read_csv(base.with_suffix(".csv"))
    if df.empty:
        return 0.0
    return float(df["cash_usd"].iloc[0])


def _read_cashflows_usd(silver_root: Path, portfolio_id: str) -> pd.DataFrame:
    base = silver_root / "silver" / portfolio_id / "cashflows" / "cashflows_usd"
    if base.with_suffix(".parquet").exists():
        return pd.read_parquet(base.with_suffix(".parquet"))
    if base.with_suffix(".csv").exists():
        return pd.read_csv(base.with_suffix(".csv"))
    return pd.DataFrame(columns=["date","net_flow_usd"])


def _upsert(df_existing: Optional[pd.DataFrame], df_new: pd.DataFrame, key_cols: List[str]) -> pd.DataFrame:
    if df_existing is None or df_existing.empty:
        return df_new.copy()
    out = df_existing.copy()
    # drop existing keys present in new
    k = df_new[key_cols].astype(str).agg("|".join, axis=1)
    out_k = out[key_cols].astype(str).agg("|".join, axis=1)
    out = out[~out_k.isin(set(k))]
    return pd.concat([out, df_new], ignore_index=True)


@dataclass
class GoldOutputs:
    daily_summary: pd.DataFrame
    allocation: pd.DataFrame
    positions_enriched: pd.DataFrame
    movers: pd.DataFrame
    warnings: pd.DataFrame


def build_gold_tables(
    data_root: Path,
    portfolio_id: str,
    as_of: date,
    positions_today: pd.DataFrame,
    fx_usd_mxn_rate: float,
    cashflows_usd: pd.DataFrame,
    sandbox_tickers: List[str],
    sandbox_min: float,
    sandbox_max: float,
) -> GoldOutputs:
    # previous date
    processed = _list_processed_dates(data_root, portfolio_id)
    prev_dates = [d for d in processed if d < as_of]
    prev = prev_dates[-1] if prev_dates else None

    total_value_usd = float(pd.to_numeric(positions_today["market_value_usd"], errors="coerce").fillna(0).sum())
    cash_usd = float(positions_today.loc[positions_today["asset_type"] == "cash", "market_value_usd"].fillna(0).sum())
    equity_usd = total_value_usd - cash_usd

    total_value_prev = None
    if prev is not None:
        pos_prev = _read_positions_for_date(data_root, portfolio_id, prev)
        if pos_prev is not None and not pos_prev.empty:
            total_value_prev = float(pd.to_numeric(pos_prev["market_value_usd"], errors="coerce").fillna(0).sum())

    # cashflows
    cashflows_usd = cashflows_usd.copy()
    cashflows_usd["date"] = pd.to_datetime(cashflows_usd["date"]).dt.date.astype(str) if not cashflows_usd.empty else cashflows_usd.get("date", [])
    net_flow_today = 0.0
    contributed = 0.0
    if not cashflows_usd.empty and "net_flow_usd" in cashflows_usd.columns:
        net_flow_today = float(pd.to_numeric(cashflows_usd.loc[cashflows_usd["date"] == as_of.isoformat(), "net_flow_usd"], errors="coerce").fillna(0).sum())
        contributed = float(pd.to_numeric(cashflows_usd.loc[cashflows_usd["date"] <= as_of.isoformat(), "net_flow_usd"], errors="coerce").fillna(0).sum())

    total_pnl_to_date = total_value_usd - contributed

    daily_pnl = None
    daily_return = None
    if total_value_prev is not None and total_value_prev != 0:
        daily_pnl = total_value_usd - total_value_prev - net_flow_today
        daily_return = daily_pnl / total_value_prev

    # allocation weights recompute from value
    alloc = positions_today[positions_today["asset_type"] != "cash"][["as_of_date","portfolio_id","ticker","market_value_usd"]].copy()
    alloc["market_value_usd"] = pd.to_numeric(alloc["market_value_usd"], errors="coerce").fillna(0.0)
    alloc["weight_calc"] = alloc["market_value_usd"] / total_value_usd if total_value_usd else 0.0
    alloc = alloc.sort_values("market_value_usd", ascending=False).reset_index(drop=True)

    # sandbox checks
    sandbox = alloc[alloc["ticker"].isin([t.upper() for t in sandbox_tickers])].copy()
    sandbox_weight = float(sandbox["weight_calc"].sum()) if not sandbox.empty else 0.0

    warnings = []
    if sandbox_weight < sandbox_min:
        warnings.append({"level":"warn","code":"SANDBOX_UNDERWEIGHT","message":f"Sandbox weight {sandbox_weight:.2%} below min {sandbox_min:.2%}."})
    if sandbox_weight > sandbox_max:
        warnings.append({"level":"warn","code":"SANDBOX_OVERWEIGHT","message":f"Sandbox weight {sandbox_weight:.2%} above max {sandbox_max:.2%}."})

    # positions enriched (merge allocation)
    pe = positions_today.copy()
    pe["market_value_usd"] = pd.to_numeric(pe["market_value_usd"], errors="coerce")
    pe = pe.merge(alloc[["ticker","weight_calc"]], on="ticker", how="left")
    pe.loc[pe["asset_type"] == "cash", "weight_calc"] = pe.loc[pe["asset_type"] == "cash", "market_value_usd"] / total_value_usd if total_value_usd else 0.0

    # movers: use var_day_pct if present; else use delta vs prev
    movers = pe[pe["asset_type"] != "cash"][["ticker","market_value_usd","var_day_pct"]].copy()
    movers["var_day_pct"] = pd.to_numeric(movers["var_day_pct"], errors="coerce")
    movers = movers.sort_values("var_day_pct", ascending=False).reset_index(drop=True)
    movers = movers.head(10)

    # summary
    summary = pd.DataFrame([{
        "as_of_date": as_of.isoformat(),
        "portfolio_id": portfolio_id,
        "total_value_usd": total_value_usd,
        "equity_value_usd": equity_usd,
        "cash_usd": cash_usd,
        "net_flow_usd": net_flow_today,
        "contributed_capital_usd": contributed,
        "total_pnl_to_date_usd": total_pnl_to_date,
        "daily_pnl_usd": daily_pnl,
        "daily_return": daily_return,
        "usd_mxn_rate": fx_usd_mxn_rate,
        "total_value_mxn": total_value_usd * fx_usd_mxn_rate,
        "daily_pnl_mxn": (daily_pnl * fx_usd_mxn_rate) if daily_pnl is not None else None,
        "total_pnl_to_date_mxn": total_pnl_to_date * fx_usd_mxn_rate,
        "sandbox_weight": sandbox_weight,
    }])

    warnings_df = pd.DataFrame(warnings) if warnings else pd.DataFrame(columns=["level","code","message"])

    return GoldOutputs(
        daily_summary=summary,
        allocation=alloc,
        positions_enriched=pe,
        movers=movers,
        warnings=warnings_df,
    )


def write_gold_tables(
    data_root: Path,
    portfolio_id: str,
    as_of: date,
    gold: GoldOutputs,
    prefer_parquet: bool = True,
    also_write_csv: bool = True,
) -> Dict:
    day_dir = ensure_dir(data_root / "gold" / portfolio_id / f"as_of={as_of.isoformat()}")
    written = {}
    written["daily_summary"] = write_table(gold.daily_summary, day_dir / "daily_summary", prefer_parquet, also_write_csv)
    written["allocation"] = write_table(gold.allocation, day_dir / "allocation", prefer_parquet, also_write_csv)
    written["positions"] = write_table(gold.positions_enriched, day_dir / "positions_enriched", prefer_parquet, also_write_csv)
    written["movers"] = write_table(gold.movers, day_dir / "top_movers", prefer_parquet, also_write_csv)
    written["warnings"] = write_table(gold.warnings, day_dir / "warnings", prefer_parquet, also_write_csv)

    # Append/upsert "fact" tables for BI
    fact_dir = ensure_dir(data_root / "gold" / portfolio_id / "_facts")
    # daily_summary_fact
    ds_path = fact_dir / "daily_summary"
    ds_existing = None
    if ds_path.with_suffix(".parquet").exists():
        try:
            ds_existing = pd.read_parquet(ds_path.with_suffix(".parquet"))
        except Exception:
            ds_existing = None
    elif ds_path.with_suffix(".csv").exists():
        ds_existing = pd.read_csv(ds_path.with_suffix(".csv"))
    ds_out = _upsert(ds_existing, gold.daily_summary, ["as_of_date","portfolio_id"])
    write_table(ds_out, ds_path, prefer_parquet, also_write_csv)

    alloc_path = fact_dir / "allocation"
    alloc_existing = None
    if alloc_path.with_suffix(".parquet").exists():
        try:
            alloc_existing = pd.read_parquet(alloc_path.with_suffix(".parquet"))
        except Exception:
            alloc_existing = None
    elif alloc_path.with_suffix(".csv").exists():
        alloc_existing = pd.read_csv(alloc_path.with_suffix(".csv"))
    alloc_out = _upsert(alloc_existing, gold.allocation.assign(as_of_date=as_of.isoformat()), ["as_of_date","portfolio_id","ticker"])
    write_table(alloc_out, alloc_path, prefer_parquet, also_write_csv)

    return written
