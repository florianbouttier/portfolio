from __future__ import annotations

from datetime import date

import polars as pl

from app.core.config import settings
from app.services.account_symbols import normalize_account_scope
from app.services.ingest import TRANSACTION_SCHEMA
from app.services.storage import read_parquet_or_empty


POSITION_SCHEMA = {
    "date": pl.Date,
    "account": pl.Utf8,
    "account_id": pl.Utf8,
    "symbol": pl.Utf8,
    "quantity": pl.Float64,
    "mark_price": pl.Float64,
    "market_value": pl.Float64,
    "currency": pl.Utf8,
}


POSITION_DIFF_SCHEMA = {
    "date": pl.Date,
    "previous_date": pl.Date,
    "account": pl.Utf8,
    "account_id": pl.Utf8,
    "symbol": pl.Utf8,
    "currency": pl.Utf8,
    "previous_quantity": pl.Float64,
    "quantity": pl.Float64,
    "quantity_delta": pl.Float64,
    "previous_market_value": pl.Float64,
    "market_value": pl.Float64,
    "market_value_delta": pl.Float64,
    "status": pl.Utf8,
}


def _concat_frames(frames: list[pl.DataFrame], schema: dict[str, pl.DataType]) -> pl.DataFrame:
    non_empty = [frame for frame in frames if not frame.is_empty()]
    if not non_empty:
        return pl.DataFrame(schema=schema)
    return pl.concat(non_empty, how="vertical_relaxed")


def read_transaction_ledger(account: str | None = None) -> pl.DataFrame:
    manual = read_parquet_or_empty(settings.transactions_parquet, TRANSACTION_SCHEMA)
    ibkr = read_parquet_or_empty(settings.ibkr_transactions_parquet, TRANSACTION_SCHEMA)
    sample = read_parquet_or_empty(settings.sample_transactions_parquet, TRANSACTION_SCHEMA)

    if manual.is_empty() and ibkr.is_empty():
        ledger = _concat_frames([sample], TRANSACTION_SCHEMA)
    else:
        ledger = _concat_frames([manual, ibkr], TRANSACTION_SCHEMA)

    scope = normalize_account_scope(account)
    if scope and not ledger.is_empty():
        ledger = ledger.filter(pl.col("account") == scope)

    if ledger.is_empty():
        return pl.DataFrame(schema=TRANSACTION_SCHEMA)

    return ledger.sort(["date", "account", "symbol", "action"])


def read_positions_history(account: str | None = None) -> pl.DataFrame:
    history = read_parquet_or_empty(settings.positions_parquet, POSITION_SCHEMA)
    scope = normalize_account_scope(account)
    if scope and not history.is_empty():
        history = history.filter(pl.col("account") == scope)
    if history.is_empty():
        return pl.DataFrame(schema=POSITION_SCHEMA)
    return history.sort(["account", "symbol", "date"])


def build_current_positions_frame(history: pl.DataFrame | None = None) -> pl.DataFrame:
    history = history if history is not None else read_positions_history()
    if history.is_empty():
        return pl.DataFrame(schema=POSITION_SCHEMA)

    return (
        history.lazy()
        .join(
            history.lazy().group_by("account").agg(pl.col("date").max().alias("date")),
            on=["account", "date"],
            how="inner",
        )
        .select(["date", "account", "account_id", "symbol", "quantity", "mark_price", "market_value", "currency"])
        .sort(["account", "symbol"])
        .collect()
    )


def read_current_positions(account: str | None = None) -> pl.DataFrame:
    if settings.positions_current_parquet.exists():
        current = read_parquet_or_empty(settings.positions_current_parquet, POSITION_SCHEMA)
    else:
        current = pl.DataFrame(schema=POSITION_SCHEMA)

    if current.is_empty():
        current = build_current_positions_frame()

    scope = normalize_account_scope(account)
    if scope and not current.is_empty():
        current = current.filter(pl.col("account") == scope)

    if current.is_empty():
        return pl.DataFrame(schema=POSITION_SCHEMA)

    return current.sort(["account", "symbol"])


def build_position_daily_diffs_frame(history: pl.DataFrame | None = None) -> pl.DataFrame:
    history = history if history is not None else read_positions_history()
    if history.is_empty():
        return pl.DataFrame(schema=POSITION_DIFF_SCHEMA)

    rows: list[dict[str, object]] = []

    accounts = sorted(history.get_column("account").unique().to_list())
    for account in accounts:
        account_history = history.filter(pl.col("account") == account).sort(["date", "symbol"])
        dates = sorted(account_history.get_column("date").unique().to_list())
        if len(dates) < 2:
            continue

        for previous_date, current_date in zip(dates, dates[1:], strict=False):
            previous_snapshot = account_history.filter(pl.col("date") == pl.lit(previous_date))
            current_snapshot = account_history.filter(pl.col("date") == pl.lit(current_date))

            previous_rows = {str(row["symbol"]): row for row in previous_snapshot.to_dicts()}
            current_rows = {str(row["symbol"]): row for row in current_snapshot.to_dicts()}

            for symbol in sorted(set(previous_rows) | set(current_rows)):
                previous_row = previous_rows.get(symbol)
                current_row = current_rows.get(symbol)
                previous_quantity = float(previous_row["quantity"]) if previous_row else 0.0
                quantity = float(current_row["quantity"]) if current_row else 0.0
                previous_market_value = float(previous_row["market_value"]) if previous_row else 0.0
                market_value = float(current_row["market_value"]) if current_row else 0.0
                quantity_delta = quantity - previous_quantity

                if previous_quantity == 0.0 and quantity > 0.0:
                    status = "OPENED"
                elif previous_quantity > 0.0 and quantity == 0.0:
                    status = "CLOSED"
                elif quantity_delta > 0.0:
                    status = "INCREASED"
                elif quantity_delta < 0.0:
                    status = "DECREASED"
                else:
                    status = "UNCHANGED"

                rows.append(
                    {
                        "date": current_date,
                        "previous_date": previous_date,
                        "account": account,
                        "account_id": str((current_row or previous_row or {}).get("account_id", "")),
                        "symbol": symbol,
                        "currency": str((current_row or previous_row or {}).get("currency", "")),
                        "previous_quantity": previous_quantity,
                        "quantity": quantity,
                        "quantity_delta": quantity_delta,
                        "previous_market_value": previous_market_value,
                        "market_value": market_value,
                        "market_value_delta": market_value - previous_market_value,
                        "status": status,
                    }
                )

    if not rows:
        return pl.DataFrame(schema=POSITION_DIFF_SCHEMA)

    return pl.from_dicts(rows, schema=POSITION_DIFF_SCHEMA).sort(["date", "account", "symbol"])


def read_latest_position_diffs(account: str | None = None) -> pl.DataFrame:
    diffs = read_parquet_or_empty(settings.positions_daily_diffs_parquet, POSITION_DIFF_SCHEMA)
    if diffs.is_empty():
        diffs = build_position_daily_diffs_frame()
    if diffs.is_empty():
        return pl.DataFrame(schema=POSITION_DIFF_SCHEMA)

    q = diffs.lazy()
    scope = normalize_account_scope(account)
    if scope:
        q = q.filter(pl.col("account") == scope)

    latest_dates = q.group_by("account").agg(pl.col("date").max().alias("date"))
    return (
        q.join(latest_dates, on=["account", "date"], how="inner")
        .sort(["account", "symbol"])
        .collect()
    )
