from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Tuple

import pandas as pd

from .utils import ensure_dir


@dataclass
class BronzeOutputs:
    holdings_raw: pd.DataFrame
    cash_raw: pd.DataFrame


def _read_sheet_as_df(xlsx_path: Path, sheet_name: str | None = None) -> pd.DataFrame:
    return pd.read_excel(xlsx_path, sheet_name=sheet_name or 0, header=None, engine="openpyxl")


def _find_row_idx(df: pd.DataFrame, text: str) -> int:
    mask = df.iloc[:, 0].astype(str).str.strip().str.lower() == text.strip().lower()
    idx = df.index[mask]
    if len(idx) == 0:
        raise ValueError(f"Section header '{text}' not found in first column.")
    return int(idx[0])


def _extract_block(df: pd.DataFrame, header_row_idx: int) -> pd.DataFrame:
    headers = df.iloc[header_row_idx].tolist()
    data = df.iloc[header_row_idx + 1:].copy()
    data.columns = headers
    # stop when first col becomes NaN/None
    first_col = data.columns[0]
    data = data[~data[first_col].isna()]
    # drop rows where first col is empty string
    data = data[data[first_col].astype(str).str.strip() != ""]
    return data.reset_index(drop=True)


def extract_bronze_tables(xlsx_path: Path, portfolio_id: str, as_of: date) -> BronzeOutputs:
    """
    Extracts two blocks:
      - Mercado de Capitales USA
      - Liquidez
    Returns raw DataFrames (minimal changes).
    """
    df = _read_sheet_as_df(xlsx_path)

    # Holdings
    h0 = _find_row_idx(df, "Mercado de Capitales USA")
    holdings = _extract_block(df, h0 + 1)
    holdings.insert(0, "as_of_date", as_of.isoformat())
    holdings.insert(1, "portfolio_id", portfolio_id)

    # Cash
    c0 = _find_row_idx(df, "Liquidez")
    cash = _extract_block(df, c0 + 1)
    cash.insert(0, "as_of_date", as_of.isoformat())
    cash.insert(1, "portfolio_id", portfolio_id)

    return BronzeOutputs(holdings_raw=holdings, cash_raw=cash)
