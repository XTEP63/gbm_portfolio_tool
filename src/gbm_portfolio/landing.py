from __future__ import annotations

import json
import shutil
from datetime import datetime, date
from pathlib import Path
from typing import Dict

from .utils import ensure_dir, md5_file


def ingest_to_landing(
    src_file: Path,
    landing_root: Path,
    portfolio_id: str,
    as_of: date,
) -> Dict:
    """
    Copies the raw XLSX into landing:
      data/landing/<portfolio_id>/as_of=YYYY-MM-DD/<original_filename>
    Writes a manifest.json next to it.
    """
    dest_dir = ensure_dir(landing_root / "landing" / portfolio_id / f"as_of={as_of.isoformat()}")
    dest_file = dest_dir / src_file.name
    shutil.copy2(src_file, dest_file)

    manifest = {
        "portfolio_id": portfolio_id,
        "as_of_date": as_of.isoformat(),
        "ingested_at_utc": datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "source_filename": src_file.name,
        "landing_path": str(dest_file),
        "md5": md5_file(dest_file),
    }
    (dest_dir / "manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest
