from __future__ import annotations

from pathlib import Path

import polars as pl


def upsert_parquet(path: Path, frame: pl.DataFrame, sort_cols: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        existing = pl.read_parquet(path)
        merged = pl.concat([existing, frame], how="vertical_relaxed")
        merged = merged.unique(maintain_order=False)
    else:
        merged = frame

    merged = merged.sort(sort_cols)
    merged.write_parquet(path)


def read_parquet_or_empty(path: Path, schema: dict[str, pl.DataType]) -> pl.DataFrame:
    if path.exists():
        return pl.read_parquet(path)
    return pl.DataFrame(schema=schema)
