from __future__ import annotations

from datetime import date

import polars as pl
import pytest

from app.services.ingest import normalize_transactions
from app.services.position_reconciliation import (
    PositionReconciliationError,
    reconcile_ledger_to_position_snapshots,
)


def test_ledger_reconciles_to_position_snapshots() -> None:
    transactions = normalize_transactions(
        pl.DataFrame(
            {
                "date": [
                    date(2026, 1, 2),
                    date(2026, 2, 2),
                    date(2026, 3, 2),
                ],
                "account": ["CTO"] * 3,
                "symbol": ["AAA", "AAA", "BBB"],
                "action": ["BUY", "SPLIT", "TRANSFER"],
                "quantity": [10.0, 10.0, 5.0],
                "price": [100.0, 0.0, 0.0],
                "amount": [None, 0.0, 0.0],
            }
        )
    )
    positions = pl.DataFrame(
        {
            "date": [
                date(2026, 1, 2),
                date(2026, 1, 2),
                date(2026, 2, 2),
                date(2026, 2, 2),
                date(2026, 3, 2),
                date(2026, 3, 2),
            ],
            "account": ["CTO"] * 6,
            "symbol": ["AAA", "EUR.USD", "AAA", "EUR.USD", "AAA", "BBB"],
            "quantity": [10.0, 100.0, 20.0, 95.0, 20.0, 5.0],
        }
    )

    report = reconcile_ledger_to_position_snapshots(transactions, positions)
    assert report.filter(pl.col("symbol") == "AAA")["difference"].to_list() == [
        0.0,
        0.0,
        0.0,
    ]
    fx = report.filter(pl.col("symbol") == "EUR.USD")
    assert set(fx["exception_type"]) == {"fx_position_quantity_not_reconciled"}
    assert report["passed"].all()

    broken = positions.with_columns(
        pl.when(
            (pl.col("date") == date(2026, 3, 2)) & (pl.col("symbol") == "AAA")
        )
        .then(21.0)
        .otherwise(pl.col("quantity"))
        .alias("quantity")
    )
    with pytest.raises(PositionReconciliationError) as exc_info:
        reconcile_ledger_to_position_snapshots(transactions, broken)
    failures = exc_info.value.report.filter(~pl.col("passed"))
    assert failures.height == 1
    assert failures["difference"].item() == 1.0
