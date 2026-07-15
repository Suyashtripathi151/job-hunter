"""
CSV export helpers for Applied Jobs, Logs, and Reports tabs.
"""

from __future__ import annotations

import csv
from datetime import datetime
from pathlib import Path
from typing import Iterable, Mapping

from config.config_manager import config
from utils.logger import get_logger

logger = get_logger(__name__)


def _timestamped_path(basename: str) -> Path:
    exports_dir: Path = config.resolve_path("app.exports_dir")
    exports_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    return exports_dir / f"{basename}_{stamp}.csv"

def export_rows_to_csv(
    rows: Iterable[Mapping],
    basename: str,
    fieldnames: list[str] | None = None,
) -> Path:
    """Writes an iterable of dict-like rows to a timestamped CSV file
    in the exports directory and returns the resulting path."""
    rows = list(rows)
    if not rows and not fieldnames:
        raise ValueError("Cannot export CSV with no rows and no fieldnames")

    columns = fieldnames or list(rows[0].keys())
    out_path = _timestamped_path(basename)

    with open(out_path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow(dict(row))

    logger.info("Exported %d rows to %s", len(rows), out_path)
    return out_path
