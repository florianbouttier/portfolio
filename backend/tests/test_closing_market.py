"""Calendar and market-data controls. No network or account access."""

import json
from datetime import UTC, date, datetime, timedelta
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


def simulated_feed(monkeypatch, *, days=(START, END), **overrides):
    result = {
        "meta": {
            "currency": "USD",
            "symbol": "^GSPC",
            "instrumentType": "INDEX",
            "dataGranularity": "1d",
            "regularMarketTime": int(market.close_time(days[-1]).timestamp()),
        },
        "timestamp": [
            int(datetime(d.year, d.month, d.day, 9, 30, tzinfo=market.NEW_YORK).timestamp()) for d in days
        ],
        "indicators": {"quote": [{"close": [100.1399999, 101]}], "adjclose": [{"adjclose": [10, 20]}]},
    }
    result.update(overrides)

    def fake_open(request, timeout):
        assert "%5EGSPC" in request.full_url and "includePrePost=false" in request.full_url
        return BytesIO(json.dumps({"chart": {"result": [result]}}).encode())

    monkeypatch.setattr(market, "urlopen", fake_open)
    return result


@pytest.mark.parametrize(
    ("t1", "t2", "first", "last"),
    [
        ("2025-03-08T00:00+01:00", "2025-03-15T00:00+01:00", START, date(2025, 3, 14)),
        ("2025-03-01T00:00+01:00", "2025-04-01T00:00+02:00", date(2025, 2, 28), date(2025, 3, 31)),
    ],
)
def test_week_and_month_at_paris_midnight(monkeypatch, t1, t2, first, last):
    # No NYSE holiday in this interval. Both New York and Paris change clocks in March.
    days = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    days = [day for day in days if day.weekday() < 5]
    feed = simulated_feed(monkeypatch, days=days)
    feed["indicators"]["quote"][0]["close"] = [100] + [104] * (len(days) - 2) + [105]
    times = datetime.fromisoformat(t1), datetime.fromisoformat(t2)
    assert market.sp500_at(*times) == (Decimal("100.00"), Decimal("105.00"))
    del feed["timestamp"][1]
    del feed["indicators"]["quote"][0]["close"][1]
    with pytest.raises(ValueError):
        market.sp500_at(*times)


def test_holiday_and_early_close_do_not_look_ahead(monkeypatch):
    wednesday, friday = date(2025, 11, 26), date(2025, 11, 28)
    holiday = datetime.fromisoformat("2025-11-27T21:00:00Z")
    close = datetime.fromisoformat("2025-11-28T13:00:00-05:00")
    feed = simulated_feed(monkeypatch, days=[wednesday])
    feed["indicators"]["quote"][0]["close"] = [102.50]
    assert market.sp500_at(holiday, close - timedelta(seconds=1)) == (Decimal("102.50"),) * 2
    simulated_feed(monkeypatch, days=[wednesday, friday])
    assert market.sp500_at(holiday, close) == (Decimal("100.14"), Decimal("101.00"))


def test_reject_naive_and_out_of_order_timestamps(monkeypatch):
    simulated_feed(monkeypatch)
    start, end = market.close_time(START), market.close_time(END)
    for pair in (
        (end, start),
        (start, start),
        (start.replace(tzinfo=None), end),
        (start, end.replace(tzinfo=None)),
    ):
        with pytest.raises(ValueError):
            market.sp500_at(*pair)


def test_completed_session_selection_is_independent_of_machine_clock(monkeypatch):
    start, end = market.close_time(START), market.close_time(END)

    class BeforeClose(datetime):
        @classmethod
        def now(cls, tz=None):
            pytest.fail("Historical sessions must only depend on supplied timestamps")

    simulated_feed(monkeypatch)
    monkeypatch.setattr(market, "datetime", BeforeClose)
    assert market.sp500_at(start, end) == (Decimal("100.14"), Decimal(101))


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
        ("regularMarketTime", None),
        ("regularMarketTime", int(market.close_time(END).timestamp()) - 1),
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
