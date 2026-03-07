from __future__ import annotations

from datetime import date

import polars as pl

from app.core.config import settings


PRICE_SCHEMA = {
    "date": pl.Date,
    "symbol": pl.Utf8,
    "close": pl.Float64,
    "currency": pl.Utf8,
}


def load_prices() -> pl.DataFrame:
    if not settings.prices_path.exists():
        return pl.DataFrame(schema=PRICE_SCHEMA)

    prices = pl.read_csv(settings.prices_path, try_parse_dates=True)
    required = {"date", "symbol", "close"}
    missing = required.difference(set(prices.columns))
    if missing:
        raise ValueError(f"Missing required price columns: {sorted(missing)}")

    if "currency" not in prices.columns:
        prices = prices.with_columns(pl.lit("USD").alias("currency"))

    return (
        prices.lazy()
        .with_columns(
            pl.col("date").cast(pl.Date),
            pl.col("symbol").cast(pl.Utf8).str.to_uppercase(),
            pl.col("close").cast(pl.Float64),
            pl.col("currency").cast(pl.Utf8),
        )
        .sort(["symbol", "date"])
        .collect()
    )


def slice_prices(prices: pl.DataFrame, start: date, end: date, symbols: list[str] | None = None) -> pl.DataFrame:
    q = prices.lazy().filter((pl.col("date") >= pl.lit(start)) & (pl.col("date") <= pl.lit(end)))
    if symbols:
        q = q.filter(pl.col("symbol").is_in(symbols))
    return q.collect()
