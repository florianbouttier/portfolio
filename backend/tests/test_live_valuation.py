from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path

import polars as pl
import pytest

from app.core.config import settings
from app.services.ingest import normalize_transactions
from app.services.live_valuation import (
    _decompose_local_then_fx,
    _fx_rate,
    current_holdings_from_transactions,
    live_portfolio_value,
    portfolio_focus_today,
)


@pytest.fixture()
def isolated_transactions(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    tx_path = tmp_path / "transactions.parquet"
    pos_path = tmp_path / "positions_history.parquet"
    current_pos_path = tmp_path / "positions_current.parquet"
    ibkr_tx_path = tmp_path / "transactions_ibkr.parquet"
    sample_tx_path = tmp_path / "transactions_sample.parquet"
    monkeypatch.setattr(settings, "transactions_parquet", tx_path)
    monkeypatch.setattr(settings, "sample_transactions_parquet", sample_tx_path)
    monkeypatch.setattr(settings, "ibkr_transactions_parquet", ibkr_tx_path)
    monkeypatch.setattr(settings, "positions_parquet", pos_path)
    monkeypatch.setattr(settings, "positions_current_parquet", current_pos_path)

    raw = pl.DataFrame(
        {
            "date": [date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)],
            "account": ["CTO", "CTO", "CTO"],
            "symbol": ["AAPL", "AAPL", "MSFT"],
            "action": ["BUY", "SELL", "BUY"],
            "quantity": [10, 2, 1],
            "price": [200, 210, 400],
            "currency": ["USD", "USD", "USD"],
            "fees": [0, 0, 0],
            "fx_rate": [1, 1, 1],
        }
    )

    normalize_transactions(raw).write_parquet(tx_path)


def test_current_holdings_from_transactions(isolated_transactions: None) -> None:
    holdings = current_holdings_from_transactions(account="CTO")
    rows = {r["symbol"]: r["quantity"] for r in holdings.to_dicts()}
    assert rows["AAPL"] == 8.0
    assert rows["MSFT"] == 1.0


def test_current_holdings_from_transactions_total_combines_accounts(isolated_transactions: None) -> None:
    extra = normalize_transactions(
        pl.DataFrame(
            {
                "date": [date(2026, 1, 1)],
                "account": ["PEA"],
                "symbol": ["C50"],
                "action": ["BUY"],
                "quantity": [3.0],
                "price": [100.0],
                "currency": ["EUR"],
                "fees": [0.0],
                "fx_rate": [1.0],
            }
        )
    )
    pl.concat([pl.read_parquet(settings.transactions_parquet), extra], how="vertical_relaxed").write_parquet(
        settings.transactions_parquet
    )

    holdings = current_holdings_from_transactions(account="TOTAL")
    rows = {(row["account"], row["symbol"]): row["quantity"] for row in holdings.to_dicts()}

    assert rows[("CTO", "AAPL")] == 8.0
    assert rows[("CTO", "MSFT")] == 1.0
    assert rows[("PEA", "C50")] == 3.0


def test_live_portfolio_value_uses_fx(monkeypatch: pytest.MonkeyPatch, isolated_transactions: None) -> None:
    def fake_prices(symbols: list[str]) -> dict[str, float]:
        out: dict[str, float] = {}
        for symbol in symbols:
            if symbol == "AAPL":
                out[symbol] = 250.0
            elif symbol == "MSFT":
                out[symbol] = 450.0
            elif symbol == "USDEUR=X":
                out[symbol] = 0.9
            else:
                out[symbol] = 1.0
        return out

    monkeypatch.setattr("app.services.live_valuation._fetch_last_prices", fake_prices)

    rows, total = live_portfolio_value(base_currency="EUR", account="CTO")
    assert len(rows) == 2

    expected = (8 * 250 * 0.9) + (1 * 450 * 0.9)
    assert total == pytest.approx(expected, rel=1e-9)


def test_portfolio_focus_today_uses_midnight_reference_and_live_quote(
    monkeypatch: pytest.MonkeyPatch,
    isolated_transactions: None,
) -> None:
    positions = pl.DataFrame(
        {
            "date": [date(2026, 1, 3), date(2026, 1, 3)],
            "account": ["CTO", "CTO"],
            "account_id": ["U1", "U1"],
            "symbol": ["AAPL", "MSFT"],
            "quantity": [8.0, 1.0],
            "mark_price": [250.0, 450.0],
            "market_value": [2000.0, 450.0],
            "currency": ["USD", "USD"],
        }
    )
    positions.write_parquet(settings.positions_parquet)
    positions.write_parquet(settings.positions_current_parquet)

    def fake_chart_payloads(_symbols: list[str], start: datetime, end: datetime) -> tuple[pl.DataFrame, dict[str, dict[str, object]]]:
        assert start < end
        ts = datetime(2026, 1, 3, 15, 0, tzinfo=timezone.utc)
        bars = pl.DataFrame(
            {
                "timestamp": [ts, ts, ts, ts],
                "symbol": ["AAPL", "MSFT", "SPY", "USDEUR=X"],
                "close": [110.0, 190.0, 525.0, 1.0],
            }
        ).with_columns(
            pl.col("timestamp").cast(pl.Datetime(time_unit="us", time_zone="UTC")),
            pl.col("symbol").cast(pl.Utf8),
            pl.col("close").cast(pl.Float64),
        )
        meta = {
            "AAPL": {"currency": "USD", "previousClose": 100.0, "regularMarketPrice": 110.0, "regularMarketTime": 1760000000},
            "MSFT": {"currency": "USD", "previousClose": 200.0, "regularMarketPrice": 190.0, "regularMarketTime": 1760000000},
            "SPY": {"currency": "USD", "previousClose": 500.0, "regularMarketPrice": 525.0, "regularMarketTime": 1760000000},
            "USDEUR=X": {"currency": "EUR", "previousClose": 0.9, "regularMarketPrice": 1.0, "regularMarketTime": 1760000000},
        }
        return bars, meta

    monkeypatch.setattr("app.services.live_valuation._fetch_intraday_chart_payloads", fake_chart_payloads)
    monkeypatch.setattr("app.services.live_valuation._fetch_last_prices", lambda _symbols: {})

    payload = portfolio_focus_today(
        account="CTO",
        benchmark_symbol="SPY",
        base_currency="EUR",
        focus_date=date(2026, 1, 3),
    )

    assert payload["focus_date"] == date(2026, 1, 3)
    assert payload["baseline_mode"] == "paris_midnight"
    assert payload["baseline_at"] == "2026-01-02T23:00:00+00:00"
    assert payload["session"] == "closed"
    assert payload["benchmark_local_return"] == pytest.approx((525.0 / 500.0) - 1.0)
    assert payload["benchmark_local_pnl"] == pytest.approx(45.0)
    assert payload["portfolio_return"] == pytest.approx((1070.0 / 900.0) - 1.0)
    assert payload["benchmark_return"] == pytest.approx(((525.0 * 1.0) / (500.0 * 0.9)) - 1.0)
    assert payload["rows"][0]["symbol"] == "AAPL"
    assert payload["local_pnl"] == pytest.approx(63.0)
    assert payload["fx_pnl"] == pytest.approx(107.0)
    assert payload["rows"][0]["local_pnl"] == pytest.approx(72.0)
    assert payload["rows"][0]["fx_pnl"] == pytest.approx(88.0)
    assert payload["currency_rows"][0]["currency"] == "USD"
    assert payload["currency_rows"][0]["pnl"] == pytest.approx(170.0)


def test_portfolio_focus_today_historical_replay_uses_selected_day_prices(
    monkeypatch: pytest.MonkeyPatch,
    isolated_transactions: None,
) -> None:
    positions = pl.DataFrame(
        {
            "date": [date(2026, 1, 3)],
            "account": ["CTO"],
            "account_id": ["U1"],
            "symbol": ["AAPL"],
            "quantity": [8.0],
            "mark_price": [120.0],
            "market_value": [960.0],
            "currency": ["USD"],
        }
    )
    positions.write_parquet(settings.positions_parquet)
    positions.write_parquet(settings.positions_current_parquet)

    midnight_ts = datetime(2026, 1, 2, 23, 0, tzinfo=timezone.utc)
    close_ts = datetime(2026, 1, 3, 21, 0, tzinfo=timezone.utc)

    def fake_chart_payloads(_symbols: list[str], start: datetime, end: datetime) -> tuple[pl.DataFrame, dict[str, dict[str, object]]]:
        assert start == midnight_ts
        assert end == datetime(2026, 1, 3, 23, 0, tzinfo=timezone.utc)
        bars = pl.DataFrame(
            {
                "timestamp": [midnight_ts, close_ts, midnight_ts, close_ts, midnight_ts, close_ts],
                "symbol": ["AAPL", "AAPL", "SPY", "SPY", "USDEUR=X", "USDEUR=X"],
                "close": [100.0, 110.0, 500.0, 510.0, 0.95, 0.96],
            }
        ).with_columns(
            pl.col("timestamp").cast(pl.Datetime(time_unit="us", time_zone="UTC")),
            pl.col("symbol").cast(pl.Utf8),
            pl.col("close").cast(pl.Float64),
        )
        meta = {
            "AAPL": {"currency": "USD", "previousClose": 99.0, "regularMarketPrice": 999.0, "regularMarketTime": 1760000000},
            "SPY": {"currency": "USD", "previousClose": 490.0, "regularMarketPrice": 999.0, "regularMarketTime": 1760000000},
            "USDEUR=X": {"currency": "EUR", "previousClose": 0.94, "regularMarketPrice": 1.2, "regularMarketTime": 1760000000},
        }
        return bars, meta

    monkeypatch.setattr("app.services.live_valuation._fetch_intraday_chart_payloads", fake_chart_payloads)
    monkeypatch.setattr("app.services.live_valuation._fetch_last_prices", lambda _symbols: {})

    payload = portfolio_focus_today(
        account="CTO",
        benchmark_symbol="SPY",
        base_currency="EUR",
        focus_date=date(2026, 1, 3),
    )

    assert payload["session"] == "closed"
    assert payload["rows"][0]["previous_close"] == pytest.approx(100.0)
    assert payload["rows"][0]["current_price"] == pytest.approx(110.0)
    assert payload["rows"][0]["previous_fx"] == pytest.approx(0.95)
    assert payload["rows"][0]["current_fx"] == pytest.approx(0.96)
    assert payload["benchmark_local_return"] == pytest.approx((510.0 / 500.0) - 1.0)
    assert payload["portfolio_return"] == pytest.approx(((8 * 110 * 0.96) / (8 * 100 * 0.95)) - 1.0)


def test_portfolio_focus_today_pea_uses_paris_suffix_for_symbol_and_benchmark(
    monkeypatch: pytest.MonkeyPatch,
    isolated_transactions: None,
) -> None:
    positions = pl.DataFrame(
        {
            "date": [date(2026, 1, 3)],
            "account": ["PEA"],
            "account_id": ["U2"],
            "symbol": ["C50"],
            "quantity": [10.0],
            "mark_price": [150.0],
            "market_value": [1500.0],
            "currency": ["EUR"],
        }
    )
    positions.write_parquet(settings.positions_parquet)
    positions.write_parquet(settings.positions_current_parquet)

    ts = datetime(2026, 1, 3, 15, 0, tzinfo=timezone.utc)

    def fake_bundle(symbol: str, start: datetime, end: datetime) -> tuple[pl.DataFrame, dict[str, object]]:
        assert start < end
        if symbol != "C50.PA":
            return pl.DataFrame({"timestamp": [], "symbol": [], "close": []}), {}

        bars = pl.DataFrame(
            {
                "timestamp": [ts],
                "symbol": ["C50.PA"],
                "close": [153.0],
            }
        ).with_columns(
            pl.col("timestamp").cast(pl.Datetime(time_unit="us", time_zone="UTC")),
            pl.col("symbol").cast(pl.Utf8),
            pl.col("close").cast(pl.Float64),
        )
        meta = {"currency": "EUR", "previousClose": 150.0, "regularMarketPrice": 153.0, "regularMarketTime": 1760000000}
        return bars, meta

    monkeypatch.setattr("app.services.live_valuation._fetch_intraday_chart_bundle_http", fake_bundle)
    monkeypatch.setattr("app.services.live_valuation._fetch_last_prices", lambda _symbols: {})

    payload = portfolio_focus_today(
        account="PEA",
        benchmark_symbol="C50",
        base_currency="EUR",
        focus_date=date(2026, 1, 3),
    )

    assert payload["rows"][0]["symbol"] == "C50"
    assert payload["rows"][0]["current_price"] == pytest.approx(153.0)
    assert payload["rows"][0]["local_return_pct"] == pytest.approx(0.02)
    assert payload["benchmark_local_return"] == pytest.approx(0.02)


def test_decompose_local_then_fx_is_exact() -> None:
    result = _decompose_local_then_fx(
        quantity=10.0,
        previous_price=100.0,
        current_price=110.0,
        previous_fx=0.9,
        current_fx=1.0,
    )

    assert result["previous_value"] == pytest.approx(900.0)
    assert result["local_pnl"] == pytest.approx(90.0)
    assert result["fx_pnl"] == pytest.approx(110.0)
    assert result["pnl"] == pytest.approx(200.0)
    assert result["current_value"] == pytest.approx(1100.0)


def test_fx_rate_falls_back_to_persisted_cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    (cache_dir / "fx_rates.json").write_text('{"USD->EUR": 0.92, "EUR->USD": 1.0869565217}')

    def fail_fetch(_symbols: list[str]) -> dict[str, float]:
        raise ValueError("offline")

    def fail_frankfurter(_from: str, _to: str) -> float:
        raise ValueError("offline")

    monkeypatch.setattr("app.services.live_valuation._fetch_last_prices", fail_fetch)
    monkeypatch.setattr("app.services.live_valuation._fx_rate_frankfurter", fail_frankfurter)

    assert _fx_rate("USD", "EUR", {}) == pytest.approx(0.92)
