from __future__ import annotations

import argparse
import csv
import io
import json
import time
from dataclasses import asdict, dataclass
from typing import Iterable
from urllib.parse import quote_plus
from urllib.request import Request, urlopen

YAHOO_QUOTE_URL = "https://query1.finance.yahoo.com/v7/finance/quote?symbols={symbols}"
YAHOO_QUOTE_URL_FALLBACK = "https://query2.finance.yahoo.com/v7/finance/quote?symbols={symbols}"
STOOQ_URL = "https://stooq.com/q/l/?s={symbols}&f=sd2t2ohlcv&h&e=csv"
FRANKFURTER_URL = "https://api.frankfurter.app/latest?from={base}&to={quote}"


@dataclass
class AllocationRow:
    symbol: str
    weight_pct: float
    unit_price_usd: float
    target_amount_usd: float
    target_amount_input_ccy: float
    estimated_shares: float


@dataclass
class AllocationResult:
    input_amount: float
    input_currency: str
    amount_usd: float
    fx_rate: float
    rows: list[AllocationRow]


def _fetch_quotes_from_yahoo(symbols: Iterable[str]) -> dict[str, float]:
    clean_symbols = [s.strip().upper() for s in symbols if s and s.strip()]
    if not clean_symbols:
        raise ValueError("No symbols provided")

    payload = None
    encoded_symbols = quote_plus(",".join(clean_symbols))
    urls = [
        YAHOO_QUOTE_URL.format(symbols=encoded_symbols),
        YAHOO_QUOTE_URL_FALLBACK.format(symbols=encoded_symbols),
    ]
    headers = {
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36",
        "Accept": "application/json,text/plain,*/*",
    }

    last_error: Exception | None = None
    for _ in range(3):
        for url in urls:
            try:
                request = Request(url, headers=headers)
                with urlopen(request, timeout=4) as response:  # nosec B310
                    payload = json.loads(response.read().decode("utf-8"))
                    break
            except Exception as exc:  # noqa: BLE001
                last_error = exc
        if payload is not None:
            break
        time.sleep(0.4)

    if payload is None:
        raise ValueError(f"Yahoo quote request failed after retries: {last_error}")

    results = payload.get("quoteResponse", {}).get("result", [])
    prices: dict[str, float] = {}
    for item in results:
        symbol = str(item.get("symbol", "")).upper()
        price = item.get("regularMarketPrice")
        if symbol and isinstance(price, (float, int)) and price > 0:
            prices[symbol] = float(price)

    missing = [s for s in clean_symbols if s not in prices]
    if missing:
        raise ValueError(f"Missing live price for: {', '.join(missing)}")

    return prices


def _fetch_quotes_from_stooq(symbols: Iterable[str]) -> dict[str, float]:
    clean_symbols = [s.strip().upper() for s in symbols if s and s.strip()]
    if not clean_symbols:
        raise ValueError("No symbols provided")

    stooq_prices: dict[str, float] = {}
    for symbol in clean_symbols:
        stooq_symbol = f"{symbol.lower()}.us"
        url = STOOQ_URL.format(symbols=quote_plus(stooq_symbol))
        request = Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Accept": "text/csv,*/*",
            },
        )
        with urlopen(request, timeout=5) as response:  # nosec B310
            raw_csv = response.read().decode("utf-8")

        reader = csv.DictReader(io.StringIO(raw_csv))
        for row in reader:
            close_raw = row.get("Close", "").strip()
            if not close_raw or close_raw.upper() == "N/D":
                continue
            try:
                close = float(close_raw)
            except ValueError:
                continue
            stooq_prices[symbol] = close

    missing = [s for s in clean_symbols if s not in stooq_prices]
    if missing:
        raise ValueError(f"Missing price from Stooq for: {', '.join(missing)}")

    return stooq_prices


def _get_fx_rate_to_usd(input_currency: str) -> float:
    ccy = input_currency.upper()
    if ccy == "USD":
        return 1.0
    if ccy == "EUR":
        try:
            fx = _fetch_quotes_from_yahoo(["EURUSD=X"])
            return fx["EURUSD=X"]
        except Exception:  # noqa: BLE001
            url = FRANKFURTER_URL.format(base="EUR", quote="USD")
            request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json"})
            with urlopen(request, timeout=5) as response:  # nosec B310
                payload = json.loads(response.read().decode("utf-8"))
            rate = payload.get("rates", {}).get("USD")
            if not isinstance(rate, (float, int)) or rate <= 0:
                raise ValueError("Could not fetch EURUSD FX rate")
            return float(rate)
    raise ValueError("Only USD and EUR are supported for now")


def _normalize_weights(symbols: list[str], weights: list[float] | None) -> list[float]:
    if not symbols:
        raise ValueError("symbols cannot be empty")

    if weights is None:
        return [1.0 / len(symbols)] * len(symbols)

    if len(weights) != len(symbols):
        raise ValueError("weights length must match symbols length")

    if any(w < 0 for w in weights):
        raise ValueError("weights must be >= 0")

    total = sum(weights)
    if total <= 0:
        raise ValueError("sum of weights must be > 0")

    return [w / total for w in weights]


def build_portfolio_allocation(
    amount: float,
    symbols: list[str],
    currency: str = "USD",
    weights: list[float] | None = None,
    prices_usd_override: dict[str, float] | None = None,
    fx_rate_override: float | None = None,
) -> AllocationResult:
    if amount <= 0:
        raise ValueError("amount must be > 0")

    clean_symbols = [s.strip().upper() for s in symbols if s and s.strip()]
    if not clean_symbols:
        raise ValueError("symbols cannot be empty")

    normalized_weights = _normalize_weights(clean_symbols, weights)
    if prices_usd_override is not None:
        prices_usd = prices_usd_override
    else:
        try:
            prices_usd = _fetch_quotes_from_yahoo(clean_symbols)
        except Exception:  # noqa: BLE001
            prices_usd = _fetch_quotes_from_stooq(clean_symbols)

    fx_rate = fx_rate_override if fx_rate_override is not None else _get_fx_rate_to_usd(currency)
    if fx_rate <= 0:
        raise ValueError("fx rate must be > 0")

    amount_usd = amount if currency.upper() == "USD" else amount * fx_rate

    rows: list[AllocationRow] = []
    for symbol, weight in zip(clean_symbols, normalized_weights, strict=True):
        unit_price_usd = prices_usd.get(symbol)
        if unit_price_usd is None or unit_price_usd <= 0:
            raise ValueError(f"Invalid or missing price for {symbol}")

        target_usd = amount_usd * weight
        target_input_ccy = target_usd if currency.upper() == "USD" else target_usd / fx_rate

        rows.append(
            AllocationRow(
                symbol=symbol,
                weight_pct=weight * 100.0,
                unit_price_usd=unit_price_usd,
                target_amount_usd=target_usd,
                target_amount_input_ccy=target_input_ccy,
                estimated_shares=target_usd / unit_price_usd,
            )
        )

    return AllocationResult(
        input_amount=amount,
        input_currency=currency.upper(),
        amount_usd=amount_usd,
        fx_rate=fx_rate,
        rows=rows,
    )


def _parse_weights(raw: str | None) -> list[float] | None:
    if not raw:
        return None
    return [float(x.strip()) for x in raw.split(",") if x.strip()]


def _parse_symbols(raw: str) -> list[str]:
    symbols = [x.strip().upper() for x in raw.split(",") if x.strip()]
    if not symbols:
        raise ValueError("Provide at least one symbol")
    return symbols


def main() -> None:
    parser = argparse.ArgumentParser(description="Live portfolio allocation from Yahoo Finance")
    parser.add_argument("--amount", type=float, required=True, help="Budget amount")
    parser.add_argument("--currency", type=str, default="USD", help="USD or EUR")
    parser.add_argument("--symbols", type=str, required=True, help="Comma-separated symbols, ex: AAPL,MSFT,NVDA")
    parser.add_argument("--weights", type=str, default=None, help="Optional comma-separated weights, ex: 0.5,0.3,0.2")
    parser.add_argument("--json", action="store_true", help="Print JSON instead of table")

    args = parser.parse_args()

    result = build_portfolio_allocation(
        amount=args.amount,
        symbols=_parse_symbols(args.symbols),
        currency=args.currency,
        weights=_parse_weights(args.weights),
    )

    if args.json:
        print(json.dumps({**asdict(result), "rows": [asdict(r) for r in result.rows]}, indent=2))
        return

    print(f"Input: {result.input_amount:.2f} {result.input_currency}")
    print(f"FX to USD: {result.fx_rate:.6f}")
    print(f"Budget in USD: {result.amount_usd:.2f}\n")
    print("symbol | weight% | price_usd | target_usd | target_input | est_shares")
    for row in result.rows:
        print(
            f"{row.symbol:6} | {row.weight_pct:7.2f} | {row.unit_price_usd:9.2f} | "
            f"{row.target_amount_usd:10.2f} | {row.target_amount_input_ccy:12.2f} | {row.estimated_shares:10.4f}"
        )


if __name__ == "__main__":
    main()
