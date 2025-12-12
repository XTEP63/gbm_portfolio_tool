from __future__ import annotations

import hashlib
import re
from datetime import date
from pathlib import Path
from typing import Any, Optional

import pandas as pd

_MONEY_RE = re.compile(r"^\s*([+-])?\s*\$?\s*([0-9,]*\.?[0-9]+)\s*$")
_PCT_RE = re.compile(r"^\s*([+-])?\s*([0-9,]*\.?[0-9]+)\s*%?\s*$")


def ensure_dir(path: str | Path) -> Path:
    p = Path(path)
    p.mkdir(parents=True, exist_ok=True)
    return p


def md5_file(path: str | Path, chunk_size: int = 1024 * 1024) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk_size)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def parse_money(val: Any) -> Optional[float]:
    """
    Parses values like '$12.79', '-$0.600', '12.79', None, '-' into float.
    Returns None when not parseable.
    """
    if val is None:
        return None
    if isinstance(val, (int, float)) and not pd.isna(val):
        return float(val)
    s = str(val).strip()
    if s in {"", "-", "—", "None", "nan"}:
        return None
    m = _MONEY_RE.match(s.replace(" ", ""))
    if not m:
        return None
    sign = -1.0 if (m.group(1) == "-") else 1.0
    num = float(m.group(2).replace(",", ""))
    return sign * num


def parse_percent(val: Any, as_fraction: bool = True) -> Optional[float]:
    """
    Parses '9.74%' -> 0.0974 if as_fraction else 9.74
    """
    if val is None:
        return None
    if isinstance(val, (int, float)) and not pd.isna(val):
        v = float(val)
        # If already a fraction (<=1), keep as-is
        if as_fraction:
            return v / 100.0 if v > 1 else v
        return v
    s = str(val).strip()
    if s in {"", "-", "—", "None", "nan"}:
        return None
    m = _PCT_RE.match(s.replace(" ", ""))
    if not m:
        return None
    sign = -1.0 if (m.group(1) == "-") else 1.0
    num = float(m.group(2).replace(",", ""))
    v = sign * num
    return v / 100.0 if as_fraction else v


def safe_float(val: Any) -> Optional[float]:
    if val is None:
        return None
    if isinstance(val, (int, float)) and not pd.isna(val):
        return float(val)
    s = str(val).strip()
    if s in {"", "-", "—", "None", "nan"}:
        return None
    try:
        return float(s.replace(",", ""))
    except Exception:
        return None


def infer_as_of_date_from_filename(filename: str, regex: str) -> date:
    m = re.search(regex, filename)
    if not m:
        raise ValueError(f"Cannot parse date from filename '{filename}' using regex '{regex}'")
    y, mo, d = map(int, m.groups())
    return date(y, mo, d)


def write_table(
    df: pd.DataFrame,
    out_path_no_ext: Path,
    prefer_parquet: bool = True,
    also_write_csv: bool = True,
) -> dict:
    """
    Writes df as parquet (preferred) and/or csv.
    Returns dict with written file paths.
    """
    written = {}
    if prefer_parquet:
        try:
            p = out_path_no_ext.with_suffix(".parquet")
            df.to_parquet(p, index=False)
            written["parquet"] = str(p)
        except Exception as e:
            written["parquet_error"] = str(e)
    if also_write_csv:
        c = out_path_no_ext.with_suffix(".csv")
        df.to_csv(c, index=False, encoding="utf-8")
        written["csv"] = str(c)
    return written
