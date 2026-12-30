"""Synthetic, date-specific regular closes for a provisional portfolio."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
from urllib.parse import parse_qs, urlsplit

import pytest
from app.closing_report import market

EVE = date(2025, 12, 24)


def feed(ticker, currency, venue, zone, closed, price):
    end = int(datetime.fromisoformat(closed).timestamp())
    return {
        "meta": {
            "symbol": ticker,
            "currency": currency,
            "exchangeName": venue,
            "exchangeTimezoneName": zone,
            "instrumentType": "ETF" if currency == "EUR" else "EQUITY",
            "dataGranularity": "1d",
            "regularMarketTime": end,
            "regularMarketPrice": 500,
            "postMarketPrice": 800,
        },
        "timestamp": [end - 3600],
        "indicators": {"quote": [{"close": [price]}], "adjclose": [{"adjclose": [1]}]},
    }


@pytest.fixture
def prices(monkeypatch):
    responses = {
        "TEST": feed("TEST", "USD", "NMS", "America/New_York", "2025-12-24T18:00Z", 120),
        "IMEU.AS": feed("IMEU.AS", "EUR", "AMS", "Europe/Amsterdam", "2025-12-24T13:05Z", 45.123),
        "SXR8.DE": feed("SXR8.DE", "EUR", "GER", "Europe/Berlin", "2025-12-23T16:30Z", 600),
    }

    def fake_open(request, timeout):
        url = urlsplit(request.full_url)
        ticker = url.path.rsplit("/", 1)[-1]
        query = parse_qs(url.query)
        assert query["includePrePost"] == ["false"] and query["interval"] == ["1d"]
        start = datetime.fromtimestamp(int(query["period1"][0]), UTC)
        assert start == datetime.fromisoformat(
            {"TEST": "2025-12-24T05:00Z", "SXR8.DE": "2025-12-22T23:00Z", "IMEU.AS": "2025-12-23T23:00Z"}[
                ticker
            ]
        )
        return BytesIO(json.dumps({"chart": {"result": [responses[ticker]]}}).encode())

    monkeypatch.setattr(market, "urlopen", fake_open)
    return responses


def test_last_completed_local_sessions_for_early_nyse_close(prices):
    assert market.stock_closes(EVE, {"TEST": "USD", "SXR8": "EUR", "IMEU": "EUR"}) == {
        "TEST": Decimal(120),
        "SXR8": Decimal(600),
        "IMEU": Decimal("45.123"),
    }


@pytest.mark.parametrize(
    "key, value",
    [
        ("symbol", "IMEU"),
        ("currency", "USD"),
        ("exchangeName", "GER"),
        ("exchangeTimezoneName", "America/New_York"),
        ("instrumentType", "EQUITY"),
        ("dataGranularity", "1m"),
        ("regularMarketTime", None),
        ("regularMarketTime", int(datetime.fromisoformat("2025-12-24T13:04:59Z").timestamp())),
    ],
)
def test_inconsistent_or_unfinished_series_fails(prices, key, value):
    prices["IMEU.AS"]["meta"][key] = value
    with pytest.raises(ValueError):
        market.stock_closes(EVE, {"IMEU": "EUR"})


@pytest.mark.parametrize("seconds", [-86400, 86400])
def test_neither_stale_nor_future_bars_allowed(prices, seconds):
    prices["TEST"]["timestamp"][0] += seconds
    with pytest.raises(ValueError):
        market.stock_closes(EVE, {"TEST": "USD"})


@pytest.mark.parametrize("values", [[0], [None], [False], [], [100, 101]])
def test_invalid_closes_do_not_use_live_or_adjusted_price(prices, values):
    prices["TEST"]["indicators"]["quote"][0]["close"] = values
    with pytest.raises(ValueError):
        market.stock_closes(EVE, {"TEST": "USD"})


@pytest.mark.parametrize("unknown", [{"OTHER": "EUR"}, {"SXR8": "USD"}, {"TEST": "CAD"}, {"A?x": "USD"}])
def test_unknown_listings_never_use_a_bare_symbol(monkeypatch, unknown):
    monkeypatch.setattr(market, "urlopen", lambda *a, **k: pytest.fail("Unexpected data request"))
    assert market.stock_closes(EVE, {}) == {}
    with pytest.raises(ValueError):
        market.stock_closes(EVE, unknown)
