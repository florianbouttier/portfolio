from __future__ import annotations

from pathlib import Path

import polars as pl


def _align_frame_columns(left: pl.DataFrame, right: pl.DataFrame) -> tuple[pl.DataFrame, pl.DataFrame]:
    ordered_columns: list[str] = []
    schema: dict[str, pl.DataType] = {}

    for frame in (left, right):
        for name, dtype in frame.schema.items():
            if name not in schema:
                ordered_columns.append(name)
                schema[name] = dtype

    aligned: list[pl.DataFrame] = []
    for frame in (left, right):
        current = frame
        for name, dtype in schema.items():
            if name not in current.columns:
                current = current.with_columns(pl.lit(None, dtype=dtype).alias(name))
        aligned.append(current.select(ordered_columns))

    return aligned[0], aligned[1]


def upsert_parquet(
    path: Path,
    frame: pl.DataFrame,
    sort_cols: list[str],
    subset: list[str] | None = None,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        existing = pl.read_parquet(path)
        existing, frame = _align_frame_columns(existing, frame)
        merged = pl.concat([existing, frame], how="vertical_relaxed")
    else:
        merged = frame

    merged = merged.unique(subset=subset, keep="last", maintain_order=True)
    merged = merged.sort(sort_cols)
    merged.write_parquet(path)


def read_parquet_or_empty(path: Path, schema: dict[str, pl.DataType]) -> pl.DataFrame:
    if path.exists():
        return pl.read_parquet(path)
    return pl.DataFrame(schema=schema)
