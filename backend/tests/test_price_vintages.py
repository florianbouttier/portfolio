from __future__ import annotations

from datetime import date
from pathlib import Path

import polars as pl

from app.services.price_vintages import FrozenPriceHistoryCache


def test_dashboard_history_is_stable_when_provider_changes(tmp_path: Path) -> None:
    cache = FrozenPriceHistoryCache(tmp_path / "vintages")
    first = pl.DataFrame(
        {
            "date": [date(2026, 1, 2), date(2026, 1, 5)],
            "symbol": ["AAA", "AAA"],
            "close": [100.0, 101.0],
        }
    )
    revised = first.with_columns((pl.col("close") + 50.0).alias("close"))
    provider_calls = 0

    def initial_provider() -> pl.DataFrame:
        nonlocal provider_calls
        provider_calls += 1
        return first

    sealed = cache.resolve(
        provider="yfinance",
        symbols=["AAA"],
        start=date(2026, 1, 1),
        end=date(2026, 1, 31),
        fetch=initial_provider,
    )
    replayed = cache.resolve(
        provider="yfinance",
        symbols=["AAA"],
        start=date(2026, 1, 1),
        end=date(2026, 1, 31),
        fetch=lambda: revised,
    )

    assert provider_calls == 1
    assert sealed.equals(first, null_equal=True)
    assert replayed.equals(first, null_equal=True)
    assert not replayed.equals(revised, null_equal=True)
    manifests = list((tmp_path / "vintages").glob("*.json"))
    payloads = list((tmp_path / "vintages").glob("*.parquet"))
    assert len(manifests) == len(payloads) == 1
