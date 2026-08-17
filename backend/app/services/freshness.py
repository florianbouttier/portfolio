from __future__ import annotations

from datetime import date
from typing import Mapping

import polars as pl


DEFAULT_STALENESS_DAYS = {
    "positions": 2,
    "cash": 7,
    "transactions": 7,
    "prices": 4,
    "fx": 4,
    "valuation": 2,
}


def _maximum_date(frame: pl.DataFrame) -> date | None:
    if frame.is_empty() or "date" not in frame.columns:
        return None
    value = frame.select(pl.col("date").cast(pl.Date, strict=False).max()).item()
    return value if isinstance(value, date) else None


def build_freshness_contract(
    *,
    positions: pl.DataFrame,
    transactions: pl.DataFrame,
    prices: pl.DataFrame,
    as_of: date,
    thresholds: Mapping[str, int] = DEFAULT_STALENESS_DAYS,
) -> dict[str, object]:
    """Report each independent source date without an aggregate freshness shortcut."""

    position_date = _maximum_date(positions)
    transaction_date = _maximum_date(transactions)
    cash_date = _maximum_date(
        transactions.filter(
            (pl.col("symbol").fill_null("") == "")
            | pl.col("action").is_in(
                ["DEPOSIT", "WITHDRAWAL", "TRANSFER", "INTEREST", "FEE", "TAX"]
            )
        )
        if not transactions.is_empty()
        else transactions
    )
    if prices.is_empty():
        price_date = None
        fx_date = None
    else:
        symbols = pl.col("symbol").fill_null("").cast(pl.String)
        fx_mask = symbols.str.contains(r"(^[A-Z]{3}\.[A-Z]{3}$|=X$)")
        price_date = _maximum_date(prices.filter(~fx_mask))
        fx_date = _maximum_date(prices.filter(fx_mask))
    valuation_candidates = [
        value for value in (position_date, price_date, fx_date) if value is not None
    ]
    valuation_date = min(valuation_candidates) if valuation_candidates else None
    observed = {
        "positions": position_date,
        "cash": cash_date,
        "transactions": transaction_date,
        "prices": price_date,
        "fx": fx_date,
        "valuation": valuation_date,
    }
    sources = []
    warnings = []
    for name in DEFAULT_STALENESS_DAYS:
        observed_through = observed[name]
        threshold = int(thresholds[name])
        age_days = (as_of - observed_through).days if observed_through else None
        if observed_through is None:
            status = "missing"
        elif age_days < 0:
            status = "future_invalid"
        elif age_days > threshold:
            status = "stale"
        else:
            status = "current"
        if status != "current":
            warnings.append(f"{name}:{status}")
        sources.append(
            {
                "source": name,
                "observed_through": observed_through,
                "age_days": age_days,
                "staleness_threshold_days": threshold,
                "status": status,
            }
        )
    return {
        "as_of": as_of,
        "status": "final" if not warnings else "provisional",
        "sources": sources,
        "warnings": warnings,
    }
