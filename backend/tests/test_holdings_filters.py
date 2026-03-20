from datetime import date

from app.analytics.engine import AnalyticsEngine


def test_holdings_respect_include_and_exclude_filters() -> None:
    engine = AnalyticsEngine()

    holdings = engine.holdings(
        "CTO",
        as_of=date(2026, 3, 20),
        include_symbols=["NVDA", "GOOGL"],
        exclude_symbols=["GOOGL"],
    )

    symbols = holdings.get_column("symbol").to_list() if not holdings.is_empty() else []
    assert symbols == ["NVDA"]
