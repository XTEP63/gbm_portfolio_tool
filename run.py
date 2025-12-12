from __future__ import annotations

import argparse
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from src.gbm_portfolio.config import load_config
from src.gbm_portfolio.landing import ingest_to_landing
from src.gbm_portfolio.bronze import extract_bronze_tables
from src.gbm_portfolio.silver import build_silver_tables, write_silver_tables
from src.gbm_portfolio.fx import get_fx_rate
from src.gbm_portfolio.cashflows import read_cashflows, normalize_cashflows_to_usd, write_cashflows_silver
from src.gbm_portfolio.gold import build_gold_tables, write_gold_tables
from src.gbm_portfolio.report import render_report_html
from src.gbm_portfolio.utils import ensure_dir, infer_as_of_date_from_filename, write_table


def pick_input_file(dropzone: Path, date_regex: str) -> Path:
    files = sorted([p for p in dropzone.glob("*.xlsx") if p.is_file()], key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise FileNotFoundError(f"No .xlsx files found in dropzone: {dropzone.resolve()}")
    # Prefer ones matching date regex
    for f in files:
        try:
            infer_as_of_date_from_filename(f.name, date_regex)
            return f
        except Exception:
            continue
    return files[0]


def main():
    ap = argparse.ArgumentParser(description="GBM Portfolio USA Tracker")
    ap.add_argument("--config", default="config.yml", help="Path to config.yml")
    ap.add_argument("--file", default=None, help="Optional: path to XLSX file (otherwise picks latest in dropzone)")
    ap.add_argument("--asof", default=None, help="Optional: override as_of_date (YYYY-MM-DD). Default: infer from filename.")
    ap.add_argument("--force", action="store_true", help="Reprocess even if outputs exist for date.")
    args = ap.parse_args()

    cfg = load_config(args.config)

    dropzone = cfg.dropzone_dir
    data_root = cfg.data_dir
    templates_dir = cfg.templates_dir
    inputs_dir = cfg.inputs_dir

    ensure_dir(dropzone)
    ensure_dir(data_root)

    src_file = Path(args.file) if args.file else pick_input_file(dropzone, cfg.filename_date_regex)
    if not src_file.exists():
        raise FileNotFoundError(f"Input file not found: {src_file}")

    if args.asof:
        as_of = date.fromisoformat(args.asof)
    else:
        as_of = infer_as_of_date_from_filename(src_file.name, cfg.filename_date_regex)

    # Skip if already processed
    silver_day_dir = data_root / "silver" / cfg.portfolio_id / f"as_of={as_of.isoformat()}"
    if silver_day_dir.exists() and not args.force:
        print(f"[SKIP] Already processed as_of={as_of.isoformat()} (use --force to re-run).")
        return 0

    print(f"[INFO] Processing: {src_file.name} as_of={as_of.isoformat()}")

    # Landing
    ingest_to_landing(src_file, data_root, cfg.portfolio_id, as_of)
    print("[OK] Landing")

    # Bronze
    bronze = extract_bronze_tables(src_file, cfg.portfolio_id, as_of)
    bronze_dir = ensure_dir(data_root / "bronze" / cfg.portfolio_id / f"as_of={as_of.isoformat()}")
    write_table(bronze.holdings_raw, bronze_dir / "holdings_raw", cfg.output.prefer_parquet, cfg.output.also_write_csv)
    write_table(bronze.cash_raw, bronze_dir / "cash_raw", cfg.output.prefer_parquet, cfg.output.also_write_csv)
    print("[OK] Bronze")

    # FX
    fx = get_fx_rate(
        fx_dir=data_root / "silver" / cfg.portfolio_id / "fx_rates",
        on_date=as_of,
        base=cfg.fx.from_ccy,
        quote=cfg.fx.to_ccy,
        provider=cfg.fx.provider,
        base_url=cfg.fx.base_url,
        manual_rate=cfg.fx.manual_rate,
        prefer_parquet=cfg.output.prefer_parquet,
        also_write_csv=cfg.output.also_write_csv,
    )
    print(f"[OK] FX {fx.base}->{fx.quote} rate={fx.rate:.4f} (date returned {fx.as_of_date_returned.isoformat()})")

    # Silver
    silver_out = build_silver_tables(bronze.holdings_raw, bronze.cash_raw)
    write_silver_tables(data_root, cfg.portfolio_id, as_of, silver_out, cfg.output.prefer_parquet, cfg.output.also_write_csv)
    print("[OK] Silver")

    # Cashflows to silver
    cashflows = read_cashflows(inputs_dir / "cashflows.csv")
    cashflows_usd = normalize_cashflows_to_usd(cashflows, fx)
    write_cashflows_silver(data_root, cfg.portfolio_id, cashflows_usd, cfg.output.prefer_parquet, cfg.output.also_write_csv)
    print("[OK] Cashflows")

    # Gold
    gold = build_gold_tables(
        data_root=data_root,
        portfolio_id=cfg.portfolio_id,
        as_of=as_of,
        positions_today=silver_out.positions,
        fx_usd_mxn_rate=fx.rate,
        cashflows_usd=cashflows_usd,
        sandbox_tickers=cfg.ticker_groups.get("sandbox", []),
        sandbox_min=cfg.sandbox_weight_min,
        sandbox_max=cfg.sandbox_weight_max,
    )
    write_gold_tables(data_root, cfg.portfolio_id, as_of, gold, cfg.output.prefer_parquet, cfg.output.also_write_csv)
    print("[OK] Gold")

    # Report
    report_dir = ensure_dir(data_root / "reports" / cfg.portfolio_id)
    report_path = render_report_html(
        templates_dir=templates_dir,
        out_dir=report_dir,
        portfolio_id=cfg.portfolio_id,
        as_of=as_of,
        gold_summary=gold.daily_summary,
        allocation=gold.allocation,
        positions=gold.positions_enriched,
        movers=gold.movers,
        warnings=gold.warnings,
        sandbox_min=cfg.sandbox_weight_min,
        sandbox_max=cfg.sandbox_weight_max,
    )
    print(f"[OK] Report: {report_path.resolve()}")

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as e:
        print(f"[ERROR] {e}")
        raise
