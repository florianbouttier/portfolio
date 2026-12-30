"""Completed sessions, the S&P 500 price index and regular-session closing prices."""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, time, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from urllib.parse import quote
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

import exchange_calendars as xcals

from app.services.account_symbols import listing_symbol

NEW_YORK = ZoneInfo("America/New_York")

# The live connector gives us a symbol and currency, not the primary listing.
# Unknown EUR listings must never fall back to an unrelated bare US ticker.
_EUR_LISTINGS = {"SXR8": ("IBIS2", "XETR", "GER"), "IMEU": ("AEB", "XAMS", "AMS")}
_US_VENUES = {"NMS", "NGM", "NCM", "NYQ", "ASE", "PCX", "BTS", "BATS"}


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
        raise TypeError("Clôture absente ou invalide.")
    number = Decimal(value)
    if not number.is_finite() or number < Decimal("0.01"):
        raise ValueError("Clôture invalide.")
    return number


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
    expected = xcals.get_calendar("XNYS").sessions_in_range(start, end).date.tolist()
    prices = _daily_closes("^GSPC", "USD", "XNYS", expected, {"INDEX"})
    return (
        prices[0].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
        prices[-1].quantize(Decimal("0.01"), rounding=ROUND_HALF_UP),
    )


def stock_closes(day: date, currencies: dict[str, str]) -> dict[str, Decimal]:
    """Reprice a provisional inventory at the last local close by the NYSE cutoff."""
    cutoff = close_time(day)
    result = {}
    seen = set()
    for symbol, currency in currencies.items():
        if currency == "EUR" and symbol in _EUR_LISTINGS:
            listing, calendar, venue = _EUR_LISTINGS[symbol]
            ticker, venues, instruments = listing_symbol(symbol, listing), {venue}, {"ETF"}
        elif (
            currency == "USD"
            and symbol not in _EUR_LISTINGS
            and re.fullmatch(r"[A-Z]{1,6}([ .-][A-Z])?", symbol)
        ):
            ticker = symbol.replace(" ", "-").replace(".", "-")
            calendar, venues, instruments = "XNYS", _US_VENUES, {"ETF", "EQUITY"}
        else:
            raise ValueError("Place de cotation non identifiée.")
        if ticker in seen:
            raise ValueError("Symbole de cotation ambigu.")
        seen.add(ticker)
        local = xcals.get_calendar(calendar)
        session = local.date_to_session(day, direction="previous")
        if local.session_close(session) > cutoff:
            session = local.previous_session(session)
        (result[symbol],) = _daily_closes(ticker, currency, calendar, [session.date()], instruments, venues)
    return result


def _daily_closes(
    ticker: str,
    currency: str,
    calendar: str,
    expected: list[date],
    instruments: set[str],
    venues: set[str] | None = None,
) -> list[Decimal]:
    exchange = xcals.get_calendar(calendar)
    first = datetime.combine(expected[0], time.min, exchange.tz)
    until = datetime.combine(expected[-1] + timedelta(days=1), time.min, exchange.tz)
    request = Request(
        f"https://query1.finance.yahoo.com/v8/finance/chart/{quote(ticker, safe='')}"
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
        if (
            meta["symbol"] != ticker
            or meta["currency"] != currency
            or meta["instrumentType"] not in instruments
            or meta["dataGranularity"] != "1d"
        ):
            raise ValueError
        if venues is not None and (
            meta["exchangeName"] not in venues or meta["exchangeTimezoneName"] != str(exchange.tz)
        ):
            raise ValueError
        # A daily bar can already exist while the feed still shows intraday prices.
        if (venues is not None or "regularMarketTime" in meta) and (
            datetime.fromtimestamp(meta["regularMarketTime"], UTC) < exchange.session_close(expected[-1])
        ):
            raise ValueError
        days = [datetime.fromtimestamp(ts, exchange.tz).date() for ts in result["timestamp"]]
        (series,) = result["indicators"]["quote"]
        closes = series["close"]
        if days != expected or not isinstance(closes, list) or len(closes) != len(days):
            raise ValueError
        return [_price(value) for value in closes]
    except (OSError, InvalidOperation, KeyError, TypeError, ValueError, OverflowError, AttributeError):
        raise ValueError(f"Clôtures invérifiables du {expected[0]} au {expected[-1]}.") from None
