from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml


@dataclass
class OutputConfig:
    prefer_parquet: bool = True
    also_write_csv: bool = True


@dataclass
class FxConfig:
    provider: str = "frankfurter"
    base_url: str = "https://api.frankfurter.dev/v1"
    from_ccy: str = "USD"
    to_ccy: str = "MXN"
    manual_rate: Optional[float] = None


@dataclass
class AppConfig:
    portfolio_id: str
    base_currency: str
    report_currency: str
    dropzone_dir: Path
    data_dir: Path
    templates_dir: Path
    inputs_dir: Path
    filename_date_regex: str
    ticker_groups: Dict[str, List[str]]
    sandbox_weight_min: float
    sandbox_weight_max: float
    focus_tickers: List[str]
    fx: FxConfig
    output: OutputConfig


def load_config(path: str | Path) -> AppConfig:
    p = Path(path)
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))

    fx_raw = raw.get("fx", {}) or {}
    fx = FxConfig(
        provider=str(fx_raw.get("provider", "frankfurter")),
        base_url=str(fx_raw.get("base_url", "https://api.frankfurter.dev/v1")),
        from_ccy=str(fx_raw.get("from", "USD")),
        to_ccy=str(fx_raw.get("to", "MXN")),
        manual_rate=fx_raw.get("manual_rate", None),
    )

    out_raw = raw.get("output", {}) or {}
    out = OutputConfig(
        prefer_parquet=bool(out_raw.get("prefer_parquet", True)),
        also_write_csv=bool(out_raw.get("also_write_csv", True)),
    )

    return AppConfig(
        portfolio_id=str(raw.get("portfolio_id", "gbm_usa")),
        base_currency=str(raw.get("base_currency", "USD")),
        report_currency=str(raw.get("report_currency", "USD")),
        dropzone_dir=Path(raw.get("dropzone_dir", "./dropzone")),
        data_dir=Path(raw.get("data_dir", "./data")),
        templates_dir=Path(raw.get("templates_dir", "./templates")),
        inputs_dir=Path(raw.get("inputs_dir", "./inputs")),
        filename_date_regex=str(raw.get("filename_date_regex", r"GBM_(\d{4})_(\d{2})_(\d{2})")),
        ticker_groups=dict(raw.get("ticker_groups", {}) or {}),
        sandbox_weight_min=float(raw.get("sandbox_weight_min", 0.05)),
        sandbox_weight_max=float(raw.get("sandbox_weight_max", 0.10)),
        focus_tickers=list(raw.get("focus_tickers", []) or []),
        fx=fx,
        output=out,
    )
