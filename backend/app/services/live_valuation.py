from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
import csv
import io
import json
from pathlib import Path
from urllib.parse import quote_plus
from urllib.error import URLError
from urllib.request import Request, urlopen
import xml.etree.ElementTree as ET
from zoneinfo import ZoneInfo

import polars as pl

from app.core.config import settings
from app.analytics.fallbacks import AnalyticsFallbackError, PriceProviderUnavailableError, runtime_fallback_lineage
from app.services.account_symbols import market_symbol_candidates
from app.services.portfolio_data import read_current_positions, read_positions_history, read_transaction_ledger

try:
    import yfinance as yf
except ImportError:
    yf = None

FALLBACK_EXCEPTIONS = (
    AttributeError,
    IndexError,
    KeyError,
    OSError,
    RuntimeError,
    TimeoutError,
    TypeError,
    UnicodeDecodeError,
    URLError,
    ValueError,
    json.JSONDecodeError,
    ET.ParseError,
)


def _record_fallback(source: str, cause: BaseException, fallback: str) -> None:
    error_class = PriceProviderUnavailableError if source.startswith(("yahoo", "yfinance", "stooq")) else AnalyticsFallbackError
    runtime_fallback_lineage.record(error_class(source, cause), fallback=fallback)

YAHOO_QUOTE_URL = "https://query1.finance.yahoo.com/v7/finance/quote?symbols={symbols}"
YAHOO_QUOTE_URL_FALLBACK = "https://query2.finance.yahoo.com/v7/finance/quote?symbols={symbols}"
STOOQ_URL = "https://stooq.com/q/l/?s={symbols}&f=sd2t2ohlcv&h&e=csv"
FRANKFURTER_URL = "https://api.frankfurter.app/latest?from={base}&to={quote}"
YAHOO_INTRADAY_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}?period1={period1}&period2={period2}&interval={interval}&includePrePost=true"
PARIS_TZ = ZoneInfo("Europe/Paris")


@dataclass
class LiveValueRow:
    account: str
    symbol: str
    quantity: float
    currency: str
    price: float
    fx_to_base: float
    value_base: float


def _safe_number(value: object) -> float | None:
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _parse_ibkr_datetime(raw: str | None) -> datetime | None:
    if not raw:
        return None
    value = raw.strip()
    if not value:
        return None
    for fmt in ("%Y%m%d;%H%M%S", "%Y-%m-%d %H:%M:%S", "%Y%m%d"):
        try:
            parsed = datetime.strptime(value, fmt)
            return parsed.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _empty_holdings() -> pl.DataFrame:
    return pl.DataFrame(
        {
            "account": [],
            "symbol": [],
            "quantity": [],
            "currency": [],
            "mark_price": [],
            "market_value": [],
        }
    )


def _ensure_holdings_schema(df: pl.DataFrame) -> pl.DataFrame:
    required = {
        "account": pl.Utf8,
        "symbol": pl.Utf8,
        "quantity": pl.Float64,
        "currency": pl.Utf8,
        "mark_price": pl.Float64,
        "market_value": pl.Float64,
    }
    out = df
    for col, dtype in required.items():
        if col not in out.columns:
            out = out.with_columns(pl.lit(None, dtype=dtype).alias(col))
    return out.select(list(required.keys()))


def _fetch_last_prices_http(symbols: list[str]) -> dict[str, float]:
    encoded = quote_plus(",".join(symbols))
    urls = [
        YAHOO_QUOTE_URL.format(symbols=encoded),
        YAHOO_QUOTE_URL_FALLBACK.format(symbols=encoded),
    ]
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json,text/plain,*/*"}

    payload = None
    for url in urls:
        try:
            req = Request(url, headers=headers)
            with urlopen(req, timeout=5) as response:  # nosec B310
                payload = json.loads(response.read().decode("utf-8"))
            break
        except FALLBACK_EXCEPTIONS as exc:
            _record_fallback("yahoo-live-http", exc, "next-yahoo-endpoint")
            continue

    if payload is None:
        raise ValueError("Unable to fetch live quotes from Yahoo HTTP endpoint")

    result = payload.get("quoteResponse", {}).get("result", [])
    prices: dict[str, float] = {}
    for item in result:
        symbol = str(item.get("symbol", "")).upper()
        price = item.get("regularMarketPrice")
        if symbol and isinstance(price, (int, float)) and float(price) > 0:
            prices[symbol] = float(price)

    if not prices:
        raise ValueError("Yahoo returned no usable live prices")
    return prices


def _fetch_quote_payload_http(symbols: list[str]) -> dict[str, dict[str, object]]:
    encoded = quote_plus(",".join(symbols))
    urls = [
        YAHOO_QUOTE_URL.format(symbols=encoded),
        YAHOO_QUOTE_URL_FALLBACK.format(symbols=encoded),
    ]
    headers = {"User-Agent": "Mozilla/5.0", "Accept": "application/json,text/plain,*/*"}

    payload = None
    for url in urls:
        try:
            req = Request(url, headers=headers)
            with urlopen(req, timeout=5) as response:  # nosec B310
                payload = json.loads(response.read().decode("utf-8"))
            break
        except FALLBACK_EXCEPTIONS as exc:
            _record_fallback("yahoo-quote-http", exc, "next-yahoo-endpoint")
            continue

    if payload is None:
        raise ValueError("Unable to fetch quote payload from Yahoo")

    result = payload.get("quoteResponse", {}).get("result", [])
    quotes: dict[str, dict[str, object]] = {}
    for item in result:
        symbol = str(item.get("symbol", "")).upper()
        if symbol:
            quotes[symbol] = item
    if not quotes:
        raise ValueError("Yahoo returned no usable quote payload")
    return quotes


def _focus_window(target_date: date | None) -> tuple[date, datetime, datetime, datetime]:
    now = datetime.now(timezone.utc)
    paris_now = now.astimezone(PARIS_TZ)
    focus_date = min(target_date or paris_now.date(), paris_now.date())
    window_start = datetime.combine(focus_date, time.min, tzinfo=PARIS_TZ).astimezone(timezone.utc)
    window_end = datetime.combine(focus_date + timedelta(days=1), time.min, tzinfo=PARIS_TZ).astimezone(timezone.utc)
    display_end = min(window_end, now) if focus_date == paris_now.date() else window_end
    return focus_date, window_start, display_end, now


def _fetch_intraday_chart_http(symbol: str, start: datetime, end: datetime) -> pl.DataFrame:
    frame, _ = _fetch_intraday_chart_bundle_http(symbol, start, end)
    return frame


def _empty_intraday_chart() -> pl.DataFrame:
    return pl.DataFrame({"timestamp": [], "symbol": [], "close": []})


def _fetch_intraday_chart_bundle_http(symbol: str, start: datetime, end: datetime) -> tuple[pl.DataFrame, dict[str, object]]:
    intervals = ["1m", "5m", "15m", "60m"]
    for interval in intervals:
        url = YAHOO_INTRADAY_URL.format(
            symbol=quote_plus(symbol),
            period1=int(start.timestamp()),
            period2=int(end.timestamp()),
            interval=interval,
        )
        req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json,text/plain,*/*"})
        try:
            with urlopen(req, timeout=6) as response:  # nosec B310
                payload = json.loads(response.read().decode("utf-8"))
        except FALLBACK_EXCEPTIONS as exc:
            _record_fallback(f"yahoo-intraday:{symbol}:{interval}", exc, "next-interval")
            continue

        result = payload.get("chart", {}).get("result", [])
        if not result:
            continue

        timestamps = result[0].get("timestamp", []) or []
        quotes = ((result[0].get("indicators") or {}).get("quote") or [{}])[0]
        closes = quotes.get("close", []) or []
        meta = dict(result[0].get("meta") or {})
        rows: list[dict[str, object]] = []
        for ts, close in zip(timestamps, closes, strict=False):
            if close is None:
                continue
            rows.append(
                {
                    "timestamp": datetime.fromtimestamp(int(ts), tz=timezone.utc),
                    "symbol": symbol.upper(),
                    "close": float(close),
                }
            )
        if not rows:
            return _empty_intraday_chart(), meta
        frame = pl.from_dicts(rows).with_columns(
            pl.col("timestamp").cast(pl.Datetime(time_unit="us", time_zone="UTC")),
            pl.col("symbol").cast(pl.Utf8),
            pl.col("close").cast(pl.Float64),
        )
        return frame, meta

    return _empty_intraday_chart(), {}


def _fetch_intraday_chart_payloads(symbols: list[str], start: datetime, end: datetime) -> tuple[pl.DataFrame, dict[str, dict[str, object]]]:
    frames: list[pl.DataFrame] = []
    meta_by_symbol: dict[str, dict[str, object]] = {}
    for symbol in symbols:
        for candidate in market_symbol_candidates(symbol):
            frame, meta = _fetch_intraday_chart_bundle_http(candidate, start, end)
            if frame.is_empty() and not meta:
                continue
            if not frame.is_empty():
                frames.append(frame.with_columns(pl.lit(symbol.upper()).alias("symbol")))
            if meta:
                meta_by_symbol[symbol.upper()] = meta
            break
    bars = pl.concat(frames, how="vertical_relaxed") if frames else _empty_intraday_chart()
    return bars, meta_by_symbol


def _previous_close_from_meta(meta: dict[str, object], fallback: float = 0.0) -> float:
    return (
        _safe_number(meta.get("previousClose"))
        or _safe_number(meta.get("chartPreviousClose"))
        or _safe_number(meta.get("regularMarketPreviousClose"))
        or fallback
    )


def _trading_period_start(meta: dict[str, object], period: str) -> datetime | None:
    return _trading_period_boundary(meta, period, "start")


def _trading_period_end(meta: dict[str, object], period: str) -> datetime | None:
    return _trading_period_boundary(meta, period, "end")


def _trading_period_boundary(meta: dict[str, object], period: str, boundary: str) -> datetime | None:
    current_trading_period = meta.get("currentTradingPeriod")
    if not isinstance(current_trading_period, dict):
        return None
    raw_period = current_trading_period.get(period)
    if not isinstance(raw_period, dict):
        return None
    raw_value = raw_period.get(boundary)
    if not isinstance(raw_value, (int, float)):
        return None
    return datetime.fromtimestamp(int(raw_value), tz=timezone.utc)


def _decompose_local_then_fx(
    quantity: float,
    previous_price: float,
    current_price: float,
    previous_fx: float,
    current_fx: float,
) -> dict[str, float]:
    previous_value = quantity * previous_price * previous_fx
    local_pnl = quantity * (current_price - previous_price) * previous_fx
    fx_pnl = quantity * current_price * (current_fx - previous_fx)
    current_value = previous_value + local_pnl + fx_pnl
    return {
        "previous_value": previous_value,
        "current_value": current_value,
        "local_pnl": local_pnl,
        "fx_pnl": fx_pnl,
        "pnl": local_pnl + fx_pnl,
        "local_return_pct": ((current_price / previous_price) - 1.0) if previous_price > 0 else 0.0,
        "fx_return_pct": ((current_fx / previous_fx) - 1.0) if previous_fx > 0 else 0.0,
        "return_pct": ((current_value / previous_value) - 1.0) if previous_value > 0 else 0.0,
    }


def _fetch_last_prices_stooq(symbols: list[str]) -> dict[str, float]:
    prices: dict[str, float] = {}
    for symbol in symbols:
        if symbol.endswith("=X"):
            continue
        stooq_symbol = f"{symbol.lower()}.us"
        url = STOOQ_URL.format(symbols=quote_plus(stooq_symbol))
        req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "text/csv,*/*"})
        try:
            with urlopen(req, timeout=5) as response:  # nosec B310
                raw_csv = response.read().decode("utf-8")
        except FALLBACK_EXCEPTIONS as exc:
            _record_fallback(f"stooq:{symbol}", exc, "unavailable")
            continue

        reader = csv.DictReader(io.StringIO(raw_csv))
        for row in reader:
            close_raw = row.get("Close", "").strip()
            if not close_raw or close_raw.upper() == "N/D":
                continue
            try:
                prices[symbol] = float(close_raw)
            except ValueError:
                continue
    return prices


def _fetch_last_prices(symbols: list[str]) -> dict[str, float]:
    if not symbols:
        return {}

    canonical_symbols = [symbol.upper() for symbol in symbols]

    if yf is None:
        try:
            prices = _fetch_last_prices_http(canonical_symbols)
        except FALLBACK_EXCEPTIONS as exc:
            _record_fallback("yahoo-live-http", exc, "stooq")
            prices = _fetch_last_prices_stooq(canonical_symbols)
    else:
        try:
            data = yf.download(
                tickers=canonical_symbols,
                period="5d",
                interval="1d",
                auto_adjust=False,
                threads=True,
                progress=False,
                group_by="ticker",
            )
        except FALLBACK_EXCEPTIONS as exc:
            _record_fallback("yfinance-live", exc, "yahoo-live-http")
            data = None

        prices: dict[str, float] = {}

        if data is not None and len(canonical_symbols) == 1:
            symbol = canonical_symbols[0]
            close_col = data.get("Close")
            if close_col is not None:
                close = close_col.dropna()
                if not close.empty:
                    prices[symbol] = float(close.iloc[-1])

        if data is not None and getattr(data.columns, "nlevels", 1) == 2:
            for symbol in canonical_symbols:
                try:
                    close = data[symbol]["Close"].dropna()
                except FALLBACK_EXCEPTIONS as exc:
                    _record_fallback(f"yfinance-live-payload:{symbol}", exc, "yahoo-live-http")
                    continue

                if not close.empty:
                    prices[symbol] = float(close.iloc[-1])

        missing = [s for s in canonical_symbols if s not in prices]
        if missing:
            try:
                http_prices = _fetch_last_prices_http(missing)
            except FALLBACK_EXCEPTIONS as exc:
                _record_fallback("yahoo-live-http", exc, "stooq")
                http_prices = {}
            prices.update(http_prices)

        missing = [s for s in canonical_symbols if s not in prices]
        if missing:
            prices.update(_fetch_last_prices_stooq(missing))

    resolved = dict(prices)
    for symbol in canonical_symbols:
        if symbol in resolved:
            continue
        for candidate in market_symbol_candidates(symbol)[1:]:
            candidate_prices = _fetch_last_prices([candidate])
            candidate_price = candidate_prices.get(candidate)
            if candidate_price is not None:
                resolved[symbol] = candidate_price
                break

    return resolved


def _fx_cache_file() -> Path:
    return settings.data_dir / "cache" / "fx_rates.json"


def _load_persisted_fx_rate(from_ccy: str, to_ccy: str) -> float | None:
    cache_file = _fx_cache_file()
    if not cache_file.exists():
        return None
    try:
        payload = json.loads(cache_file.read_text())
    except FALLBACK_EXCEPTIONS as exc:
        _record_fallback("fx-cache-read", exc, "unavailable")
        return None

    pair = f"{from_ccy.upper()}->{to_ccy.upper()}"
    rate = payload.get(pair)
    if isinstance(rate, (int, float)) and float(rate) > 0:
        return float(rate)
    return None


def _persist_fx_rate(from_ccy: str, to_ccy: str, rate: float) -> None:
    if rate <= 0:
        return

    cache_file = _fx_cache_file()
    try:
        payload = json.loads(cache_file.read_text()) if cache_file.exists() else {}
    except FALLBACK_EXCEPTIONS as exc:
        _record_fallback("fx-cache-read", exc, "reset-cache")
        payload = {}

    base = from_ccy.upper()
    quote = to_ccy.upper()
    payload[f"{base}->{quote}"] = float(rate)
    payload[f"{quote}->{base}"] = 1.0 / float(rate)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(payload, indent=2, sort_keys=True))


def _fx_rate_frankfurter(from_ccy: str, to_ccy: str) -> float:
    url = FRANKFURTER_URL.format(base=from_ccy.upper(), quote=to_ccy.upper())
    req = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
    with urlopen(req, timeout=5) as response:  # nosec B310
        payload = json.loads(response.read().decode("utf-8"))
    rate = payload.get("rates", {}).get(to_ccy.upper())
    if not isinstance(rate, (float, int)) or rate <= 0:
        raise ValueError(f"Invalid FX rate from Frankfurter for {from_ccy}->{to_ccy}")
    return float(rate)


def _fx_rate(from_ccy: str, to_ccy: str, cache: dict[tuple[str, str], float]) -> float:
    base = from_ccy.upper()
    quote = to_ccy.upper()
    if base == quote:
        return 1.0

    pair = (base, quote)
    if pair in cache:
        return cache[pair]

    direct_symbol = f"{base}{quote}=X"
    inverse_symbol = f"{quote}{base}=X"

    try:
        direct_prices = _fetch_last_prices([direct_symbol])
        rate = direct_prices[direct_symbol]
        cache[pair] = rate
        _persist_fx_rate(base, quote, rate)
        return rate
    except FALLBACK_EXCEPTIONS as exc:
        _record_fallback(f"yahoo-fx:{direct_symbol}", exc, "inverse-symbol")
        try:
            inverse_prices = _fetch_last_prices([inverse_symbol])
            inv = inverse_prices[inverse_symbol]
            if inv <= 0:
                raise ValueError(f"Invalid FX price for {inverse_symbol}")
            rate = 1.0 / inv
            cache[pair] = rate
            _persist_fx_rate(base, quote, rate)
            return rate
        except FALLBACK_EXCEPTIONS as exc:
            _record_fallback(f"yahoo-fx:{inverse_symbol}", exc, "frankfurter")
            try:
                rate = _fx_rate_frankfurter(base, quote)
                cache[pair] = rate
                _persist_fx_rate(base, quote, rate)
                return rate
            except FALLBACK_EXCEPTIONS as exc:
                _record_fallback(f"frankfurter:{base}->{quote}", exc, "persisted-rate")
                persisted_rate = _load_persisted_fx_rate(base, quote)
                if persisted_rate is not None:
                    cache[pair] = persisted_rate
                    return persisted_rate
                raise


def _select_quote_price(quote: dict[str, object]) -> tuple[float, str, datetime | None]:
    market_state = str(quote.get("marketState", "REGULAR")).upper()
    previous_close = _safe_number(quote.get("previousClose")) or _safe_number(quote.get("regularMarketPreviousClose")) or 0.0

    regular_price = _safe_number(quote.get("regularMarketPrice")) or previous_close
    pre_price = _safe_number(quote.get("preMarketPrice"))
    post_price = _safe_number(quote.get("postMarketPrice"))

    timestamp_raw = quote.get("regularMarketTime")
    session = "regular"
    price = regular_price

    if market_state.startswith("PRE") and pre_price and pre_price > 0:
        session = "pre"
        price = pre_price
        timestamp_raw = quote.get("preMarketTime") or timestamp_raw
    elif market_state.startswith("POST") and post_price and post_price > 0:
        session = "post"
        price = post_price
        timestamp_raw = quote.get("postMarketTime") or timestamp_raw
    elif market_state == "CLOSED":
        if post_price and post_price > 0:
            session = "post"
            price = post_price
            timestamp_raw = quote.get("postMarketTime") or timestamp_raw
        elif pre_price and pre_price > 0:
            session = "pre"
            price = pre_price
            timestamp_raw = quote.get("preMarketTime") or timestamp_raw

    timestamp = None
    if isinstance(timestamp_raw, (int, float)):
        timestamp = datetime.fromtimestamp(int(timestamp_raw), tz=timezone.utc)

    return price, session, timestamp


def _latest_flex_statement_path() -> Path | None:
    candidates = sorted(settings.ibkr_dir.glob("flex_statement_*.xml"))
    if not candidates:
        return None
    return candidates[-1]


def _account_id_map_from_positions() -> dict[str, str]:
    positions = read_current_positions()
    if positions.is_empty() or "account_id" not in positions.columns:
        return {}
    rows = (
        positions.lazy()
        .select(["account_id", "account"])
        .drop_nulls()
        .unique()
        .collect()
        .to_dicts()
    )
    return {str(row["account_id"]): str(row["account"]).upper() for row in rows}


def _parse_trade_markers_from_latest_flex(account: str) -> pl.DataFrame:
    empty = pl.DataFrame(
        schema={
            "timestamp": pl.Datetime(time_unit="us", time_zone="UTC"),
            "symbol": pl.Utf8,
            "action": pl.Utf8,
            "quantity": pl.Float64,
            "price": pl.Float64,
            "currency": pl.Utf8,
            "fees": pl.Float64,
        }
    )
    xml_path = _latest_flex_statement_path()
    if xml_path is None or not xml_path.exists():
        return empty

    account_map = _account_id_map_from_positions()
    try:
        root = ET.fromstring(xml_path.read_text(encoding="utf-8"))
    except FALLBACK_EXCEPTIONS as exc:
        _record_fallback("ibkr-flex-xml", exc, "unavailable")
        return empty

    rows: list[dict[str, object]] = []
    for trade in root.iter("Trade"):
        attrs = trade.attrib
        account_id = str(attrs.get("accountId", "")).strip()
        if account_map.get(account_id, "") != account.upper():
            continue
        symbol = str(attrs.get("symbol", "")).upper()
        if not symbol or "." in symbol and len(symbol) == 7 and symbol[3] == ".":
            continue
        timestamp = _parse_ibkr_datetime(attrs.get("dateTime") or attrs.get("orderTime"))
        if timestamp is None:
            continue
        buy_sell = str(attrs.get("buySell", "")).upper()
        action = "BUY" if buy_sell.startswith("B") else "SELL"
        rows.append(
            {
                "timestamp": timestamp,
                "symbol": symbol,
                "action": action,
                "quantity": abs(float(attrs.get("quantity", "0") or 0.0)),
                "price": float(attrs.get("tradePrice", "0") or 0.0),
                "currency": str(attrs.get("currency", "USD")).upper(),
                "fees": abs(float(attrs.get("ibCommission", "0") or 0.0)),
            }
        )

    if not rows:
        return empty

    frame = pl.from_dicts(rows).with_columns(
        pl.col("timestamp").cast(pl.Datetime(time_unit="us", time_zone="UTC")),
        pl.col("symbol").cast(pl.Utf8),
        pl.col("action").cast(pl.Utf8),
        pl.col("quantity").cast(pl.Float64),
        pl.col("price").cast(pl.Float64),
        pl.col("currency").cast(pl.Utf8),
        pl.col("fees").cast(pl.Float64),
    )
    return frame.sort("timestamp")


def _price_snapshots_by_symbol(bars: pl.DataFrame) -> dict[str, list[tuple[datetime, float]]]:
    snapshots: dict[str, list[tuple[datetime, float]]] = {}
    if bars.is_empty():
        return snapshots
    for row in bars.sort(["symbol", "timestamp"]).iter_rows(named=True):
        symbol = str(row["symbol"]).upper()
        snapshots.setdefault(symbol, []).append((row["timestamp"], float(row["close"])))
    return snapshots


def _close_at_or_before(
    snapshots: dict[str, list[tuple[datetime, float]]],
    symbol: str,
    timestamp: datetime,
    fallback: float,
) -> tuple[float, datetime | None]:
    value = fallback
    latest_ts: datetime | None = None
    for row_ts, row_close in snapshots.get(symbol.upper(), []):
        if row_ts > timestamp:
            break
        value = row_close
        latest_ts = row_ts
    return value, latest_ts


def _build_intraday_focus_series(
    account: str,
    holdings: pl.DataFrame,
    bars: pl.DataFrame,
    chart_meta: dict[str, dict[str, object]],
    benchmark_symbol: str,
    base_currency: str,
    focus_date: date,
    window_start: datetime,
    window_end: datetime,
) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    if holdings.is_empty() or bars.is_empty():
        return [], []

    symbols = holdings.get_column("symbol").to_list()
    currencies = {str(row["currency"] or "USD").upper() for row in holdings.iter_rows(named=True)}
    fx_symbols = [f"{currency}{base_currency.upper()}=X" for currency in currencies if currency != base_currency.upper()]
    bars = bars.filter((pl.col("timestamp") >= pl.lit(window_start)) & (pl.col("timestamp") <= pl.lit(window_end)))
    if bars.is_empty():
        return [], []

    timestamps = (
        pl.concat(
            [
                pl.DataFrame({"timestamp": [window_start]}).with_columns(
                    pl.col("timestamp").cast(pl.Datetime(time_unit="us", time_zone="UTC"))
                ),
                bars.select("timestamp").unique(),
            ],
            how="vertical_relaxed",
        )
        .unique()
        .sort("timestamp")
    )
    symbol_frame = pl.DataFrame({"symbol": symbols})
    benchmark = benchmark_symbol.upper()
    snapshots = _price_snapshots_by_symbol(bars)

    fx_prev_map = {base_currency.upper(): 1.0}
    for currency in currencies:
        currency = currency.upper()
        if currency == base_currency.upper():
            continue
        fx_symbol = f"{currency}{base_currency.upper()}=X"
        fx_meta = chart_meta.get(fx_symbol, {})
        fx_prev_map[currency] = _close_at_or_before(
            snapshots=snapshots,
            symbol=fx_symbol,
            timestamp=window_start,
            fallback=_previous_close_from_meta(fx_meta, 1.0),
        )[0]

    trade_markers = _parse_trade_markers_from_latest_flex(account)
    trade_markers = trade_markers.filter(
        (pl.col("timestamp") >= pl.lit(window_start)) & (pl.col("timestamp") <= pl.lit(window_end))
    )
    if not trade_markers.is_empty():
        trade_markers = trade_markers.filter(pl.col("symbol").is_in(symbols))

    net_qty_today = (
        trade_markers.lazy()
        .with_columns(
            pl.when(pl.col("action") == "BUY").then(pl.col("quantity")).otherwise(-pl.col("quantity")).alias("qty_delta")
        )
        .group_by("symbol")
        .agg(pl.sum("qty_delta").alias("qty_delta"))
        .collect()
        if not trade_markers.is_empty()
        else pl.DataFrame(schema={"symbol": pl.Utf8, "qty_delta": pl.Float64})
    )

    start_holdings = (
        holdings.lazy()
        .select(["symbol", "quantity", "currency"])
        .join(net_qty_today.lazy(), on="symbol", how="left")
        .with_columns(pl.col("qty_delta").fill_null(0.0))
        .with_columns((pl.col("quantity") - pl.col("qty_delta")).alias("start_quantity"))
        .select(["symbol", "currency", "start_quantity"])
        .collect()
    )

    price_panel = (
        symbol_frame.lazy()
        .join(timestamps.lazy(), how="cross")
        .join(bars.lazy().filter(pl.col("symbol").is_in(symbols)), on=["timestamp", "symbol"], how="left")
        .sort(["symbol", "timestamp"])
        .with_columns(pl.col("close").forward_fill().over("symbol"))
        .with_columns(
            pl.col("close").fill_null(
                pl.col("symbol").replace_strict(
                    {
                        symbol: (
                            _close_at_or_before(
                                snapshots=snapshots,
                                symbol=symbol,
                                timestamp=window_start,
                                fallback=_previous_close_from_meta(chart_meta.get(symbol, {})),
                            )[0]
                            or 0.0
                        )
                        for symbol in symbols
                    },
                    return_dtype=pl.Float64,
                )
            )
        )
        .collect()
    )

    fx_panel = None
    if fx_symbols:
        fx_frame = pl.DataFrame({"symbol": fx_symbols})
        fx_panel = (
            fx_frame.lazy()
            .join(timestamps.lazy(), how="cross")
            .join(bars.lazy().filter(pl.col("symbol").is_in(fx_symbols)), on=["timestamp", "symbol"], how="left")
            .sort(["symbol", "timestamp"])
            .with_columns(pl.col("close").forward_fill().over("symbol"))
            .with_columns(
                pl.col("close").fill_null(
                pl.col("symbol").replace_strict(
                    {
                        fx_symbol: (
                            _close_at_or_before(
                                snapshots=snapshots,
                                symbol=fx_symbol,
                                timestamp=window_start,
                                fallback=_previous_close_from_meta(chart_meta.get(fx_symbol, {}), 1.0),
                            )[0]
                            or 1.0
                        )
                        for fx_symbol in fx_symbols
                        },
                        return_dtype=pl.Float64,
                    )
                )
            )
            .collect()
        )

    trade_qty_by_minute = (
        trade_markers.lazy()
        .with_columns(pl.col("timestamp").dt.truncate("1m").alias("minute"))
        .with_columns(
            pl.when(pl.col("action") == "BUY").then(pl.col("quantity")).otherwise(-pl.col("quantity")).alias("qty_delta")
        )
        .group_by(["minute", "symbol"])
        .agg(pl.sum("qty_delta").alias("qty_delta"))
        .rename({"minute": "timestamp"})
        .collect()
        if not trade_markers.is_empty()
        else pl.DataFrame(
            schema={
                "timestamp": pl.Datetime(time_unit="us", time_zone="UTC"),
                "symbol": pl.Utf8,
                "qty_delta": pl.Float64,
            }
        )
    )

    qty_panel = (
        start_holdings.lazy()
        .join(timestamps.lazy(), how="cross")
        .join(trade_qty_by_minute.lazy(), on=["timestamp", "symbol"], how="left")
        .with_columns(pl.col("qty_delta").fill_null(0.0))
        .sort(["symbol", "timestamp"])
        .with_columns((pl.col("start_quantity") + pl.col("qty_delta").cum_sum().over("symbol")).alias("quantity"))
        .select(["timestamp", "symbol", "currency", "quantity"])
        .collect()
    )

    price_map = price_panel.rename({"close": "price"})
    position_value = (
        qty_panel.lazy()
        .join(price_map.lazy(), on=["timestamp", "symbol"], how="left")
        .with_columns(
            pl.when(pl.col("currency") == pl.lit(base_currency.upper()))
            .then(1.0)
            .otherwise(
                pl.concat_str([pl.col("currency"), pl.lit(base_currency.upper()), pl.lit("=X")])
                .alias("fx_symbol")
            )
        )
        .collect()
    )

    if not fx_symbols:
        position_value = position_value.with_columns(
            pl.lit(1.0).alias("fx_rate"),
            pl.lit(1.0).alias("fx_rate_local"),
        )
    else:
        position_value = (
            position_value.lazy()
            .with_columns(
                pl.when(pl.col("currency") == pl.lit(base_currency.upper()))
                .then(pl.lit(base_currency.upper()))
                .otherwise(pl.concat_str([pl.col("currency"), pl.lit(base_currency.upper()), pl.lit("=X")]))
                .alias("fx_symbol")
            )
            .join(
                fx_panel.lazy().rename({"symbol": "fx_symbol", "close": "fx_rate"}),
                on=["timestamp", "fx_symbol"],
                how="left",
            )
            .with_columns(pl.col("fx_rate").fill_null(1.0))
            .with_columns(
                pl.when(pl.col("currency") == pl.lit(base_currency.upper()))
                .then(pl.lit(1.0))
                .otherwise(
                    pl.col("currency").replace_strict(
                        {currency: rate for currency, rate in fx_prev_map.items()},
                        return_dtype=pl.Float64,
                    )
                )
                .alias("fx_rate_local")
            )
            .collect()
        )

    position_value = position_value.with_columns(
        (pl.col("quantity") * pl.col("price") * pl.col("fx_rate")).alias("value"),
        (pl.col("quantity") * pl.col("price") * pl.col("fx_rate_local")).alias("value_local"),
    )

    trade_flow_minute = (
        trade_markers.lazy()
        .with_columns(pl.col("timestamp").dt.truncate("1m").alias("timestamp"))
        .with_columns(
            pl.when(pl.col("action") == "BUY")
            .then((pl.col("quantity") * pl.col("price")).abs())
            .otherwise(-(pl.col("quantity") * pl.col("price")).abs())
            .alias("notional"),
            (-pl.col("fees").abs()).alias("fee_flow"),
            pl.when(pl.col("currency") == pl.lit(base_currency.upper()))
            .then(pl.lit(base_currency.upper()))
            .otherwise(pl.concat_str([pl.col("currency"), pl.lit(base_currency.upper()), pl.lit("=X")]))
            .alias("fx_symbol"),
        )
        .join(
            (
                fx_panel.lazy().rename({"symbol": "fx_symbol", "close": "fx_rate"})
                if fx_panel is not None
                else pl.DataFrame({"timestamp": [], "fx_symbol": [], "fx_rate": []}).lazy()
            ),
            on=["timestamp", "fx_symbol"],
            how="left",
        )
        .with_columns(pl.col("fx_rate").fill_null(1.0))
        .with_columns(
            (pl.col("notional") * pl.col("fx_rate")).alias("trade_flow"),
            (pl.col("fee_flow") * pl.col("fx_rate")).alias("internal_flow"),
            pl.when(pl.col("currency") == pl.lit(base_currency.upper()))
            .then(pl.lit(1.0))
            .otherwise(
                pl.col("currency").replace_strict(
                    {currency: rate for currency, rate in fx_prev_map.items()},
                    return_dtype=pl.Float64,
                )
            )
            .alias("fx_rate_local"),
        )
        .with_columns(
            (pl.col("notional") * pl.col("fx_rate_local")).alias("trade_flow_local"),
            (pl.col("fee_flow") * pl.col("fx_rate_local")).alias("internal_flow_local"),
        )
        .group_by("timestamp")
        .agg(
            pl.sum("trade_flow").alias("trade_flow"),
            pl.sum("internal_flow").alias("internal_flow"),
            pl.sum("trade_flow_local").alias("trade_flow_local"),
            pl.sum("internal_flow_local").alias("internal_flow_local"),
            pl.concat_list("symbol").alias("symbols"),
            pl.concat_list("action").alias("actions"),
        )
        .collect()
        if not trade_markers.is_empty()
        else pl.DataFrame(
            schema={
                "timestamp": pl.Datetime(time_unit="us", time_zone="UTC"),
                "trade_flow": pl.Float64,
                "internal_flow": pl.Float64,
                "trade_flow_local": pl.Float64,
                "internal_flow_local": pl.Float64,
                "symbols": pl.List(pl.Utf8),
                "actions": pl.List(pl.Utf8),
            }
        )
    )

    portfolio_series = (
        timestamps.lazy()
        .join(
            position_value.lazy().group_by("timestamp").agg(
                pl.sum("value").alias("value"),
                pl.sum("value_local").alias("value_local"),
            ),
            on="timestamp",
            how="left",
        )
        .join(trade_flow_minute.lazy(), on="timestamp", how="left")
        .with_columns(
            pl.col("value").fill_null(0.0),
            pl.col("value_local").fill_null(0.0),
            pl.col("trade_flow").fill_null(0.0),
            pl.col("internal_flow").fill_null(0.0),
            pl.col("trade_flow_local").fill_null(0.0),
            pl.col("internal_flow_local").fill_null(0.0),
        )
        .with_columns(
            pl.col("value").shift(1).fill_null(pl.col("value").first()).alias("prev_value"),
            pl.col("value_local").shift(1).fill_null(pl.col("value_local").first()).alias("prev_value_local"),
        )
        .with_columns(
            pl.when(pl.col("prev_value") > 0)
            .then((pl.col("value") - pl.col("prev_value") - pl.col("trade_flow") + pl.col("internal_flow")) / pl.col("prev_value"))
            .otherwise(0.0)
            .alias("step_return"),
            pl.when(pl.col("prev_value_local") > 0)
            .then(
                (pl.col("value_local") - pl.col("prev_value_local") - pl.col("trade_flow_local") + pl.col("internal_flow_local"))
                / pl.col("prev_value_local")
            )
            .otherwise(0.0)
            .alias("step_return_local"),
        )
        .with_columns(
            (pl.col("step_return") + 1.0).cum_prod().alias("wealth"),
            (pl.col("step_return_local") + 1.0).cum_prod().alias("wealth_local"),
        )
        .with_columns(
            (pl.col("wealth") - 1.0).alias("portfolio_total_return"),
            (pl.col("wealth_local") - 1.0).alias("portfolio_return"),
        )
        .select(["timestamp", "value", "value_local", "portfolio_return", "portfolio_total_return"])
        .collect()
    )

    benchmark_prices = (
        timestamps.lazy()
        .join(
            bars.lazy().filter(pl.col("symbol") == pl.lit(benchmark)).select(["timestamp", pl.col("close").alias("benchmark_price")]),
            on="timestamp",
            how="left",
        )
        .sort("timestamp")
        .with_columns(pl.col("benchmark_price").forward_fill())
        .collect()
    )
    benchmark_meta = chart_meta.get(benchmark, {})
    benchmark_prev_close = _close_at_or_before(
        snapshots=snapshots,
        symbol=benchmark,
        timestamp=window_start,
        fallback=_previous_close_from_meta(
            benchmark_meta,
            benchmark_prices.select(pl.col("benchmark_price").first()).item() or 0.0,
        ),
    )[0]
    benchmark_prices = benchmark_prices.with_columns(
        pl.when(pl.col("benchmark_price") > 0)
        .then((pl.col("benchmark_price") / pl.lit(benchmark_prev_close)) - 1.0)
        .otherwise(0.0)
        .alias("benchmark_return")
    )

    merged = (
        portfolio_series.lazy()
        .join(benchmark_prices.lazy().select(["timestamp", "benchmark_return"]), on="timestamp", how="left")
        .with_columns(pl.col("benchmark_return").fill_null(0.0))
        .collect()
    )

    portfolio_return_map = {row["timestamp"]: float(row["portfolio_return"]) for row in merged.to_dicts()}
    marker_rows: list[dict[str, object]] = []
    if not trade_markers.is_empty():
        for row in trade_markers.iter_rows(named=True):
            ts = row["timestamp"].replace(second=0, microsecond=0)
            marker_rows.append(
                {
                    "timestamp": ts.isoformat(),
                    "symbol": row["symbol"],
                    "action": row["action"],
                    "quantity": float(row["quantity"]),
                    "price": float(row["price"]),
                    "portfolio_return": portfolio_return_map.get(ts, 0.0),
                }
            )

    series_rows = [
        {
            "timestamp": row["timestamp"].isoformat(),
            "portfolio_return": float(row["portfolio_return"]),
            "benchmark_return": float(row["benchmark_return"]),
            "portfolio_value": float(row["value_local"]),
        }
        for row in merged.to_dicts()
    ]
    return series_rows, marker_rows


def portfolio_focus_today(
    account: str,
    benchmark_symbol: str = "SPY",
    base_currency: str = "EUR",
    focus_date: date | None = None,
    include_symbols: list[str] | None = None,
    exclude_symbols: list[str] | None = None,
) -> dict[str, object]:
    target_date, window_start, window_end, now_utc = _focus_window(focus_date)
    holdings = holdings_for_focus_date(account=account, focus_date=target_date)
    if holdings.is_empty():
        holdings = current_holdings_from_positions(account=account)
    if holdings.is_empty():
        holdings = holdings_from_transactions_as_of(account=account, as_of=target_date)
    if holdings.is_empty():
        now = datetime.now(timezone.utc)
        return {
            "account": account.upper(),
            "benchmark": benchmark_symbol.upper(),
            "base_currency": base_currency.upper(),
            "focus_date": target_date,
            "baseline_mode": "paris_midnight",
            "baseline_at": window_start.isoformat(),
            "session": "closed",
            "as_of": now.isoformat(),
            "benchmark_local_return": 0.0,
            "benchmark_local_pnl": 0.0,
            "portfolio_return": 0.0,
            "benchmark_return": 0.0,
            "return_gap": 0.0,
            "local_pnl": 0.0,
            "fx_pnl": 0.0,
            "local_return": 0.0,
            "fx_impact_return": 0.0,
            "portfolio_pnl": 0.0,
            "benchmark_pnl": 0.0,
            "previous_value": 0.0,
            "current_value": 0.0,
            "benchmark_current_value": 0.0,
            "rows": [],
            "currency_rows": [],
            "series": [],
            "trade_markers": [],
        }

    if include_symbols:
        include_set = {symbol.upper() for symbol in include_symbols}
        holdings = holdings.filter(pl.col("symbol").is_in(include_set))
    if exclude_symbols:
        exclude_set = {symbol.upper() for symbol in exclude_symbols}
        holdings = holdings.filter(~pl.col("symbol").is_in(exclude_set))

    holdings = holdings.filter(~pl.col("symbol").str.contains(r"^[A-Z]{3}\.[A-Z]{3}$"))
    if holdings.is_empty():
        now = datetime.now(timezone.utc)
        return {
            "account": account.upper(),
            "benchmark": benchmark_symbol.upper(),
            "base_currency": base_currency.upper(),
            "focus_date": target_date,
            "baseline_mode": "paris_midnight",
            "baseline_at": window_start.isoformat(),
            "session": "closed",
            "as_of": now.isoformat(),
            "benchmark_local_return": 0.0,
            "benchmark_local_pnl": 0.0,
            "portfolio_return": 0.0,
            "benchmark_return": 0.0,
            "return_gap": 0.0,
            "local_pnl": 0.0,
            "fx_pnl": 0.0,
            "local_return": 0.0,
            "fx_impact_return": 0.0,
            "portfolio_pnl": 0.0,
            "benchmark_pnl": 0.0,
            "previous_value": 0.0,
            "current_value": 0.0,
            "benchmark_current_value": 0.0,
            "rows": [],
            "currency_rows": [],
            "series": [],
            "trade_markers": [],
        }

    currencies = {str(row["currency"] or "USD").upper() for row in holdings.iter_rows(named=True)}
    fx_symbols = [f"{currency.upper()}{base_currency.upper()}=X" for currency in currencies if currency.upper() != base_currency.upper()]
    chart_symbols = [*holdings.get_column("symbol").to_list(), benchmark_symbol.upper(), *fx_symbols]
    intraday_bars, chart_meta = _fetch_intraday_chart_payloads(
        chart_symbols,
        start=window_start,
        end=window_end,
    )
    snapshots = _price_snapshots_by_symbol(intraday_bars)

    latest_bar_rows = (
        intraday_bars.lazy()
        .filter((pl.col("timestamp") >= pl.lit(window_start)) & (pl.col("timestamp") <= pl.lit(window_end)))
        .sort(["symbol", "timestamp"])
        .group_by("symbol")
        .agg(
            pl.col("timestamp").last().alias("timestamp"),
            pl.col("close").last().alias("close"),
        )
        .collect()
        .to_dicts()
        if not intraday_bars.is_empty()
        else []
    )
    latest_bar_map = {str(row["symbol"]).upper(): row for row in latest_bar_rows}

    try:
        fallback_prices = _fetch_last_prices(chart_symbols)
    except FALLBACK_EXCEPTIONS as exc:
        _record_fallback("focus-last-prices", exc, "unavailable")
        fallback_prices = {}

    allow_live_quotes = target_date == now_utc.astimezone(PARIS_TZ).date()

    fx_previous: dict[str, float] = {base_currency.upper(): 1.0}
    fx_current: dict[str, float] = {base_currency.upper(): 1.0}
    fx_session = "regular"
    fx_as_of: datetime | None = None

    for currency in currencies:
        currency = currency.upper()
        if currency == base_currency.upper():
            continue
        fx_symbol = f"{currency}{base_currency.upper()}=X"
        meta = chart_meta.get(fx_symbol, {})
        current_price, session, timestamp = _select_quote_price(meta)
        latest_bar = latest_bar_map.get(fx_symbol, {})
        previous_close, _ = _close_at_or_before(
            snapshots=snapshots,
            symbol=fx_symbol,
            timestamp=window_start,
            fallback=_previous_close_from_meta(meta, 1.0),
        )
        current_price, current_bar_timestamp = _close_at_or_before(
            snapshots=snapshots,
            symbol=fx_symbol,
            timestamp=window_end,
            fallback=float(latest_bar.get("close") or previous_close or 1.0),
        )
        if allow_live_quotes:
            live_price, _, live_timestamp = _select_quote_price(meta)
            if live_price > 0 and (live_timestamp is None or live_timestamp >= (current_bar_timestamp or window_start)):
                current_price = live_price
                timestamp = live_timestamp
            else:
                timestamp = current_bar_timestamp
        else:
            timestamp = current_bar_timestamp
        if current_price <= 0:
            current_price = float(latest_bar.get("close") or fallback_prices.get(fx_symbol, previous_close or 1.0))
        fx_current[currency] = current_price if current_price > 0 else 1.0
        fx_previous[currency] = previous_close if previous_close > 0 else fx_current[currency]
        fx_session = session
        if timestamp is not None:
            fx_as_of = timestamp

    rows: list[dict[str, object]] = []
    previous_total = 0.0
    current_total = 0.0
    local_total = 0.0
    fx_total = 0.0
    session_labels: list[str] = []
    as_of_candidates: list[datetime] = []

    for row in holdings.iter_rows(named=True):
        symbol = str(row["symbol"]).upper()
        currency = str(row["currency"] or "USD").upper()
        quantity = float(row["quantity"])
        meta = chart_meta.get(symbol, {})
        current_price, session, timestamp = _select_quote_price(meta)
        latest_bar = latest_bar_map.get(symbol, {})
        previous_close, _ = _close_at_or_before(
            snapshots=snapshots,
            symbol=symbol,
            timestamp=window_start,
            fallback=_previous_close_from_meta(meta, float(row.get("mark_price") or current_price or 0.0)),
        )
        current_price, current_bar_timestamp = _close_at_or_before(
            snapshots=snapshots,
            symbol=symbol,
            timestamp=window_end,
            fallback=float(latest_bar.get("close") or previous_close or fallback_prices.get(symbol, 0.0) or row.get("mark_price") or 0.0),
        )
        if allow_live_quotes:
            live_price, session, live_timestamp = _select_quote_price(meta)
            if live_price > 0 and (live_timestamp is None or live_timestamp >= (current_bar_timestamp or window_start)):
                current_price = live_price
                timestamp = live_timestamp
            else:
                timestamp = current_bar_timestamp
        else:
            timestamp = current_bar_timestamp

        previous_fx = fx_previous.get(currency, 1.0)
        current_fx = fx_current.get(currency, 1.0)
        decomposition = _decompose_local_then_fx(
            quantity=quantity,
            previous_price=previous_close,
            current_price=current_price,
            previous_fx=previous_fx,
            current_fx=current_fx,
        )
        previous_value = decomposition["previous_value"]
        current_value = decomposition["current_value"]
        pnl = decomposition["pnl"]

        previous_total += previous_value
        current_total += current_value
        local_total += decomposition["local_pnl"]
        fx_total += decomposition["fx_pnl"]
        session_labels.append(session)
        if timestamp is not None:
            as_of_candidates.append(timestamp)

        rows.append(
            {
                "symbol": symbol,
                "quantity": quantity,
                "currency": currency,
                "previous_close": previous_close,
                "current_price": current_price,
                "previous_fx": previous_fx,
                "current_fx": current_fx,
                "previous_value": previous_value,
                "current_value": current_value,
                "local_pnl": decomposition["local_pnl"],
                "fx_pnl": decomposition["fx_pnl"],
                "pnl": pnl,
                "local_return_pct": decomposition["local_return_pct"],
                "fx_return_pct": decomposition["fx_return_pct"],
                "return_pct": decomposition["return_pct"],
            }
        )

    portfolio_return = ((current_total / previous_total) - 1.0) if previous_total > 0 else 0.0
    for row in rows:
        row["contribution_pct"] = (float(row["pnl"]) / previous_total) if previous_total > 0 else 0.0
        row["weight"] = (float(row["previous_value"]) / previous_total) if previous_total > 0 else 0.0

    currency_rows: list[dict[str, object]] = []
    for currency in sorted(currencies):
        bucket = [row for row in rows if str(row["currency"]).upper() == currency]
        if not bucket:
            continue
        previous_value = sum(float(row["previous_value"]) for row in bucket)
        current_value = sum(float(row["current_value"]) for row in bucket)
        local_pnl = sum(float(row["local_pnl"]) for row in bucket)
        fx_pnl = sum(float(row["fx_pnl"]) for row in bucket)
        pnl = local_pnl + fx_pnl
        currency_rows.append(
            {
                "currency": currency,
                "previous_value": previous_value,
                "current_value": current_value,
                "weight": (previous_value / previous_total) if previous_total > 0 else 0.0,
                "local_pnl": local_pnl,
                "fx_pnl": fx_pnl,
                "pnl": pnl,
                "local_return_pct": (local_pnl / previous_value) if previous_value > 0 else 0.0,
                "fx_return_pct": (fx_pnl / (previous_value + local_pnl)) if abs(previous_value + local_pnl) > 1e-12 else 0.0,
                "return_pct": (pnl / previous_value) if previous_value > 0 else 0.0,
            }
        )

    benchmark_meta = chart_meta.get(benchmark_symbol.upper(), {})
    benchmark_current_price, benchmark_session, benchmark_timestamp = _select_quote_price(benchmark_meta)
    benchmark_bar = latest_bar_map.get(benchmark_symbol.upper(), {})
    benchmark_previous_close, _ = _close_at_or_before(
        snapshots=snapshots,
        symbol=benchmark_symbol.upper(),
        timestamp=window_start,
        fallback=_previous_close_from_meta(benchmark_meta, benchmark_current_price),
    )
    benchmark_current_price, benchmark_bar_timestamp = _close_at_or_before(
        snapshots=snapshots,
        symbol=benchmark_symbol.upper(),
        timestamp=window_end,
        fallback=float(benchmark_bar.get("close") or benchmark_previous_close or fallback_prices.get(benchmark_symbol.upper(), 0.0)),
    )
    if allow_live_quotes:
        live_benchmark_price, benchmark_session, live_benchmark_timestamp = _select_quote_price(benchmark_meta)
        if live_benchmark_price > 0 and (
            live_benchmark_timestamp is None or live_benchmark_timestamp >= (benchmark_bar_timestamp or window_start)
        ):
            benchmark_current_price = live_benchmark_price
            benchmark_timestamp = live_benchmark_timestamp
        else:
            benchmark_timestamp = benchmark_bar_timestamp
    else:
        benchmark_timestamp = benchmark_bar_timestamp
    benchmark_currency = str(benchmark_meta.get("currency", "USD")).upper()
    benchmark_prev_fx = fx_previous.get(benchmark_currency, 1.0)
    benchmark_curr_fx = fx_current.get(benchmark_currency, 1.0)
    benchmark_local_return = (
        (benchmark_current_price / benchmark_previous_close) - 1.0
        if benchmark_previous_close > 0
        else 0.0
    )
    benchmark_return = (
        ((benchmark_current_price * benchmark_curr_fx) / (benchmark_previous_close * benchmark_prev_fx)) - 1.0
        if benchmark_previous_close > 0
        else 0.0
    )
    benchmark_current_value = previous_total * (1.0 + benchmark_return)
    benchmark_local_pnl = previous_total * benchmark_local_return
    benchmark_pnl = benchmark_current_value - previous_total

    if benchmark_timestamp is not None:
        as_of_candidates.append(benchmark_timestamp)
    if fx_as_of is not None:
        as_of_candidates.append(fx_as_of)

    benchmark_premarket_open = _trading_period_start(benchmark_meta, "pre")
    benchmark_market_open = _trading_period_start(benchmark_meta, "regular")
    benchmark_market_close = _trading_period_end(benchmark_meta, "regular")
    benchmark_timezone = str(
        benchmark_meta.get("exchangeTimezoneName")
        or ((benchmark_meta.get("currentTradingPeriod") or {}).get("regular") or {}).get("timezone")
        or ""
    )

    session = "closed" if target_date < now_utc.astimezone(PARIS_TZ).date() else (
        benchmark_session if benchmark_session else (session_labels[0] if session_labels else fx_session)
    )
    as_of = max(as_of_candidates).isoformat() if as_of_candidates else datetime.now(timezone.utc).isoformat()

    rows.sort(key=lambda row: float(row["pnl"]), reverse=True)
    series_rows, marker_rows = _build_intraday_focus_series(
        account=account.upper(),
        holdings=holdings,
        bars=intraday_bars,
        chart_meta=chart_meta,
        benchmark_symbol=benchmark_symbol.upper(),
        base_currency=base_currency.upper(),
        focus_date=target_date,
        window_start=window_start,
        window_end=window_end,
    )

    return {
        "account": account.upper(),
        "benchmark": benchmark_symbol.upper(),
        "base_currency": base_currency.upper(),
        "focus_date": target_date,
        "baseline_mode": "paris_midnight",
        "baseline_at": window_start.isoformat(),
        "session": session,
        "as_of": as_of,
        "premarket_open": benchmark_premarket_open.isoformat() if benchmark_premarket_open else None,
        "market_open": benchmark_market_open.isoformat() if benchmark_market_open else None,
        "market_close": benchmark_market_close.isoformat() if benchmark_market_close else None,
        "market_timezone": benchmark_timezone,
        "benchmark_local_return": benchmark_local_return,
        "benchmark_local_pnl": benchmark_local_pnl,
        "portfolio_return": portfolio_return,
        "benchmark_return": benchmark_return,
        "return_gap": portfolio_return - benchmark_return,
        "local_pnl": local_total,
        "fx_pnl": fx_total,
        "local_return": (local_total / previous_total) if previous_total > 0 else 0.0,
        "fx_impact_return": (fx_total / previous_total) if previous_total > 0 else 0.0,
        "portfolio_pnl": current_total - previous_total,
        "benchmark_pnl": benchmark_pnl,
        "previous_value": previous_total,
        "current_value": current_total,
        "benchmark_current_value": benchmark_current_value,
        "rows": rows,
        "currency_rows": currency_rows,
        "series": series_rows,
        "trade_markers": marker_rows,
    }


def current_holdings_from_transactions(account: str | None = None) -> pl.DataFrame:
    return holdings_from_transactions_as_of(account=account)


def holdings_from_transactions_as_of(account: str | None = None, as_of: date | None = None) -> pl.DataFrame:
    tx = read_transaction_ledger(account=account)
    if tx.is_empty():
        return _empty_holdings()

    q = tx.lazy().filter((pl.col("symbol") != "") & (pl.col("quantity_delta") != 0))
    if as_of is not None:
        q = q.filter(pl.col("date") <= pl.lit(as_of))

    qty = q.group_by(["account", "symbol"]).agg(pl.sum("quantity_delta").alias("quantity"))

    currency = (
        tx.lazy()
        .filter(pl.col("date") <= pl.lit(as_of) if as_of is not None else pl.lit(True))
        .filter(pl.col("symbol") != "")
        .sort(["symbol", "date"])
        .group_by(["account", "symbol"])
        .agg(pl.col("currency").last().alias("currency"))
    )

    holdings = (
        qty.join(currency, on=["account", "symbol"], how="left")
        .with_columns(pl.col("currency").fill_null("USD"))
        .filter(pl.col("quantity") > 0)
        .with_columns(
            pl.lit(None, dtype=pl.Float64).alias("mark_price"),
            pl.lit(None, dtype=pl.Float64).alias("market_value"),
        )
        .collect()
    )
    return _ensure_holdings_schema(holdings)


def holdings_for_focus_date(account: str, focus_date: date) -> pl.DataFrame:
    history = read_positions_history(account=account)
    snapshot_date = None
    if not history.is_empty():
        eligible_history = history.filter(pl.col("date") <= pl.lit(focus_date))
        if not eligible_history.is_empty():
            snapshot_date = eligible_history.select(pl.col("date").max()).item()

    tx_holdings = holdings_from_transactions_as_of(account=account, as_of=focus_date)
    if not tx_holdings.is_empty():
        if snapshot_date is not None:
            snapshot = (
                history.lazy()
                .filter(pl.col("date") == pl.lit(snapshot_date))
                .select(["symbol", "currency", "mark_price", "market_value"])
                .collect()
            )
            tx_holdings = (
                tx_holdings.lazy()
                .join(snapshot.lazy(), on="symbol", how="left", suffix="_snapshot")
                .with_columns(
                    pl.coalesce([pl.col("currency"), pl.col("currency_snapshot"), pl.lit("USD")]).alias("currency"),
                    pl.coalesce([pl.col("mark_price_snapshot"), pl.col("mark_price")]).alias("mark_price"),
                    pl.coalesce([pl.col("market_value_snapshot"), pl.col("market_value")]).alias("market_value"),
                )
                .select(["account", "symbol", "quantity", "currency", "mark_price", "market_value"])
                .collect()
            )
        return _ensure_holdings_schema(tx_holdings)

    if snapshot_date is None:
        return _empty_holdings()

    snapshot_holdings = (
        history.lazy()
        .filter((pl.col("date") == pl.lit(snapshot_date)) & (pl.col("quantity") > 0))
        .select(["account", "symbol", "quantity", "currency", "mark_price", "market_value"])
        .collect()
    )
    return _ensure_holdings_schema(snapshot_holdings)


def current_holdings_from_positions(account: str | None = None) -> pl.DataFrame:
    positions = read_current_positions(account=account)
    if positions.is_empty():
        return _empty_holdings()
    current = (
        positions.lazy()
        .select(["account", "symbol", "quantity", "currency", "mark_price", "market_value"])
        .filter(pl.col("quantity") > 0)
        .collect()
    )
    return _ensure_holdings_schema(current)


def live_portfolio_value(base_currency: str = "EUR", account: str | None = None) -> tuple[list[LiveValueRow], float]:
    holdings = current_holdings_from_positions(account=account)
    if holdings.is_empty():
        holdings = current_holdings_from_transactions(account=account)
    if holdings.is_empty():
        return [], 0.0

    symbols = holdings.get_column("symbol").to_list()
    prices = _fetch_last_prices(symbols)

    fx_cache: dict[tuple[str, str], float] = {}
    rows: list[LiveValueRow] = []

    for row in holdings.iter_rows(named=True):
        symbol = str(row["symbol"])
        qty = float(row["quantity"])
        ccy = str(row["currency"] or "USD").upper()
        mark_price = float(row["mark_price"]) if row["mark_price"] is not None else 0.0
        market_value = float(row["market_value"]) if row["market_value"] is not None else 0.0

        price = prices.get(symbol)
        if price is None or price <= 0:
            if mark_price > 0:
                price = mark_price
            elif market_value > 0 and qty > 0:
                price = market_value / qty
            else:
                continue

        fx_to_base = _fx_rate(ccy, base_currency.upper(), fx_cache)
        value_base = qty * price * fx_to_base

        rows.append(
            LiveValueRow(
                account=str(row["account"]),
                symbol=symbol,
                quantity=qty,
                currency=ccy,
                price=price,
                fx_to_base=fx_to_base,
                value_base=value_base,
            )
        )

    total = sum(r.value_base for r in rows)
    return rows, total
