from __future__ import annotations

from datetime import date

import polars as pl

from app.services.freshness import build_freshness_contract


def test_freshness_contract_reports_each_source() -> None:
    positions = pl.DataFrame(
        {"date": [date(2026, 8, 16)], "account": ["CTO"], "symbol": ["AAA"]}
    )
    transactions = pl.DataFrame(
        {
            "date": [date(2026, 8, 15), date(2026, 8, 10)],
            "symbol": ["AAA", ""],
            "action": ["BUY", "INTEREST"],
        }
    )
    prices = pl.DataFrame(
        {
            "date": [date(2026, 8, 17), date(2026, 8, 14)],
            "symbol": ["AAA", "USDEUR=X"],
            "close": [100.0, 0.9],
        }
    )

    payload = build_freshness_contract(
        positions=positions,
        transactions=transactions,
        prices=prices,
        as_of=date(2026, 8, 18),
    )
    sources = {row["source"]: row for row in payload["sources"]}

    assert list(sources) == [
        "positions",
        "cash",
        "transactions",
        "prices",
        "fx",
        "valuation",
    ]
    assert sources["positions"]["observed_through"] == date(2026, 8, 16)
    assert sources["cash"]["observed_through"] == date(2026, 8, 10)
    assert sources["transactions"]["observed_through"] == date(2026, 8, 15)
    assert sources["prices"]["observed_through"] == date(2026, 8, 17)
    assert sources["fx"]["observed_through"] == date(2026, 8, 14)
    assert sources["valuation"]["observed_through"] == date(2026, 8, 14)
    assert sources["cash"]["status"] == "stale"
    assert payload["status"] == "provisional"
    assert payload["warnings"] == ["cash:stale", "valuation:stale"]
