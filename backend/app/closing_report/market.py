"""Completed NYSE sessions and unadjusted S&P 500 price-index closes."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import exchange_calendars as xcals

NEW_YORK = ZoneInfo("America/New_York")


def is_session(day: date) -> bool:
    return xcals.get_calendar("XNYS").is_session(day)


def close_time(day: date) -> datetime:
    """Regular-market close in UTC, including shortened sessions."""
    return xcals.get_calendar("XNYS").session_close(day).to_pydatetime().astimezone(UTC)


def sessions(day: date | None, now: datetime) -> tuple[date, date]:
    """Return consecutive trading dates without silently shifting an explicit request."""
    if now.utcoffset() is None:
        raise ValueError("L’heure de contrôle doit préciser son fuseau.")
    calendar = xcals.get_calendar("XNYS")
    if day is None:
        day = calendar.date_to_session(now.astimezone(NEW_YORK).date(), direction="previous").date()
        if now < close_time(day):
            day = calendar.previous_session(day).date()
    elif not calendar.is_session(day) or now < close_time(day):
        raise ValueError("La date demandée ne correspond pas à une séance américaine clôturée.")
    return calendar.previous_session(day).date(), day


def _price(value: object) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, Decimal)):
        raise TypeError("Clôture du S&P 500 absente ou invalide.")
    number = Decimal(value)
    if not number.is_finite() or number < Decimal("0.01"):
        raise ValueError("Clôture du S&P 500 invalide.")
    return number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def sp500_closes(start: date, end: date) -> tuple[Decimal, Decimal]:
    """Fetch ^GSPC in USD for two consecutive sessions."""
    if xcals.get_calendar("XNYS").previous_session(end).date() != start:
        raise ValueError("Les deux séances doivent être consécutives.")
    return _sp500_range(start, end)


def sp500_at(t1: datetime, t2: datetime) -> tuple[Decimal, Decimal]:
    """Use the last completed NYSE session at each instant, even if both map to one close."""
    if t1.utcoffset() is None or t2.utcoffset() is None or t1.astimezone(UTC) >= t2.astimezone(UTC):
        raise ValueError("Deux instants chronologiques avec fuseau sont requis.")
    return _sp500_range(sessions(None, t1)[1], sessions(None, t2)[1])


def _sp500_range(start: date, end: date) -> tuple[Decimal, Decimal]:
    """Use daily price-index closes only. Reject missing sessions and provisional live bars."""
    if close_time(end) > datetime.now(UTC):
        raise ValueError("La clôture du S&P 500 n’a pas encore eu lieu.")
    expected = xcals.get_calendar("XNYS").sessions_in_range(start, end).date.tolist()
    first = datetime.combine(start, time.min, NEW_YORK)
    until = datetime.combine(end + timedelta(days=1), time.min, NEW_YORK)
    request = Request(
        "https://query1.finance.yahoo.com/v8/finance/chart/%5EGSPC"
        f"?interval=1d&period1={int(first.timestamp())}&period2={int(until.timestamp())}&includePrePost=false",
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
    )
    try:
        with urlopen(request, timeout=10) as response:
            chart = json.load(response, parse_float=Decimal)["chart"]
        if chart.get("error"):
            raise ValueError
        (result,) = chart["result"]
        meta = result["meta"]
        if (meta["symbol"], meta["currency"], meta["instrumentType"], meta["dataGranularity"]) != (
            "^GSPC",
            "USD",
            "INDEX",
            "1d",
        ):
            raise ValueError
        days = [datetime.fromtimestamp(ts, NEW_YORK).date() for ts in result["timestamp"]]
        (quote,) = result["indicators"]["quote"]
        closes = quote["close"]
        if days != expected or not isinstance(closes, list) or len(closes) != len(days):
            raise ValueError
        prices = [_price(value) for value in closes]
        return prices[0], prices[-1]
    except (OSError, InvalidOperation, KeyError, TypeError, ValueError, OverflowError, AttributeError):
        raise ValueError(
            f"Clôtures du S&P 500 invérifiables pour les séances du {start} et du {end}."
        ) from None
