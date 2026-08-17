from __future__ import annotations

import re

import polars as pl


FX_SYMBOL = re.compile(r"^[A-Z]{3}\.[A-Z]{3}$")


class PositionReconciliationError(RuntimeError):
    """Raised when ledger quantities cannot explain authoritative snapshots."""

    def __init__(self, report: pl.DataFrame) -> None:
        self.report = report
        failures = report.filter(~pl.col("passed"))
        super().__init__(
            f"Position reconciliation failed for {failures.height} account/symbol/date rows"
        )


def reconcile_ledger_to_position_snapshots(
    transactions: pl.DataFrame,
    positions: pl.DataFrame,
    *,
    tolerance: float = 1e-8,
) -> pl.DataFrame:
    """Reconcile cumulative ledger quantities to authoritative daily snapshots."""

    if tolerance < 0:
        raise ValueError("Position reconciliation tolerance cannot be negative")
    required_positions = {"date", "account", "symbol", "quantity"}
    required_transactions = {"date", "account", "symbol", "quantity_delta"}
    if missing := sorted(required_positions - set(positions.columns)):
        raise ValueError(f"Position snapshots are missing: {missing}")
    if missing := sorted(required_transactions - set(transactions.columns)):
        raise ValueError(f"Transaction ledger is missing: {missing}")
    if positions.is_empty():
        return pl.DataFrame(
            schema={
                "date": pl.Date,
                "account": pl.String,
                "symbol": pl.String,
                "snapshot_quantity": pl.Float64,
                "ledger_quantity": pl.Float64,
                "difference": pl.Float64,
                "exception_type": pl.String,
                "passed": pl.Boolean,
            }
        )

    tx_rows = transactions.select(
        pl.col("date").cast(pl.Date),
        pl.col("account").cast(pl.String),
        pl.col("symbol").cast(pl.String),
        pl.col("quantity_delta").cast(pl.Float64).fill_null(0.0),
    ).to_dicts()
    snapshot_rows = positions.select(
        pl.col("date").cast(pl.Date),
        pl.col("account").cast(pl.String),
        pl.col("symbol").cast(pl.String),
        pl.col("quantity").cast(pl.Float64),
    ).to_dicts()
    by_account: dict[str, list[dict[str, object]]] = {}
    for row in snapshot_rows:
        by_account.setdefault(str(row["account"]), []).append(row)

    report_rows: list[dict[str, object]] = []
    for account, account_positions in sorted(by_account.items()):
        dates = sorted({row["date"] for row in account_positions})
        first_date = dates[0]
        symbols = sorted(
            {str(row["symbol"]) for row in account_positions}
            | {
                str(row["symbol"])
                for row in tx_rows
                if row["account"] == account and str(row["symbol"])
            }
        )
        observed = {
            (row["date"], str(row["symbol"])): float(row["quantity"])
            for row in account_positions
        }
        for symbol in symbols:
            if FX_SYMBOL.fullmatch(symbol):
                for snapshot_date in dates:
                    quantity = observed.get((snapshot_date, symbol), 0.0)
                    report_rows.append(
                        _report_row(
                            snapshot_date,
                            account,
                            symbol,
                            quantity,
                            quantity,
                            tolerance,
                            exception_type="fx_position_quantity_not_reconciled",
                        )
                    )
                continue
            ledger_before_first = sum(
                float(row["quantity_delta"])
                for row in tx_rows
                if row["account"] == account
                and row["symbol"] == symbol
                and row["date"] <= first_date
            )
            opening_quantity = observed.get((first_date, symbol), 0.0) - ledger_before_first
            for snapshot_date in dates:
                ledger_quantity = opening_quantity + sum(
                    float(row["quantity_delta"])
                    for row in tx_rows
                    if row["account"] == account
                    and row["symbol"] == symbol
                    and row["date"] <= snapshot_date
                )
                report_rows.append(
                    _report_row(
                        snapshot_date,
                        account,
                        symbol,
                        observed.get((snapshot_date, symbol), 0.0),
                        ledger_quantity,
                        tolerance,
                        exception_type=(
                            "opening_balance_inferred"
                            if snapshot_date == first_date and abs(opening_quantity) > tolerance
                            else None
                        ),
                    )
                )
    report = pl.from_dicts(report_rows).sort(["date", "account", "symbol"])
    if not report.filter(~pl.col("passed")).is_empty():
        raise PositionReconciliationError(report)
    return report


def _report_row(
    snapshot_date: object,
    account: str,
    symbol: str,
    snapshot_quantity: float,
    ledger_quantity: float,
    tolerance: float,
    *,
    exception_type: str | None,
) -> dict[str, object]:
    difference = snapshot_quantity - ledger_quantity
    return {
        "date": snapshot_date,
        "account": account,
        "symbol": symbol,
        "snapshot_quantity": snapshot_quantity,
        "ledger_quantity": ledger_quantity,
        "difference": difference,
        "exception_type": exception_type,
        "passed": exception_type is not None or abs(difference) <= tolerance,
    }
