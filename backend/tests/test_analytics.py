from __future__ import annotations

from datetime import date
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace

import polars as pl
import pytest

import app.analytics.engine as engine_module
from app.analytics.engine import AnalyticsEngine
from app.core.config import settings
from app.services.ingest import normalize_transactions


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tx_path = tmp_path / "transactions.parquet"
    sample_tx_path = tmp_path / "transactions_sample.parquet"
    ibkr_tx_path = tmp_path / "transactions_ibkr.parquet"
    prices_path = tmp_path / "prices.csv"
    positions_path = tmp_path / "positions_history.parquet"
    positions_current_path = tmp_path / "positions_current.parquet"

    monkeypatch.setattr(settings, "transactions_parquet", tx_path)
    monkeypatch.setattr(settings, "sample_transactions_parquet", sample_tx_path)
    monkeypatch.setattr(settings, "ibkr_transactions_parquet", ibkr_tx_path)
    monkeypatch.setattr(settings, "prices_path", prices_path)
    monkeypatch.setattr(settings, "price_vintages_dir", tmp_path / "price_vintages")
    monkeypatch.setattr(settings, "positions_parquet", positions_path)
    monkeypatch.setattr(settings, "positions_current_parquet", positions_current_path)

    raw = pl.DataFrame(
        {
            "date": [
                date(2024, 1, 1),
                date(2024, 1, 1),
                date(2024, 1, 3),
                date(2024, 1, 3),
                date(2024, 1, 4),
                date(2024, 1, 5),
                date(2024, 1, 6),
            ],
            "account": ["CTO", "CTO", "CTO", "CTO", "CTO", "CTO", "CTO"],
            "symbol": ["", "AAA", "", "AAA", "AAA", "", "AAA"],
            "action": ["DEPOSIT", "BUY", "DEPOSIT", "BUY", "DIVIDEND", "WITHDRAWAL", "SELL"],
            "quantity": [0, 10, 0, 10, 0, 0, 5],
            "price": [0, 10, 0, 10, 0, 0, 12],
            "currency": ["EUR", "EUR", "EUR", "EUR", "EUR", "EUR", "EUR"],
            "fees": [0, 0, 0, 0, 0, 0, 0],
            "fx_rate": [1, 1, 1, 1, 1, 1, 1],
            "amount": [100, None, 100, None, 5, 60, None],
        }
    )
    normalize_transactions(raw).write_parquet(tx_path)

    prices = pl.DataFrame(
        {
            "date": [
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 4),
                date(2024, 1, 5),
                date(2024, 1, 6),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 4),
                date(2024, 1, 5),
                date(2024, 1, 6),
            ],
            "symbol": ["AAA", "AAA", "AAA", "AAA", "AAA", "AAA", "SPY", "SPY", "SPY", "SPY", "SPY", "SPY"],
            "close": [10.0, 11.0, 11.0, 12.0, 12.0, 12.0, 100.0, 102.0, 102.0, 103.0, 103.0, 104.0],
            "currency": ["EUR"] * 12,
        }
    )
    prices.write_csv(prices_path)

    pl.DataFrame(
        {
            "date": [],
            "account": [],
            "account_id": [],
            "symbol": [],
            "quantity": [],
            "mark_price": [],
            "market_value": [],
            "currency": [],
        }
    ).write_parquet(positions_path)
    pl.DataFrame(
        {
            "date": [],
            "account": [],
            "account_id": [],
            "symbol": [],
            "quantity": [],
            "mark_price": [],
            "market_value": [],
            "currency": [],
        }
    ).write_parquet(positions_current_path)


def test_normalize_buy_amount_sign() -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1)],
            "account": ["CTO"],
            "symbol": ["AAA"],
            "action": ["BUY"],
            "quantity": [2],
            "price": [10],
            "fees": [1],
        }
    )
    normalized = normalize_transactions(raw)
    assert normalized.select("amount").item() == -21.0


def test_normalize_sell_amount_sign() -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1)],
            "account": ["CTO"],
            "symbol": ["AAA"],
            "action": ["SELL"],
            "quantity": [2],
            "price": [10],
            "fees": [1],
        }
    )
    normalized = normalize_transactions(raw)
    assert normalized.select("amount").item() == 19.0


def test_normalize_external_flows() -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 2)],
            "account": ["CTO", "CTO"],
            "action": ["DEPOSIT", "WITHDRAWAL"],
            "amount": [100.0, 35.0],
        }
    )
    normalized = normalize_transactions(raw)
    assert normalized["external_flow"].to_list() == [100.0, -35.0]


def test_portfolio_series_flow_adjustment(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    series = engine.portfolio_series("CTO", start=date(2024, 1, 1), end=date(2024, 1, 4))

    day2 = series.filter(pl.col("date") == pl.lit(date(2024, 1, 2))).to_dicts()[0]
    day3 = series.filter(pl.col("date") == pl.lit(date(2024, 1, 3))).to_dicts()[0]

    assert pytest.approx(day2["daily_return"], rel=1e-9) == 0.10
    assert day3["daily_return"] < 0.11


def test_portfolio_series_drawdown_negative(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    series = engine.portfolio_series("CTO", start=date(2024, 1, 1), end=date(2024, 1, 6))
    assert series.select(pl.col("drawdown").min()).item() <= 0.0


def test_portfolio_series_keeps_opening_positions_when_start_changes(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    full = engine.portfolio_series("CTO", start=date(2024, 1, 1), end=date(2024, 1, 6))
    sliced = engine.portfolio_series("CTO", start=date(2024, 1, 4), end=date(2024, 1, 6))

    assert full.select(pl.col("value").last()).item() == sliced.select(pl.col("value").last()).item()
    assert sliced.select(pl.col("value").first()).item() > 0


def test_metrics_contains_twr_and_mwr(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    metrics = engine.metrics("CTO", start=date(2024, 1, 1), end=date(2024, 1, 6))
    assert "twr" in metrics
    assert "mwr" in metrics
    assert isinstance(metrics["twr"], float)


def test_metrics_monthly_returns_present(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    metrics = engine.metrics("CTO", start=date(2024, 1, 1), end=date(2024, 1, 6))
    assert len(metrics["monthly_returns"]) == 1


def test_currency_impact_decomposes_local_and_fx(isolated_env: None) -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 1)],
            "account": ["CTO", "CTO"],
            "symbol": ["", "AAA"],
            "action": ["DEPOSIT", "BUY"],
            "quantity": [0.0, 10.0],
            "price": [0.0, 10.0],
            "currency": ["USD", "USD"],
            "fees": [0.0, 0.0],
            "fx_rate": [1.0, 1.0],
            "amount": [100.0, None],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)

    prices = pl.DataFrame(
        {
            "date": [
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
            ],
            "symbol": ["AAA", "AAA", "AAA", "USDEUR=X", "USDEUR=X", "USDEUR=X"],
            "close": [10.0, 11.0, 12.0, 0.9, 0.95, 1.0],
            "currency": ["USD", "USD", "USD", "EUR", "EUR", "EUR"],
        }
    )
    prices.write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    payload = engine.currency_impact("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3), base_currency="EUR")

    assert len(payload["rows"]) == 1
    row = payload["rows"][0]
    assert row["currency"] == "USD"
    assert row["local_return"] == pytest.approx(0.2, rel=1e-9)
    assert row["fx_rate_return"] == pytest.approx((1.0 / 0.9) - 1.0, rel=1e-9)
    assert row["local_pnl_base"] == pytest.approx(18.5, rel=1e-9)
    assert row["fx_pnl_base"] == pytest.approx(11.5, rel=1e-9)
    assert row["total_pnl_base"] == pytest.approx(30.0, rel=1e-9)
    assert payload["total_local_return"] == pytest.approx(0.2, rel=1e-9)
    assert payload["total_fx_impact_return"] == pytest.approx((30.0 / 90.0) - 0.2, rel=1e-9)
    assert payload["total_return"] == pytest.approx(30.0 / 90.0, rel=1e-9)


def test_window_impact_returns_symbol_level_local_contribution(isolated_env: None) -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 1)],
            "account": ["CTO", "CTO"],
            "symbol": ["", "AAA"],
            "action": ["DEPOSIT", "BUY"],
            "quantity": [0.0, 10.0],
            "price": [0.0, 10.0],
            "currency": ["USD", "USD"],
            "fees": [0.0, 0.0],
            "fx_rate": [1.0, 1.0],
            "amount": [100.0, None],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)

    prices = pl.DataFrame(
        {
            "date": [
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
            ],
            "symbol": ["AAA", "AAA", "AAA", "USDEUR=X", "USDEUR=X", "USDEUR=X"],
            "close": [10.0, 11.0, 12.0, 0.9, 0.9, 0.9],
            "currency": ["USD", "USD", "USD", "EUR", "EUR", "EUR"],
        }
    )
    prices.write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    payload = engine.window_impact("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3), base_currency="EUR")

    assert payload["rows"][0]["symbol"] == "AAA"
    assert payload["rows"][0]["local_pnl_base"] == pytest.approx(18.0, rel=1e-9)
    assert payload["rows"][0]["local_contribution_pct"] == pytest.approx(0.2, rel=1e-9)
    assert payload["total_local_return"] == pytest.approx(0.2, rel=1e-9)


def test_window_impact_keeps_mid_window_buys_and_reconciles_currency_impact(isolated_env: None) -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 1), date(2024, 1, 2)],
            "account": ["CTO", "CTO", "CTO"],
            "symbol": ["", "AAA", "BBB"],
            "action": ["DEPOSIT", "BUY", "BUY"],
            "quantity": [0.0, 10.0, 10.0],
            "price": [0.0, 10.0, 5.0],
            "currency": ["USD", "USD", "USD"],
            "fees": [0.0, 0.0, 0.0],
            "fx_rate": [1.0, 1.0, 1.0],
            "amount": [200.0, None, None],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)

    prices = pl.DataFrame(
        {
            "date": [
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
            ],
            "symbol": ["AAA", "AAA", "AAA", "BBB", "BBB", "BBB", "USDEUR=X", "USDEUR=X", "USDEUR=X"],
            "close": [10.0, 9.0, 8.0, 5.0, 5.0, 6.0, 0.9, 0.9, 0.9],
            "currency": ["USD", "USD", "USD", "USD", "USD", "USD", "EUR", "EUR", "EUR"],
        }
    )
    prices.write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    window_payload = engine.window_impact("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3), base_currency="EUR")
    currency_payload = engine.currency_impact("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3), base_currency="EUR")

    rows = {row["symbol"]: row for row in window_payload["rows"]}
    assert set(rows) == {"AAA", "BBB"}
    assert rows["AAA"]["local_pnl_base"] == pytest.approx(-18.0, rel=1e-9)
    assert rows["BBB"]["start_value_base"] == pytest.approx(0.0, rel=1e-9)
    assert rows["BBB"]["local_pnl_base"] == pytest.approx(9.0, rel=1e-9)
    assert sum(float(row["local_pnl_base"]) for row in window_payload["rows"]) == pytest.approx(
        window_payload["total_local_pnl_base"],
        rel=1e-9,
    )
    assert window_payload["total_local_pnl_base"] == pytest.approx(currency_payload["total_local_pnl_base"], rel=1e-9)
    assert window_payload["total_local_return"] == pytest.approx(-0.1, rel=1e-9)


def test_window_impact_links_mid_window_buys_to_portfolio_twr(isolated_env: None) -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 1), date(2024, 1, 2)],
            "account": ["CTO", "CTO", "CTO"],
            "symbol": ["", "AAA", "BBB"],
            "action": ["DEPOSIT", "BUY", "BUY"],
            "quantity": [0.0, 10.0, 10.0],
            "price": [0.0, 10.0, 10.0],
            "currency": ["USD", "USD", "USD"],
            "fees": [0.0, 0.0, 0.0],
            "fx_rate": [1.0, 1.0, 1.0],
            "amount": [200.0, None, None],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)

    prices = pl.DataFrame(
        {
            "date": [
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
            ],
            "symbol": ["AAA", "AAA", "AAA", "BBB", "BBB", "BBB", "USDEUR=X", "USDEUR=X", "USDEUR=X"],
            "close": [10.0, 10.0, 10.0, 0.0, 10.0, 20.0, 0.9, 0.9, 0.9],
            "currency": ["USD", "USD", "USD", "USD", "USD", "USD", "EUR", "EUR", "EUR"],
        }
    )
    prices.write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    metrics = engine.metrics("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3))
    window_payload = engine.window_impact("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3), base_currency="EUR")
    currency_payload = engine.currency_impact("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3), base_currency="EUR")

    rows = {row["symbol"]: row for row in window_payload["rows"]}
    assert metrics["twr"] == pytest.approx(0.5, rel=1e-9)
    assert window_payload["total_local_return"] == pytest.approx(metrics["twr"], rel=1e-9)
    assert currency_payload["total_local_return"] == pytest.approx(metrics["twr"], rel=1e-9)
    assert currency_payload["total_return"] == pytest.approx(metrics["twr"], rel=1e-9)
    assert window_payload["total_local_pnl_base"] == pytest.approx(90.0, rel=1e-9)
    assert rows["BBB"]["local_pnl_base"] == pytest.approx(90.0, rel=1e-9)
    assert rows["BBB"]["local_contribution_pct"] == pytest.approx(0.5, rel=1e-9)


def test_window_impact_surfaces_cash_tax_as_explicit_row(isolated_env: None) -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 1), date(2024, 1, 2)],
            "account": ["CTO", "CTO", "CTO"],
            "symbol": ["", "AAA", ""],
            "action": ["DEPOSIT", "BUY", "TAX"],
            "quantity": [0.0, 10.0, 0.0],
            "price": [0.0, 10.0, 0.0],
            "currency": ["EUR", "EUR", "EUR"],
            "fees": [0.0, 0.0, 0.0],
            "fx_rate": [1.0, 1.0, 1.0],
            "amount": [100.0, None, -1.0],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)

    pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 3)],
            "symbol": ["AAA", "AAA", "AAA"],
            "close": [10.0, 10.0, 11.0],
            "currency": ["EUR", "EUR", "EUR"],
        }
    ).write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    metrics = engine.metrics("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3))
    payload = engine.window_impact("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3), base_currency="EUR")

    rows = {row["symbol"]: row for row in payload["rows"]}
    assert metrics["twr"] == pytest.approx(0.089, rel=1e-9)
    assert payload["total_local_return"] == pytest.approx(metrics["twr"], rel=1e-9)
    assert rows["AAA"]["local_contribution_pct"] == pytest.approx(0.1, rel=1e-9)
    assert rows["Cash tax"]["local_pnl_base"] == pytest.approx(-1.0, rel=1e-9)
    assert rows["Cash tax"]["local_contribution_pct"] == pytest.approx(-0.011, rel=1e-9)


def test_window_impact_keeps_symbol_internal_flow_after_position_is_flat(isolated_env: None) -> None:
    raw = pl.DataFrame(
        {
            "date": [
                date(2024, 1, 1),
                date(2024, 1, 1),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
            ],
            "account": ["CTO", "CTO", "CTO", "CTO", "CTO"],
            "symbol": ["", "AAA", "BBB", "AAA", "AAA"],
            "action": ["DEPOSIT", "BUY", "BUY", "SELL", "DIVIDEND"],
            "quantity": [0.0, 10.0, 10.0, 10.0, 0.0],
            "price": [0.0, 10.0, 10.0, 10.0, 0.0],
            "currency": ["EUR", "EUR", "EUR", "EUR", "EUR"],
            "fees": [0.0, 0.0, 0.0, 0.0, 0.0],
            "fx_rate": [1.0, 1.0, 1.0, 1.0, 1.0],
            "amount": [200.0, None, None, None, 5.0],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)

    pl.DataFrame(
        {
            "date": [
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
            ],
            "symbol": ["AAA", "AAA", "AAA", "BBB", "BBB", "BBB"],
            "close": [10.0, 10.0, 10.0, 10.0, 10.0, 11.0],
            "currency": ["EUR", "EUR", "EUR", "EUR", "EUR", "EUR"],
        }
    ).write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    metrics = engine.metrics("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3))
    payload = engine.window_impact("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3), base_currency="EUR")

    rows = {row["symbol"]: row for row in payload["rows"]}
    assert metrics["twr"] == pytest.approx(0.15, rel=1e-9)
    assert payload["total_local_return"] == pytest.approx(metrics["twr"], rel=1e-9)
    assert rows["AAA"]["local_pnl_base"] == pytest.approx(5.0, rel=1e-9)
    assert rows["AAA"]["local_contribution_pct"] == pytest.approx(0.05, rel=1e-9)
    assert rows["BBB"]["local_contribution_pct"] == pytest.approx(0.1, rel=1e-9)


def test_portfolio_composition_reweights_when_new_symbol_is_bought_without_selling_existing_one(isolated_env: None) -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 2)],
            "account": ["CTO", "CTO"],
            "symbol": ["AAA", "BBB"],
            "action": ["BUY", "BUY"],
            "quantity": [10.0, 5.0],
            "price": [10.0, 20.0],
            "currency": ["EUR", "EUR"],
            "fees": [0.0, 0.0],
            "fx_rate": [1.0, 1.0],
            "amount": [None, None],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)

    prices = pl.DataFrame(
        {
            "date": [
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
            ],
            "symbol": ["AAA", "AAA", "AAA", "BBB", "BBB", "BBB"],
            "close": [10.0, 10.0, 10.0, 20.0, 20.0, 20.0],
            "currency": ["EUR", "EUR", "EUR", "EUR", "EUR", "EUR"],
        }
    )
    prices.write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    payload = engine.portfolio_composition("CTO", start=date(2024, 1, 1), end=date(2024, 1, 3))

    rows = payload["rows"]
    day1 = [row for row in rows if row["date"] == date(2024, 1, 1)]
    day3 = sorted((row for row in rows if row["date"] == date(2024, 1, 3)), key=lambda row: row["symbol"])

    assert [row["symbol"] for row in day1] == ["AAA"]
    assert day1[0]["weight"] == pytest.approx(1.0, rel=1e-9)
    assert [row["symbol"] for row in day3] == ["AAA", "BBB"]
    assert day3[0]["weight"] == pytest.approx(0.5, rel=1e-9)
    assert day3[1]["weight"] == pytest.approx(0.5, rel=1e-9)


def test_correlation_profile_uses_window_symbols_with_full_price_returns(isolated_env: None) -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 4)],
            "account": ["CTO", "CTO"],
            "symbol": ["AAA", "BBB"],
            "action": ["BUY", "BUY"],
            "quantity": [10.0, 5.0],
            "price": [10.0, 20.0],
            "currency": ["EUR", "EUR"],
            "fees": [0.0, 0.0],
            "fx_rate": [1.0, 1.0],
            "amount": [None, None],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)

    prices = pl.DataFrame(
        {
            "date": [
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 4),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 4),
                date(2024, 1, 1),
                date(2024, 1, 2),
                date(2024, 1, 3),
                date(2024, 1, 4),
            ],
            "symbol": ["AAA", "AAA", "AAA", "AAA", "BBB", "BBB", "BBB", "BBB", "SPY", "SPY", "SPY", "SPY"],
            "close": [10.0, 11.0, 12.0, 13.0, 20.0, 21.0, 23.0, 24.0, 100.0, 101.0, 102.0, 103.0],
            "currency": ["EUR"] * 12,
        }
    )
    prices.write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    payload = engine.correlation_profile("CTO", start=date(2024, 1, 2), end=date(2024, 1, 4))

    assert payload["symbols"] == ["AAA", "BBB"]
    bbb_stats = next(row for row in payload["symbol_stats"] if row["symbol"] == "BBB")
    assert bbb_stats["sample_size"] == 2
    bbb_self = next(
        cell
        for cell in payload["correlation"]
        if cell["row_symbol"] == "BBB" and cell["column_symbol"] == "BBB"
    )
    assert bbb_self["sample_size"] == 2
    assert bbb_self["value"] == pytest.approx(1.0, rel=1e-9)

    excess_payload = engine.correlation_profile(
        "CTO",
        start=date(2024, 1, 2),
        end=date(2024, 1, 4),
        return_mode="excess",
    )
    assert excess_payload["return_mode"] == "excess"
    aaa_excess_stats = next(row for row in excess_payload["symbol_stats"] if row["symbol"] == "AAA")
    expected_aaa_excess_returns = [
        (12.0 / 11.0 - 1.0) - (102.0 / 101.0 - 1.0),
        (13.0 / 12.0 - 1.0) - (103.0 / 102.0 - 1.0),
    ]
    assert aaa_excess_stats["mean_return"] == pytest.approx(
        sum(expected_aaa_excess_returns) / len(expected_aaa_excess_returns),
        rel=1e-9,
    )


def test_benchmark_series_has_values(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    series = engine.benchmark_series("CTO", start=date(2024, 1, 1), end=date(2024, 1, 6))
    assert series.height == 6
    assert series.select(pl.col("value").max()).item() > 0


def test_benchmark_series_follows_trade_timing_not_cash_deposits(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    series = engine.benchmark_series("CTO", start=date(2024, 1, 1), end=date(2024, 1, 6))

    day5 = series.filter(pl.col("date") == pl.lit(date(2024, 1, 5))).to_dicts()[0]
    day6 = series.filter(pl.col("date") == pl.lit(date(2024, 1, 6))).to_dicts()[0]

    assert day5["external_flow"] == 0.0
    assert day6["external_flow"] < 0.0


def test_benchmark_series_keeps_opening_shares_when_start_changes(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    full = engine.benchmark_series("CTO", start=date(2024, 1, 1), end=date(2024, 1, 6))
    sliced = engine.benchmark_series("CTO", start=date(2024, 1, 4), end=date(2024, 1, 6))

    assert full.select(pl.col("value").last()).item() == sliced.select(pl.col("value").last()).item()
    assert sliced.select(pl.col("value").first()).item() > 0


def test_holdings_shape(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    holdings = engine.holdings("CTO", as_of=date(2024, 1, 6))
    assert holdings.height == 1
    row = holdings.to_dicts()[0]
    assert row["symbol"] == "AAA"
    assert row["quantity"] == 15.0
    assert row["first_buy_date"] == date(2024, 1, 1)
    assert row["last_trade_date"] == date(2024, 1, 6)


def test_attribution_reconciles_sign(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    result = engine.attribution("CTO", start=date(2024, 1, 1), end=date(2024, 1, 6))
    assert len(result["rows"]) == 1
    assert result["total_contribution_value"] > 0


def test_attribution_keeps_symbols_bought_before_window(isolated_env: None) -> None:
    existing = pl.read_parquet(settings.transactions_parquet)
    extra = normalize_transactions(
        pl.DataFrame(
            {
                "date": [date(2024, 1, 1), date(2024, 1, 1)],
                "account": ["CTO", "CTO"],
                "symbol": ["", "BBB"],
                "action": ["DEPOSIT", "BUY"],
                "quantity": [0.0, 4.0],
                "price": [0.0, 20.0],
                "currency": ["EUR", "EUR"],
                "fees": [0.0, 0.0],
                "fx_rate": [1.0, 1.0],
                "amount": [100.0, None],
            }
        )
    )
    pl.concat([existing, extra], how="vertical_relaxed").write_parquet(settings.transactions_parquet)

    prices = pl.read_csv(settings.prices_path, try_parse_dates=True)
    extra_prices = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 3), date(2024, 1, 4), date(2024, 1, 5), date(2024, 1, 6)],
            "symbol": ["BBB", "BBB", "BBB", "BBB", "BBB", "BBB"],
            "close": [20.0, 21.0, 22.0, 23.0, 24.0, 25.0],
            "currency": ["EUR"] * 6,
        }
    )
    pl.concat([prices, extra_prices], how="vertical_relaxed").write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    result = engine.attribution("CTO", start=date(2024, 1, 4), end=date(2024, 1, 6))

    bbb_row = next(row for row in result["rows"] if row["symbol"] == "BBB")
    assert bbb_row["contribution_value"] > 0.0
    assert bbb_row["contribution_pct"] > 0.0


def test_symbol_filters_apply_to_metrics_and_benchmark(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    metrics = engine.metrics(
        "CTO",
        start=date(2024, 1, 1),
        end=date(2024, 1, 6),
        include_symbols=["AAA"],
    )
    benchmark = engine.benchmark_series(
        "CTO",
        start=date(2024, 1, 1),
        end=date(2024, 1, 6),
        include_symbols=["AAA"],
    )

    assert metrics["twr"] != 0.0
    assert benchmark.select(pl.col("value").last()).item() > 0.0


def test_risk_profile_compares_portfolio_and_benchmark(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    payload = engine.risk_profile("CTO", start=date(2024, 1, 1), end=date(2024, 1, 6), benchmark_symbol="SPY")

    assert payload["portfolio"]["sample_size"] == 4
    assert payload["benchmark_stats"]["sample_size"] == 4
    assert payload["portfolio"]["std_dev"] >= 0.0
    assert payload["portfolio"]["tail"][0]["confidence"] == pytest.approx(0.95)
    assert payload["portfolio"]["tail"][0]["normal_tvar"] >= payload["portfolio"]["tail"][0]["normal_var"]
    assert payload["histogram"]
    assert sum(row["portfolio_count"] for row in payload["histogram"]) == 4


def test_portfolio_changes_detects_resizing(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    payload = engine.portfolio_changes("CTO", start=date(2024, 1, 1), end=date(2024, 1, 6))

    assert payload["rows"]
    assert payload["rows"][0]["symbol"] == "AAA"


def test_portfolio_composition_has_snapshots(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    payload = engine.portfolio_composition("CTO", start=date(2024, 1, 4), end=date(2024, 1, 6))

    assert payload["rows"]
    assert payload["start_snapshot"][0]["symbol"] == "AAA"
    assert payload["end_snapshot"][0]["weight"] == pytest.approx(1.0)


def test_portfolio_activity_returns_buys_and_sells(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    payload = engine.portfolio_activity("CTO", start=date(2024, 1, 1), end=date(2024, 1, 6))

    assert len(payload["rows"]) == 3
    assert payload["rows"][0]["action"] in {"BUY", "SELL"}


def test_portfolio_empty_account_returns_zeros(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    series = engine.portfolio_series("PEA", start=date(2024, 1, 1), end=date(2024, 1, 3))
    assert series.select(pl.col("value").sum()).item() == 0.0


def test_portfolio_series_pea_uses_paris_suffix_prices(isolated_env: None) -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 1)],
            "account": ["PEA", "PEA"],
            "symbol": ["", "C50"],
            "action": ["DEPOSIT", "BUY"],
            "quantity": [0.0, 10.0],
            "price": [0.0, 100.0],
            "currency": ["EUR", "EUR"],
            "fees": [0.0, 0.0],
            "fx_rate": [1.0, 1.0],
            "amount": [1000.0, None],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)

    pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 3)],
            "symbol": ["C50.PA", "C50.PA", "C50.PA"],
            "close": [100.0, 110.0, 120.0],
            "currency": ["EUR", "EUR", "EUR"],
        }
    ).write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    series = engine.portfolio_series("PEA", start=date(2024, 1, 1), end=date(2024, 1, 3))

    assert series.filter(pl.col("date") == pl.lit(date(2024, 1, 2))).select("daily_return").item() == pytest.approx(0.1, rel=1e-9)
    assert series.select(pl.col("value").last()).item() == pytest.approx(1200.0, rel=1e-9)


def test_benchmark_series_pea_uses_paris_suffix_prices(isolated_env: None) -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 1)],
            "account": ["PEA", "PEA"],
            "symbol": ["", "C50"],
            "action": ["DEPOSIT", "BUY"],
            "quantity": [0.0, 10.0],
            "price": [0.0, 100.0],
            "currency": ["EUR", "EUR"],
            "fees": [0.0, 0.0],
            "fx_rate": [1.0, 1.0],
            "amount": [1000.0, None],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)

    pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 3)],
            "symbol": ["C50.PA", "C50.PA", "C50.PA"],
            "close": [100.0, 110.0, 120.0],
            "currency": ["EUR", "EUR", "EUR"],
        }
    ).write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    series = engine.benchmark_series("PEA", benchmark_symbol="C50", start=date(2024, 1, 1), end=date(2024, 1, 3))

    assert series.filter(pl.col("date") == pl.lit(date(2024, 1, 2))).select("daily_return").item() == pytest.approx(0.1, rel=1e-9)
    assert series.select(pl.col("value").last()).item() == pytest.approx(1200.0, rel=1e-9)


def test_total_account_combines_cto_and_pea_series_and_holdings(isolated_env: None) -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 1), date(2024, 1, 1), date(2024, 1, 1)],
            "account": ["CTO", "CTO", "PEA", "PEA"],
            "symbol": ["", "AAA", "", "BBB"],
            "action": ["DEPOSIT", "BUY", "DEPOSIT", "BUY"],
            "quantity": [0.0, 10.0, 0.0, 5.0],
            "price": [0.0, 10.0, 0.0, 20.0],
            "currency": ["EUR", "EUR", "EUR", "EUR"],
            "fees": [0.0, 0.0, 0.0, 0.0],
            "fx_rate": [1.0, 1.0, 1.0, 1.0],
            "amount": [100.0, None, 100.0, None],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)

    pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 2), date(2024, 1, 1), date(2024, 1, 2)],
            "symbol": ["AAA", "AAA", "BBB", "BBB"],
            "close": [10.0, 11.0, 20.0, 22.0],
            "currency": ["EUR", "EUR", "EUR", "EUR"],
        }
    ).write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    cto = engine.portfolio_series("CTO", start=date(2024, 1, 1), end=date(2024, 1, 2))
    pea = engine.portfolio_series("PEA", start=date(2024, 1, 1), end=date(2024, 1, 2))
    total = engine.portfolio_series("TOTAL", start=date(2024, 1, 1), end=date(2024, 1, 2))
    holdings = engine.holdings("TOTAL", as_of=date(2024, 1, 2))

    assert total.select(pl.col("value").last()).item() == pytest.approx(
        cto.select(pl.col("value").last()).item() + pea.select(pl.col("value").last()).item(),
        rel=1e-9,
    )
    assert {row["symbol"] for row in holdings.to_dicts()} == {"AAA", "BBB"}


def test_portfolio_summary_returns_positions_and_cash_breakdown(
    isolated_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 1), date(2024, 1, 2)],
            "account": ["CTO", "CTO", "CTO"],
            "symbol": ["", "AAA", "EUR.USD"],
            "action": ["DEPOSIT", "BUY", "SELL"],
            "quantity": [0.0, 5.0, 10.0],
            "price": [0.0, 10.0, 1.2],
            "currency": ["EUR", "EUR", "USD"],
            "fees": [0.0, 0.0, 0.0],
            "fx_rate": [1.0, 1.0, 1.0],
            "amount": [100.0, None, 0.0],
        }
    )
    normalize_transactions(raw).write_parquet(settings.transactions_parquet)
    positions = pl.DataFrame(
        {
            "date": [date(2024, 1, 6)],
            "account": ["CTO"],
            "account_id": ["U1"],
            "symbol": ["AAA"],
            "quantity": [5.0],
            "mark_price": [11.0],
            "market_value": [55.0],
            "currency": ["EUR"],
        }
    )
    positions.write_parquet(settings.positions_parquet)
    positions.write_parquet(settings.positions_current_parquet)

    def fake_fx_rate(from_currency: str, to_currency: str, _cache: dict[tuple[str, str], float]) -> float:
        if from_currency == to_currency:
            return 1.0
        if from_currency == "EUR" and to_currency == "USD":
            return 2.0
        if from_currency == "USD" and to_currency == "EUR":
            return 0.5
        raise AssertionError(f"Unexpected FX pair {from_currency}->{to_currency}")

    monkeypatch.setattr("app.analytics.engine._live_fx_rate", fake_fx_rate)

    engine = AnalyticsEngine()
    payload = engine.portfolio_summary("CTO")

    assert payload["positions_value_eur"] == 55.0
    assert payload["positions_value_usd"] == 110.0
    assert payload["cash_value_eur"] == pytest.approx(46.0)
    assert payload["cash_value_usd"] == pytest.approx(92.0)
    assert payload["total_value_eur"] == pytest.approx(101.0)
    assert payload["total_value_usd"] == pytest.approx(202.0)
    assert payload["cash_rows"][0]["currency"] == "EUR"


def test_current_mark_is_never_backfilled_into_history(
    isolated_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current_mark = pl.DataFrame(
        {
            "date": [date(2024, 1, 6)],
            "account": ["CTO"],
            "account_id": ["U1"],
            "symbol": ["MISSING"],
            "quantity": [2.0],
            "mark_price": [123.45],
            "market_value": [246.90],
            "currency": ["EUR"],
        }
    )
    current_mark.write_parquet(settings.positions_current_parquet)

    engine = AnalyticsEngine()
    empty_prices = pl.DataFrame({"date": [], "symbol": [], "close": []})
    monkeypatch.setattr(engine, "_local_prices_for_symbols", lambda *_args: empty_prices)
    monkeypatch.setattr(engine, "_fetch_yfinance_history", lambda *_args: empty_prices)
    monkeypatch.setattr(engine, "_fetch_yahoo_chart_history", lambda *_args: empty_prices)

    prices = engine._prices_for_symbols(
        ["MISSING"],
        date(2024, 1, 1),
        date(2024, 1, 6),
        account="CTO",
    )

    assert prices.is_empty()


def test_analytics_module_split_preserves_economic_hash(isolated_env: None) -> None:
    engine = AnalyticsEngine()
    series = engine.portfolio_series(
        "CTO",
        start=date(2024, 1, 1),
        end=date(2024, 1, 6),
    )
    metrics = engine.metrics(
        "CTO",
        start=date(2024, 1, 1),
        end=date(2024, 1, 6),
    )
    payload = {
        "series": series.to_dicts(),
        "metrics": metrics,
    }
    economic_hash = hashlib.sha256(
        json.dumps(payload, default=str, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    assert economic_hash == "56ee2d92045c3ce7c91607f8d36756fe0f0308dc63791e2d389df0a64b04435c"


def test_fallback_is_visible_and_typed(
    isolated_env: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fail_download(**_kwargs: object) -> None:
        raise OSError("provider offline")

    monkeypatch.setattr(engine_module, "yf", SimpleNamespace(download=fail_download))
    engine = AnalyticsEngine()
    engine.fallback_lineage.clear()

    prices = engine._fetch_yfinance_history(
        ["AAA"],
        date(2024, 1, 1),
        date(2024, 1, 6),
    )
    contract = engine.fallback_contract()

    assert prices.is_empty()
    assert contract["status"] == "degraded"
    assert contract["fallback_count"] == 1
    assert contract["events"] == [
        {
            "source": "yfinance",
            "error_type": "PriceProviderUnavailableError",
            "cause_type": "OSError",
            "cause": "provider offline",
            "fallback": "yahoo-chart",
            "degraded": True,
            "observed_at": contract["events"][0]["observed_at"],
        }
    ]
    engine.fallback_lineage.clear()


def test_engine_uses_demo_transactions_only_when_real_sources_are_empty(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "transactions_parquet", tmp_path / "transactions.parquet")
    monkeypatch.setattr(settings, "sample_transactions_parquet", tmp_path / "transactions_sample.parquet")
    monkeypatch.setattr(settings, "ibkr_transactions_parquet", tmp_path / "transactions_ibkr.parquet")
    monkeypatch.setattr(settings, "positions_parquet", tmp_path / "positions_history.parquet")
    monkeypatch.setattr(settings, "positions_current_parquet", tmp_path / "positions_current.parquet")
    monkeypatch.setattr(settings, "prices_path", tmp_path / "prices.csv")

    normalize_transactions(
        pl.DataFrame(
            {
                "date": [date(2024, 1, 1), date(2024, 1, 2)],
                "account": ["CTO", "CTO"],
                "symbol": ["", "AAA"],
                "action": ["DEPOSIT", "BUY"],
                "quantity": [0.0, 1.0],
                "price": [0.0, 10.0],
                "currency": ["EUR", "EUR"],
                "fees": [0.0, 0.0],
                "fx_rate": [1.0, 1.0],
                "amount": [100.0, None],
                "source": ["DEMO", "DEMO"],
            }
        )
    ).write_parquet(settings.sample_transactions_parquet)

    pl.DataFrame(
        {
            "date": [date(2024, 1, 1), date(2024, 1, 2)],
            "symbol": ["AAA", "AAA"],
            "close": [10.0, 10.0],
            "currency": ["EUR", "EUR"],
        }
    ).write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    assert engine.account_bounds("CTO").start == date(2024, 1, 1)

    normalize_transactions(
        pl.DataFrame(
            {
                "date": [date(2025, 1, 1), date(2025, 1, 2)],
                "account": ["CTO", "CTO"],
                "symbol": ["", "BBB"],
                "action": ["DEPOSIT", "BUY"],
                "quantity": [0.0, 2.0],
                "price": [0.0, 20.0],
                "currency": ["EUR", "EUR"],
                "fees": [0.0, 0.0],
                "fx_rate": [1.0, 1.0],
                "amount": [500.0, None],
            }
        )
    ).write_parquet(settings.transactions_parquet)

    pl.DataFrame(
        {
            "date": [date(2025, 1, 1), date(2025, 1, 2)],
            "symbol": ["BBB", "BBB"],
            "close": [20.0, 20.0],
            "currency": ["EUR", "EUR"],
        }
    ).write_csv(settings.prices_path)

    engine = AnalyticsEngine()
    bounds = engine.account_bounds("CTO")
    assert bounds.start == date(2025, 1, 1)
