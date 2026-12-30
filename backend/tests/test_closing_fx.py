"""Synthetic, offline rate history for the private closing report."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from io import BytesIO
from urllib.parse import parse_qs, urlsplit
from zoneinfo import ZoneInfo

import pytest
from app.closing_report import fx

PARIS = ZoneInfo("Europe/Paris")
NOW = datetime(2026, 12, 30, 12, tzinfo=UTC)
MIDNIGHT = datetime(2026, 12, 29, tzinfo=PARIS)
FILL = MIDNIGHT.replace(hour=9, minute=4, second=49)


@pytest.fixture(autouse=True)
def isolated_market_data(monkeypatch, tmp_path):
    monkeypatch.setattr(fx, "QUOTES", tmp_path)


def feed(monkeypatch, candles, **metadata):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            pytest.fail("Historical FX must not read the wall clock")

    calls = []

    def open_feed(request, timeout):
        url = urlsplit(request.full_url)
        assert url.path.endswith("/EURUSD%3DX")
        query = parse_qs(url.query)
        interval = query["interval"][0]
        start, end = int(query["period1"][0]), int(query["period2"][0])
        assert start < end <= NOW.timestamp()
        calls.append(interval)
        records = candles.get(interval)
        if records is None:
            raise OSError("provider unavailable")
        rows = [(int(t.timestamp()), p) for t, p in records if start <= t.timestamp() < end]
        result = {
            "meta": {
                "currency": "USD",
                "symbol": "EURUSD=X",
                "instrumentType": "CURRENCY",
                "dataGranularity": "1h" if interval == "60m" else interval,
                **metadata,
            },
            "timestamp": [ts for ts, _ in rows],
            "indicators": {"quote": [{"close": [price for _, price in rows]}]},
        }
        return BytesIO(json.dumps({"chart": {"result": [result]}}).encode())

    monkeypatch.setattr(fx, "datetime", Clock)
    monkeypatch.setattr(fx, "urlopen", open_feed)
    return calls


def test_inverse_fixed_resolution_and_completed_quotes(monkeypatch):
    calls = feed(
        monkeypatch,
        {
            "60m": [(MIDNIGHT - timedelta(hours=1), 1.25), (MIDNIGHT, 2)],
            "1m": [(FILL.replace(minute=3, second=0), 1.6), (FILL.replace(second=0), 1.5)],
        },
    )
    assert fx.eur_per_usd(iter([FILL, MIDNIGHT, FILL])) == {MIDNIGHT: Decimal("0.8"), FILL: Decimal("0.625")}
    assert calls == ["60m", "1m"]


def test_replay_does_not_substitute_a_coarser_fill_rate(monkeypatch):
    calls = feed(monkeypatch, {"1m": [(FILL.replace(minute=3, second=0), 1.6)]})
    assert fx.eur_per_usd([FILL])[FILL] == Decimal("0.625")
    assert calls == ["1m"]
    calls = feed(monkeypatch, {"60m": [(FILL.replace(hour=8, minute=0, second=0), 2)]})
    assert fx.eur_per_usd([FILL])[FILL] == Decimal("0.625")
    assert not calls
    with pytest.raises(ValueError):
        fx.eur_per_usd([FILL + timedelta(minutes=1)])
    assert calls == ["1m"]


def test_midnight_granularity_independent_of_archive_age(monkeypatch):
    older = MIDNIGHT - timedelta(days=364)
    calls = feed(
        monkeypatch, {"60m": [(older - timedelta(hours=1), 2), (MIDNIGHT - timedelta(hours=1), 1.25)]}
    )
    assert fx.eur_per_usd([older, MIDNIGHT]) == {older: Decimal("0.5"), MIDNIGHT: Decimal("0.8")}
    assert calls == ["60m", "60m"]


@pytest.mark.parametrize("month,day", [(3, 30), (10, 26)])
def test_monday_midnight_across_dst_uses_friday_then_requires_reopening(monkeypatch, month, day):
    monday = datetime(2026, month, day, tzinfo=PARIS)
    friday = monday - timedelta(days=2, hours=2)
    feed(monkeypatch, {"60m": [(friday, 1.25)]})
    assert fx.eur_per_usd([monday])[monday] == Decimal("0.8")
    with pytest.raises(ValueError, match="invérifiable"):
        fx.eur_per_usd([monday + timedelta(hours=2)])


@pytest.mark.parametrize("price", [None, 0, -1, True, float("nan"), "1.25"])
def test_reject_invalid_or_stale_quote_for_any_requested_instant(monkeypatch, price):
    feed(
        monkeypatch,
        {
            "60m": [(MIDNIGHT - timedelta(hours=1), 1.25)],
            "1m": [
                (FILL.replace(minute=2, second=0), 1.6),
                (FILL.replace(minute=3, second=0), price),
            ],
        },
    )
    with pytest.raises(ValueError, match="invérifiable"):
        fx.eur_per_usd([MIDNIGHT, FILL])


@pytest.mark.parametrize(
    "key, value",
    [
        ("symbol", "USDEUR=X"),
        ("currency", "EUR"),
        ("instrumentType", "INDEX"),
        ("dataGranularity", "1d"),
    ],
)
def test_reject_wrong_market_data(monkeypatch, key, value):
    feed(monkeypatch, {"60m": [(MIDNIGHT - timedelta(hours=1), 1.25)]}, **{key: value})
    with pytest.raises(ValueError):
        fx.eur_per_usd([MIDNIGHT])


def test_invalid_or_empty_input_never_fetches(monkeypatch):
    calls = feed(monkeypatch, {})
    assert fx.eur_per_usd([]) == {}
    with pytest.raises(ValueError):
        fx.eur_per_usd([MIDNIGHT.replace(tzinfo=None)])
    assert calls == []
