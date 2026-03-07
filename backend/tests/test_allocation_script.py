from __future__ import annotations

import pytest

from scripts.portfolio_allocation import build_portfolio_allocation


def test_equal_weight_allocation_usd() -> None:
    result = build_portfolio_allocation(
        amount=1000,
        symbols=["AAPL", "MSFT"],
        currency="USD",
        prices_usd_override={"AAPL": 200.0, "MSFT": 100.0},
        fx_rate_override=1.0,
    )

    assert len(result.rows) == 2
    assert pytest.approx(result.rows[0].weight_pct, rel=1e-9) == 50.0
    assert pytest.approx(result.rows[0].target_amount_usd, rel=1e-9) == 500.0


def test_weight_normalization() -> None:
    result = build_portfolio_allocation(
        amount=1200,
        symbols=["AAPL", "MSFT", "NVDA"],
        currency="USD",
        weights=[2, 1, 1],
        prices_usd_override={"AAPL": 200.0, "MSFT": 100.0, "NVDA": 50.0},
        fx_rate_override=1.0,
    )

    weights = [r.weight_pct for r in result.rows]
    assert pytest.approx(sum(weights), rel=1e-9) == 100.0
    assert pytest.approx(weights[0], rel=1e-9) == 50.0


def test_eur_conversion() -> None:
    result = build_portfolio_allocation(
        amount=1000,
        symbols=["AAPL"],
        currency="EUR",
        prices_usd_override={"AAPL": 250.0},
        fx_rate_override=1.1,
    )

    assert pytest.approx(result.amount_usd, rel=1e-9) == 1100.0
    assert pytest.approx(result.rows[0].target_amount_input_ccy, rel=1e-9) == 1000.0


def test_invalid_weights_length_raises() -> None:
    with pytest.raises(ValueError):
        build_portfolio_allocation(
            amount=1000,
            symbols=["AAPL", "MSFT"],
            weights=[1.0],
            prices_usd_override={"AAPL": 200.0, "MSFT": 100.0},
            fx_rate_override=1.0,
        )
