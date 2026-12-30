"""Calendar and market-data controls. No network or account access."""

import json
from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO

import pytest
from app.closing_report import market

START = date(2025, 3, 7)
END = date(2025, 3, 10)


def test_daylight_saving_and_morning_revisit():
    assert market.close_time(START) == datetime(2025, 3, 7, 21, tzinfo=UTC)
    assert market.close_time(END) == datetime(2025, 3, 10, 20, tzinfo=UTC)
    assert market.sessions(None, datetime.fromisoformat("2025-03-10T20:59:59+01:00"))[1] == START
    for now in ("2025-03-10T21:00:00+01:00", "2025-03-11T07:00:00+01:00"):
        assert market.sessions(None, datetime.fromisoformat(now)) == (START, END)


def test_early_close_holiday_and_weekend():
    pair = (date(2025, 11, 26), date(2025, 11, 28))
    for now in ("2025-11-28T13:00:00-05:00", "2025-11-30T06:30:00+01:00"):
        assert market.sessions(None, datetime.fromisoformat(now)) == pair
    before = datetime.fromisoformat("2025-11-28T12:59:59-05:00")
    assert market.sessions(None, before)[1] == pair[0]
    with pytest.raises(ValueError):
        market.sessions(pair[1], before)
    with pytest.raises(ValueError):
        market.sessions(date(2025, 11, 27), before)
    with pytest.raises(ValueError):
        market.sessions(None, before.replace(tzinfo=None))


def simulated_feed(monkeypatch, **overrides):
    result = {
        "meta": {"currency": "USD", "symbol": "^GSPC", "instrumentType": "INDEX", "dataGranularity": "1d"},
        "timestamp": [
            int(datetime(d.year, d.month, d.day, 9, 30, tzinfo=market.NEW_YORK).timestamp())
            for d in (START, END)
        ],
        "indicators": {"quote": [{"close": [100.1399999, 101]}], "adjclose": [{"adjclose": [10, 20]}]},
    }
    result.update(overrides)

    def fake_open(request, timeout):
        assert "%5EGSPC" in request.full_url and "includePrePost=false" in request.full_url
        return BytesIO(json.dumps({"chart": {"result": [result]}}).encode())

    monkeypatch.setattr(market, "urlopen", fake_open)
    return result


def test_price_index_only_and_adjacent_sessions(monkeypatch):
    result = simulated_feed(monkeypatch)
    assert market.sp500_closes(START, END) == (Decimal("100.14"), Decimal("101.00"))
    with pytest.raises(ValueError):
        market.sp500_closes(date(2025, 3, 6), END)
    result["timestamp"][1] = result["timestamp"][0]
    with pytest.raises(ValueError):
        market.sp500_closes(START, END)


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("symbol", "SPY"),
        ("currency", "EUR"),
        ("instrumentType", "ETF"),
        ("dataGranularity", "1m"),
    ],
)
def test_reject_wrong_market_series(monkeypatch, key, value):
    result = simulated_feed(monkeypatch)
    result["meta"][key] = value
    with pytest.raises(ValueError):
        market.sp500_closes(START, END)


@pytest.mark.parametrize("closes", [[1], [1, None], [0, 1], [1, -3], [True, 4], ["4", 3], [1, float("nan")]])
def test_missing_or_invalid_close_cannot_be_filled(monkeypatch, closes):
    simulated_feed(monkeypatch, indicators={"quote": [{"close": closes}]})
    with pytest.raises(ValueError):
        market.sp500_closes(START, END)


def test_connection_error_does_not_disclose_request_details(monkeypatch):
    def fail(*args, **kwargs):
        raise OSError("private failure")

    monkeypatch.setattr(market, "urlopen", fail)
    with pytest.raises(ValueError) as error:
        market.sp500_closes(START, END)
    assert "private" not in str(error.value)
