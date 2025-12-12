from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any, Dict, Optional

import pandas as pd
from jinja2 import Environment, FileSystemLoader, select_autoescape

from .utils import ensure_dir


def _fmt_money(x: Any, digits: int = 2) -> str:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "—"
    try:
        return f"${float(x):,.{digits}f}"
    except Exception:
        return "—"


def _fmt_qty(x: Any) -> str:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "—"
    try:
        return f"{float(x):,.6f}".rstrip("0").rstrip(".")
    except Exception:
        return "—"


def _fmt_pct(x: Any, digits: int = 2) -> str:
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "—"
    try:
        return f"{float(x)*100:.{digits}f}%"
    except Exception:
        return "—"


def render_report_html(
    templates_dir: Path,
    out_dir: Path,
    portfolio_id: str,
    as_of: date,
    gold_summary: pd.DataFrame,
    allocation: pd.DataFrame,
    positions: pd.DataFrame,
    movers: pd.DataFrame,
    warnings: pd.DataFrame,
    sandbox_min: float,
    sandbox_max: float,
) -> Path:
    ensure_dir(out_dir)
    env = Environment(
        loader=FileSystemLoader(str(templates_dir)),
        autoescape=select_autoescape(["html", "xml"]),
    )
    tpl = env.get_template("report.html.j2")

    s = gold_summary.iloc[0].to_dict()

    alloc_rows = []
    for _, r in allocation.head(10).iterrows():
        alloc_rows.append({
            "ticker": r["ticker"],
            "market_value_usd_fmt": _fmt_money(r["market_value_usd"]),
            "weight_fmt": _fmt_pct(r["weight_calc"]),
        })

    pos_rows = []
    pos_sorted = positions.sort_values("market_value_usd", ascending=False)
    for _, r in pos_sorted.iterrows():
        pos_rows.append({
            "ticker": r["ticker"],
            "quantity_fmt": _fmt_qty(r.get("quantity")),
            "avg_cost_fmt": _fmt_money(r.get("avg_cost")),
            "price_fmt": _fmt_money(r.get("price")),
            "market_value_usd_fmt": _fmt_money(r.get("market_value_usd")),
            "weight_calc_fmt": _fmt_pct(r.get("weight_calc")),
            "unrealized_pnl": r.get("unrealized_pnl"),
            "unrealized_pnl_fmt": _fmt_money(r.get("unrealized_pnl")),
            "var_day_pct": r.get("var_day_pct"),
            "var_day_pct_fmt": _fmt_pct(r.get("var_day_pct")),
        })

    mover_rows = []
    for _, r in movers.iterrows():
        mover_rows.append({
            "ticker": r["ticker"],
            "var_day_pct": r.get("var_day_pct"),
            "var_day_pct_fmt": _fmt_pct(r.get("var_day_pct")),
            "market_value_usd_fmt": _fmt_money(r.get("market_value_usd")),
        })

    warn_rows = []
    if warnings is not None and not warnings.empty:
        for _, r in warnings.iterrows():
            warn_rows.append({"message": r.get("message", "")})

    html = tpl.render(
        portfolio_id=portfolio_id,
        as_of_date=as_of.isoformat(),
        usd_mxn_rate_fmt=f"{float(s.get('usd_mxn_rate', 0)):.4f}",
        total_value_usd_fmt=_fmt_money(s.get("total_value_usd")),
        total_value_mxn_fmt=f"MXN {float(s.get('total_value_mxn', 0)):,.2f}" if s.get("total_value_mxn") is not None else "—",
        cash_usd_fmt=_fmt_money(s.get("cash_usd")),
        equity_usd_fmt=_fmt_money(s.get("equity_value_usd")),
        daily_pnl_usd=s.get("daily_pnl_usd"),
        daily_pnl_usd_fmt=_fmt_money(s.get("daily_pnl_usd")),
        daily_return_fmt=_fmt_pct(s.get("daily_return")),
        total_pnl_to_date_usd=s.get("total_pnl_to_date_usd"),
        total_pnl_to_date_usd_fmt=_fmt_money(s.get("total_pnl_to_date_usd")),
        contributed_usd_fmt=_fmt_money(s.get("contributed_capital_usd")),
        sandbox_weight_fmt=_fmt_pct(s.get("sandbox_weight")),
        sandbox_min_fmt=_fmt_pct(sandbox_min),
        sandbox_max_fmt=_fmt_pct(sandbox_max),
        warnings=warn_rows,
        allocation=alloc_rows,
        positions=pos_rows,
        movers=mover_rows,
    )

    out_path = out_dir / f"report_{portfolio_id}_{as_of.isoformat()}.html"
    out_path.write_text(html, encoding="utf-8")
    return out_path
