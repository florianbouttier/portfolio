from __future__ import annotations

from pathlib import Path

import polars as pl

from app.core.config import settings
from app.services.ingest import normalize_transactions


if __name__ == "__main__":
    sample_path = settings.data_dir / "fixtures" / "sample_transactions.csv"
    if not sample_path.exists():
        raise SystemExit(f"Missing sample fixture: {sample_path}")

    raw = pl.read_csv(sample_path, try_parse_dates=True)
    normalized = normalize_transactions(raw)
    settings.parquet_dir.mkdir(parents=True, exist_ok=True)
    normalized.write_parquet(settings.transactions_parquet)
    print(f"Wrote {normalized.height} normalized rows to {settings.transactions_parquet}")
