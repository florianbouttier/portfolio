"""Historical EUR per USD from completed Yahoo EURUSD=X bars."""

from __future__ import annotations

import json
from bisect import bisect_right
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from decimal import Decimal, DecimalException
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
# Minutes per bar, retention in days, maximum days per request.
INTERVALS = ((1, 30, 7), (5, 60, 30), (60, 730, 180))


def _earliest_close(stamp: int, step: int) -> int:
    """Require the most recent complete interval, except during the weekend gap."""
    completed = stamp // step * step
    local = datetime.fromtimestamp(completed, LONDON)
    friday = local - timedelta(days=(local.weekday() - 4) % 7)
    cutoff = friday.replace(hour=22, minute=0, second=0)
    # Yahoo's FX week resumes at London midnight on Monday. Require a recent
    # Friday quote, including across weekends when the UTC offset changes.
    if cutoff <= local < cutoff + timedelta(hours=50):
        return int(cutoff.timestamp())
    return completed


def _bars(start: int, end: int, minutes: int) -> dict[int, Decimal]:
    interval = f"{minutes}m"
    request = Request(
        "https://query1.finance.yahoo.com/v8/finance/chart/EURUSD%3DX"
        f"?interval={interval}&period1={start}&period2={end}",
        headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"},
    )
    with urlopen(request, timeout=10) as response:
        chart = json.load(response, parse_float=Decimal)["chart"]
    if chart.get("error"):
        raise ValueError
    (result,) = chart["result"]
    meta = result["meta"]
    if (meta["symbol"], meta["currency"], meta["instrumentType"]) != ("EURUSD=X", "USD", "CURRENCY"):
        raise ValueError
    if meta["dataGranularity"] not in ({interval, "1h"} if minutes == 60 else {interval}):
        raise ValueError
    (quote,) = result["indicators"]["quote"]
    closes = {}
    for ts, price in zip(result["timestamp"], quote["close"], strict=True):
        if type(ts) is not int or ts % (minutes * 60) or price is None:
            continue
        if type(price) not in (int, Decimal) or not Decimal(price).is_finite() or price <= 0:
            raise ValueError
        completed = ts + minutes * 60
        if closes.setdefault(completed, price) != price:
            raise ValueError
    return closes


def eur_per_usd(instants: Iterable[datetime]) -> dict[datetime, Decimal]:
    """Return all requested rates or fail. Never use live quotes or future closes."""
    now = datetime.now(UTC)
    requested = {}
    for instant in instants:
        if instant.utcoffset() is None or instant.astimezone(UTC) > now:
            raise ValueError("Un instant passé avec fuseau est requis pour le change.")
        stamp = int(instant.timestamp())
        if requested.setdefault(instant, stamp) != stamp:
            raise ValueError("Heure locale ambiguë. Utiliser les instants UTC.")

    found = {}
    for minutes, retention, days in INTERVALS:
        step = minutes * 60
        earliest = int((now - timedelta(days=retention)).timestamp())
        pending = sorted(set(requested.values()) - found.keys())
        while pending:
            # Round requests to public hour boundaries. Only the local lookup
            # needs the precise execution second.
            start = (_earliest_close(pending[0], step) - step) // 3600 * 3600
            if start < earliest:
                pending.pop(0)
                continue
            split = bisect_right(pending, start + days * 86400)
            batch, pending = pending[:split], pending[split:]
            end = min(int(now.timestamp()), ((batch[-1] + 3599) // 3600) * 3600)
            try:
                bars = _bars(start, end, minutes)
                times = sorted(bars)
                for stamp in batch:
                    index = bisect_right(times, stamp) - 1
                    if index >= 0 and times[index] >= _earliest_close(stamp, step):
                        found[stamp] = Decimal(1) / bars[times[index]]
            except (OSError, DecimalException, KeyError, TypeError, ValueError, AttributeError):
                continue
    if missing := set(requested.values()) - found.keys():
        when = datetime.fromtimestamp(min(missing), UTC).isoformat()
        raise ValueError(f"Taux EUR/USD invérifiable au {when}.")
    return {instant: found[stamp] for instant, stamp in requested.items()}
