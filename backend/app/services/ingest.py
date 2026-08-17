from __future__ import annotations

from io import BytesIO

import polars as pl

from app.core.config import settings
from app.services.storage import upsert_parquet


TRANSACTION_SCHEMA = {
    "date": pl.Date,
    "account": pl.Utf8,
    "symbol": pl.Utf8,
    "action": pl.Utf8,
    "quantity": pl.Float64,
    "price": pl.Float64,
    "currency": pl.Utf8,
    "fees": pl.Float64,
    "fx_rate": pl.Float64,
    "amount": pl.Float64,
    "quantity_delta": pl.Float64,
    "is_external_flow": pl.Boolean,
    "external_flow": pl.Float64,
    "internal_flow": pl.Float64,
    "source": pl.Utf8,
    "source_id": pl.Utf8,
}


ACTION_SET = {
    "BUY",
    "SELL",
    "DIVIDEND",
    "DEPOSIT",
    "WITHDRAWAL",
    "FEE",
    "TAX",
    "INTEREST",
    "TRANSFER",
    "SPLIT",
}


REQUIRED_COLUMNS = ["date", "account", "action"]


def _ensure_columns(df: pl.DataFrame) -> pl.DataFrame:
    defaults: dict[str, pl.Expr] = {
        "symbol": pl.lit(""),
        "quantity": pl.lit(0.0),
        "price": pl.lit(0.0),
        "currency": pl.lit("EUR"),
        "fees": pl.lit(0.0),
        "fx_rate": pl.lit(1.0),
        "amount": pl.lit(None, dtype=pl.Float64),
        "source": pl.lit("MANUAL"),
        "source_id": pl.lit(""),
    }
    for col, expr in defaults.items():
        if col not in df.columns:
            df = df.with_columns(expr.alias(col))
    return df


def _normalize_amount() -> pl.Expr:
    computed_amount = (
        pl.when(pl.col("action") == "BUY")
        .then(-((pl.col("quantity") * pl.col("price")) + pl.col("fees")))
        .when(pl.col("action") == "SELL")
        .then((pl.col("quantity") * pl.col("price")) - pl.col("fees"))
        .when(pl.col("action") == "DIVIDEND")
        .then(pl.col("amount").fill_null(pl.col("quantity") * pl.col("price")))
        .when(pl.col("action") == "DEPOSIT")
        .then(pl.col("amount"))
        .when(pl.col("action") == "WITHDRAWAL")
        .then(-pl.col("amount").abs())
        .when(pl.col("action").is_in(["FEE", "TAX"]))
        .then(-pl.col("amount").abs())
        .otherwise(pl.col("amount").fill_null(0.0))
    )
    base = pl.col("amount").fill_null(computed_amount)
    return (
        pl.when(pl.col("action") == "DEPOSIT")
        .then(base.abs())
        .when(pl.col("action").is_in(["WITHDRAWAL", "FEE", "TAX"]))
        .then(-base.abs())
        .otherwise(base)
    )


def normalize_transactions(raw: pl.DataFrame) -> pl.DataFrame:
    missing = [c for c in REQUIRED_COLUMNS if c not in raw.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")

    df = _ensure_columns(raw)
    df = (
        df.lazy()
        .with_columns(
            pl.col("date").cast(pl.Date),
            pl.col("account").cast(pl.Utf8).str.to_uppercase(),
            pl.col("action").cast(pl.Utf8).str.to_uppercase(),
            pl.col("symbol").cast(pl.Utf8).str.to_uppercase().fill_null(""),
            pl.col("quantity").cast(pl.Float64).fill_null(0.0),
            pl.col("price").cast(pl.Float64).fill_null(0.0),
            pl.col("currency").cast(pl.Utf8).fill_null("EUR"),
            pl.col("fees").cast(pl.Float64).fill_null(0.0),
            pl.col("fx_rate").cast(pl.Float64).fill_null(1.0),
            pl.col("amount").cast(pl.Float64),
            pl.col("source").cast(pl.Utf8).fill_null("MANUAL").str.to_uppercase(),
            pl.col("source_id").cast(pl.Utf8).fill_null(""),
        )
        .filter(pl.col("action").is_in(list(ACTION_SET)))
        .with_columns(
            _normalize_amount().cast(pl.Float64).alias("amount"),
        )
        .with_columns(
            pl.when(pl.col("action") == "BUY")
            .then(pl.col("quantity"))
            .when(pl.col("action") == "SELL")
            .then(-pl.col("quantity"))
            .when(pl.col("action") == "SPLIT")
            .then(pl.col("quantity"))
            .when(pl.col("action") == "TRANSFER")
            .then(pl.col("quantity"))
            .otherwise(0.0)
            .alias("quantity_delta"),
            pl.col("action").is_in(["DEPOSIT", "WITHDRAWAL", "TRANSFER"]).alias("is_external_flow"),
            pl.when(pl.col("action") == "DEPOSIT")
            .then(pl.col("amount"))
            .when(pl.col("action") == "WITHDRAWAL")
            .then(pl.col("amount"))
            .when(pl.col("action") == "TRANSFER")
            .then(pl.col("amount"))
            .otherwise(0.0)
            .alias("external_flow"),
            pl.when(pl.col("action").is_in(["DIVIDEND", "FEE", "TAX", "INTEREST"]))
            .then(pl.col("amount"))
            .otherwise(0.0)
            .alias("internal_flow"),
        )
        .sort(["date", "account", "symbol", "action"])
        .collect()
    )

    return df.select(list(TRANSACTION_SCHEMA.keys()))


def ingest_transactions_csv(content: bytes) -> int:
    raw = pl.read_csv(BytesIO(content), try_parse_dates=True)
    normalized = normalize_transactions(raw)
    upsert_parquet(settings.transactions_parquet, normalized, ["date", "account", "symbol", "action"])
    return normalized.height
