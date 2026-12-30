"""Historical EUR per USD from completed Yahoo EURUSD=X bars."""

from __future__ import annotations

import json
import os
import tempfile
from bisect import bisect_right
from collections.abc import Iterable
from datetime import datetime, timedelta
from decimal import Decimal, DecimalException
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
# Only public minute closes, never an order, balance or broker identifier.
QUOTES = Path.home() / "Library/Application Support/AlphaRank/market/EURUSD"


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


def _minute_close(stamp: int) -> Decimal:
    """Pin each public fill-time quote before the provider rolls off its 1m history."""
    close = stamp // 60 * 60
    path = QUOTES / f"{close}.json"
    if not path.exists():
        hour = (close - 60) // 3600 * 3600
        # The time sent to the public provider is rounded to an entire hour.
        bars = _bars(hour, hour + 3600, 1)
        if close not in bars:
            raise ValueError("Clôture minute du change indisponible.")
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as out:
            tmp = Path(out.name)
            try:
                json.dump({"close": close, "EURUSD": str(bars[close])}, out)
                out.close()
                try:
                    os.link(tmp, path)
                except FileExistsError:
                    pass  # Another run pinned the same minute first.
            finally:
                tmp.unlink(missing_ok=True)
    data = json.loads(path.read_text())
    price = Decimal(data["EURUSD"])
    if data["close"] != close or not price.is_finite() or price <= 0:
        raise ValueError("Cours EUR/USD archivé incohérent.")
    return price


def eur_per_usd(instants: Iterable[datetime]) -> dict[datetime, Decimal]:
    """Fixed resolution per instant. The caller validates the window before fetching."""
    requested = {}
    for instant in instants:
        if instant.utcoffset() is None:
            raise ValueError("Un instant avec fuseau est requis pour le change.")
        stamp = int(instant.timestamp())
        if requested.setdefault(instant, stamp) != stamp:
            raise ValueError("Heure locale ambiguë. Utiliser les instants UTC.")

    prices = {}
    try:
        for stamp in sorted(set(requested.values())):
            # At Paris midnight the last hourly candle ends exactly at the boundary.
            # Fetch the same range regardless of other instants or the date of replay.
            if stamp % 3600 == 0:
                first = _earliest_close(stamp, 3600)
                bars = _bars(first - 3600, stamp, 60)
                times = sorted(bars)
                i = bisect_right(times, stamp) - 1
                if i < 0 or times[i] < first:
                    raise ValueError
                prices[stamp] = bars[times[i]]
            else:
                prices[stamp] = _minute_close(stamp)
    except (OSError, DecimalException, KeyError, TypeError, ValueError, AttributeError):
        raise ValueError("Taux EUR/USD invérifiable pour la période.") from None
    return {instant: Decimal(1) / prices[stamp] for instant, stamp in requested.items()}
