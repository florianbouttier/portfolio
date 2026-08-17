from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
from math import prod, sqrt
from statistics import NormalDist
from urllib.parse import quote
from urllib.request import Request, urlopen

import numpy as np
import polars as pl
try:
    import yfinance as yf
except Exception:  # noqa: BLE001
    yf = None

from app.core.config import settings
from app.services.account_symbols import market_symbol_candidates
from app.services.live_valuation import _fx_rate as _live_fx_rate
from app.services.portfolio_data import (
    read_current_positions,
    read_positions_history,
    read_transaction_ledger,
)
from app.services.freshness import build_freshness_contract
from app.services.price_loader import load_prices
from app.services.price_vintages import FrozenPriceHistoryCache

YAHOO_CHART_URL = (
    "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
    "?period1={period1}&period2={period2}&interval=1d&includeAdjustedClose=true&events=div%2Csplits"
)

STANDARD_NORMAL = NormalDist()


@dataclass
class QueryWindow:
    start: date
    end: date


def _date_range(start: date, end: date) -> pl.DataFrame:
    return pl.DataFrame({"date": pl.date_range(start, end, interval="1d", eager=True)})


def _safe_float(value: float | None) -> float:
    if value is None or np.isnan(value):
        return 0.0
    return float(value)


def _investable_symbol_expr() -> pl.Expr:
    # IBKR Flex emits FX conversion rows such as EUR.USD; those are funding legs, not investable holdings.
    return (
        (pl.col("symbol") != "")
        & (~pl.col("symbol").str.contains(r"^[A-Z]{3}\.[A-Z]{3}$"))
    )


def _xirr(cashflows: list[tuple[date, float]]) -> float:
    cleaned = [(dt, float(val)) for dt, val in cashflows if abs(val) > 1e-12]
    if len(cleaned) < 2:
        return 0.0

    values = np.array([cf[1] for cf in cleaned], dtype=np.float64)
    if not (np.any(values > 0) and np.any(values < 0)):
        return 0.0

    t0 = cleaned[0][0]
    years = np.array([(cf[0] - t0).days / 365.25 for cf in cleaned], dtype=np.float64)

    def npv(rate: float) -> float:
        return float(np.sum(values / np.power(1.0 + rate, years)))

    low_candidates = [-0.5, -0.9, -0.99, -0.999, -0.9999, -0.99999, -0.999999, -0.9999999]
    high_candidates = [0.0, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0, 25.0, 50.0]

    low = None
    high = None
    f_low = None
    f_high = None

    for candidate in low_candidates:
        f_candidate = npv(candidate)
        if np.isnan(f_candidate):
            continue
        low = candidate
        f_low = f_candidate
        break

    if low is None or f_low is None:
        return 0.0

    for candidate in high_candidates:
        f_candidate = npv(candidate)
        if np.isnan(f_candidate):
            continue
        high = candidate
        f_high = f_candidate
        if f_low * f_high <= 0:
            break

    if high is None or f_high is None or f_low * f_high > 0:
        prev_rate = low_candidates[-1]
        prev_value = npv(prev_rate)
        for candidate in reversed(low_candidates[:-1]):
            f_candidate = npv(candidate)
            if np.isnan(f_candidate):
                continue
            if f_candidate * prev_value <= 0:
                low = candidate
                high = prev_rate
                f_low = f_candidate
                f_high = prev_value
                break
            prev_rate = candidate
            prev_value = f_candidate
        else:
            return 0.0

    for _ in range(200):
        mid = (low + high) / 2.0
        f_mid = npv(mid)
        if abs(f_mid) < 1e-10:
            return mid
        if f_low * f_mid < 0:
            high = mid
            f_high = f_mid
        else:
            low = mid
            f_low = f_mid
    return (low + high) / 2.0


def _modified_dietz(
    start_date: date,
    end_date: date,
    initial_value: float,
    final_value: float,
    external_flows: list[tuple[date, float]],
    internal_flows: list[tuple[date, float]],
) -> float:
    total_days = max((end_date - start_date).days, 1)
    weighted_capital = initial_value
    net_external = 0.0
    net_internal = 0.0

    for flow_date, amount in external_flows:
        weight = max((end_date - flow_date).days, 0) / total_days
        weighted_capital += amount * weight
        net_external += amount

    for _, amount in internal_flows:
        net_internal += amount

    if abs(weighted_capital) < 1e-12:
        return 0.0

    return (final_value - initial_value - net_external + net_internal) / weighted_capital


class AnalyticsEngine:
    def __init__(self) -> None:
        self.prices = load_prices()
        self.price_vintages = FrozenPriceHistoryCache(settings.price_vintages_dir)

    def refresh_prices(self) -> None:
        self.prices = load_prices()

    def freshness_contract(self, account: str, *, as_of: date | None = None) -> dict[str, object]:
        payload = build_freshness_contract(
            positions=read_positions_history(account=account),
            transactions=read_transaction_ledger(account=account),
            prices=self.prices,
            as_of=as_of or date.today(),
        )
        return {"account": account, **payload}

    def _transactions(self, account: str | None = None) -> pl.DataFrame:
        return read_transaction_ledger(account=account)

    def _investable_transactions(self, account: str | None = None) -> pl.DataFrame:
        return self._transactions(account).filter(_investable_symbol_expr())

    def _empty_window_performance_panel(self) -> pl.DataFrame:
        return pl.DataFrame(
            {
                "date": [],
                "symbol": [],
                "currency": [],
                "value_local": [],
                "prev_value_local": [],
                "trade_flow_local": [],
                "internal_flow_local": [],
                "local_numerator_local": [],
                "daily_local_return": [],
                "fx_rate": [],
                "prev_fx_rate": [],
                "value_base": [],
                "start_value_base": [],
                "local_step_pnl_base": [],
                "fx_step_pnl_base": [],
                "total_step_pnl_base": [],
            }
        )

    def _window_cash_internal_flow_panel(
        self,
        account: str,
        start: date,
        end: date,
        base_currency: str,
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> pl.DataFrame:
        if include_symbols or exclude_symbols:
            return self._empty_window_performance_panel()

        tx = self._transactions(account)
        if tx.is_empty():
            return self._empty_window_performance_panel()

        cash_flows = (
            tx.lazy()
            .with_columns(_investable_symbol_expr().alias("is_investable_symbol"))
            .filter(
                (pl.col("date") >= pl.lit(start))
                & (pl.col("date") <= pl.lit(end))
                & (~pl.col("is_investable_symbol"))
                & (pl.col("internal_flow") != 0)
            )
            .with_columns(
                pl.col("currency").fill_null(base_currency.upper()).str.to_uppercase().alias("currency"),
            )
            .with_columns(
                pl.when(pl.col("action").str.to_uppercase() == "TAX")
                .then(pl.lit("Cash tax"))
                .when(pl.col("action").str.to_uppercase() == "FEE")
                .then(pl.lit("Cash fee"))
                .when(pl.col("action").str.to_uppercase() == "DIVIDEND")
                .then(pl.lit("Cash dividend"))
                .when(pl.col("action").str.to_uppercase() == "INTEREST")
                .then(pl.lit("Cash interest"))
                .otherwise(pl.lit("Cash flow"))
                .alias("symbol"),
            )
            .group_by(["date", "symbol", "currency"])
            .agg(pl.sum("internal_flow").alias("internal_flow_local"))
            .collect()
        )

        if cash_flows.is_empty():
            return self._empty_window_performance_panel()

        currencies = cash_flows.get_column("currency").unique().to_list()
        fx_frames = [
            self._fx_history_series(currency, base_currency.upper(), start, end).with_columns(
                pl.lit(currency).alias("currency")
            )
            for currency in currencies
        ]
        fx_panel = (
            pl.concat(fx_frames, how="vertical_relaxed")
            if fx_frames
            else pl.DataFrame({"date": [], "currency": [], "fx_rate": []})
        )
        fx_panel = (
            fx_panel.lazy()
            .sort(["currency", "date"])
            .with_columns(pl.col("fx_rate").shift(1).over("currency").fill_null(pl.col("fx_rate")).alias("prev_fx_rate"))
            .collect()
        )

        return (
            cash_flows.lazy()
            .join(fx_panel.lazy(), on=["date", "currency"], how="left")
            .with_columns(
                pl.col("fx_rate").fill_null(1.0),
                pl.col("prev_fx_rate").fill_null(pl.col("fx_rate")).fill_null(1.0),
                pl.lit(0.0).alias("value_local"),
                pl.lit(0.0).alias("prev_value_local"),
                pl.lit(0.0).alias("trade_flow_local"),
                pl.col("internal_flow_local").alias("local_numerator_local"),
                pl.lit(0.0).alias("daily_local_return"),
                pl.lit(0.0).alias("value_base"),
                pl.lit(0.0).alias("start_value_base"),
            )
            .with_columns(
                (pl.col("internal_flow_local") * pl.col("prev_fx_rate")).alias("local_step_pnl_base"),
                pl.lit(0.0).alias("fx_step_pnl_base"),
            )
            .with_columns((pl.col("local_step_pnl_base") + pl.col("fx_step_pnl_base")).alias("total_step_pnl_base"))
            .select(
                [
                    "date",
                    "symbol",
                    "currency",
                    "value_local",
                    "prev_value_local",
                    "trade_flow_local",
                    "internal_flow_local",
                    "local_numerator_local",
                    "daily_local_return",
                    "fx_rate",
                    "prev_fx_rate",
                    "value_base",
                    "start_value_base",
                    "local_step_pnl_base",
                    "fx_step_pnl_base",
                    "total_step_pnl_base",
                ]
            )
            .collect()
        )

    def _positions_latest(self, account: str | None = None) -> pl.DataFrame:
        pos = read_current_positions(account=account)
        if pos.is_empty():
            return pl.DataFrame(
                {"account": [], "symbol": [], "mark_price": [], "market_value": [], "quantity": [], "date": []}
            )
        return pos.select(["account", "symbol", "mark_price", "market_value", "quantity", "date", "currency"])

    def _fetch_yfinance_history(self, symbols: list[str], start: date, end: date) -> pl.DataFrame:
        if not symbols:
            return pl.DataFrame({"date": [], "symbol": [], "close": []})
        if yf is None:
            return pl.DataFrame({"date": [], "symbol": [], "close": []})

        try:
            data = yf.download(
                tickers=symbols,
                start=start.isoformat(),
                end=end.isoformat(),
                interval="1d",
                auto_adjust=False,
                threads=True,
                progress=False,
                group_by="ticker",
            )
        except Exception:
            return pl.DataFrame({"date": [], "symbol": [], "close": []})

        rows: list[dict[str, object]] = []
        try:
            if len(symbols) == 1:
                symbol = symbols[0]
                close_series = data.get("Close")
                if close_series is not None:
                    for idx, val in close_series.dropna().items():
                        rows.append({"date": idx.date(), "symbol": symbol, "close": float(val)})
            elif getattr(data.columns, "nlevels", 1) == 2:
                for symbol in symbols:
                    if symbol not in data:
                        continue
                    close_series = data[symbol]["Close"].dropna()
                    for idx, val in close_series.items():
                        rows.append({"date": idx.date(), "symbol": symbol, "close": float(val)})
        except Exception:
            return pl.DataFrame({"date": [], "symbol": [], "close": []})

        if not rows:
            frame = pl.DataFrame({"date": [], "symbol": [], "close": []})
        else:
            frame = pl.from_dicts(rows).with_columns(
                pl.col("date").cast(pl.Date),
                pl.col("symbol").cast(pl.Utf8),
                pl.col("close").cast(pl.Float64),
            )

        present = set(frame.get_column("symbol").to_list()) if not frame.is_empty() else set()
        fallback_frames: list[pl.DataFrame] = []
        for symbol in symbols:
            if symbol in present:
                continue
            for candidate in market_symbol_candidates(symbol)[1:]:
                candidate_frame = self._fetch_yfinance_history([candidate], start, end)
                if candidate_frame.is_empty():
                    continue
                fallback_frames.append(candidate_frame.with_columns(pl.lit(symbol).alias("symbol")))
                break

        if fallback_frames:
            frame = pl.concat([frame, *fallback_frames], how="vertical_relaxed") if not frame.is_empty() else pl.concat(
                fallback_frames,
                how="vertical_relaxed",
            )

        if frame.is_empty():
            return frame
        return frame.with_columns(
            pl.col("date").cast(pl.Date),
            pl.col("symbol").cast(pl.Utf8),
            pl.col("close").cast(pl.Float64),
        )

    def _fetch_yahoo_chart_history(self, symbol: str, start: date, end: date) -> pl.DataFrame:
        return self._fetch_yahoo_chart_history_candidate(symbol, symbol, start, end)

    def _fetch_yahoo_chart_history_candidate(
        self,
        requested_symbol: str,
        fetch_symbol: str,
        start: date,
        end: date,
    ) -> pl.DataFrame:
        start_dt = datetime.combine(start, datetime.min.time(), tzinfo=timezone.utc)
        end_dt = datetime.combine(end + timedelta(days=1), datetime.min.time(), tzinfo=timezone.utc)
        url = YAHOO_CHART_URL.format(
            symbol=quote(fetch_symbol, safe=""),
            period1=int(start_dt.timestamp()),
            period2=int(end_dt.timestamp()),
        )
        request = Request(url, headers={"User-Agent": "Mozilla/5.0", "Accept": "application/json,text/plain,*/*"})
        try:
            with urlopen(request, timeout=6) as response:  # nosec B310
                payload = json.loads(response.read().decode("utf-8"))
        except Exception:
            if requested_symbol == fetch_symbol:
                for candidate in market_symbol_candidates(requested_symbol)[1:]:
                    retry = self._fetch_yahoo_chart_history_candidate(requested_symbol, candidate, start, end)
                    if not retry.is_empty():
                        return retry
            return pl.DataFrame({"date": [], "symbol": [], "close": []})

        result = payload.get("chart", {}).get("result", [])
        if not result:
            if requested_symbol == fetch_symbol:
                for candidate in market_symbol_candidates(requested_symbol)[1:]:
                    retry = self._fetch_yahoo_chart_history_candidate(requested_symbol, candidate, start, end)
                    if not retry.is_empty():
                        return retry
            return pl.DataFrame({"date": [], "symbol": [], "close": []})

        timestamps = result[0].get("timestamp", []) or []
        quotes = ((result[0].get("indicators") or {}).get("quote") or [{}])[0]
        closes = quotes.get("close", []) or []

        rows: list[dict[str, object]] = []
        for ts, close in zip(timestamps, closes, strict=False):
            if close is None:
                continue
            rows.append(
                {
                    "date": datetime.fromtimestamp(int(ts), tz=timezone.utc).date(),
                    "symbol": requested_symbol,
                    "close": float(close),
                }
            )

        if not rows:
            return pl.DataFrame({"date": [], "symbol": [], "close": []})
        return pl.from_dicts(rows).with_columns(
            pl.col("date").cast(pl.Date),
            pl.col("symbol").cast(pl.Utf8),
            pl.col("close").cast(pl.Float64),
        )

    def _local_prices_for_symbols(self, symbols: list[str], start: date, end: date) -> pl.DataFrame:
        symbol_alias_map: dict[str, str] = {}
        candidate_symbols: list[str] = []
        for symbol in symbols:
            for candidate in market_symbol_candidates(symbol):
                if candidate not in symbol_alias_map:
                    symbol_alias_map[candidate] = symbol
                    candidate_symbols.append(candidate)

        if not candidate_symbols:
            return pl.DataFrame({"date": [], "symbol": [], "close": []})

        return (
            self.prices.lazy()
            .filter(
                (pl.col("symbol").is_in(candidate_symbols))
                & (pl.col("date") >= pl.lit(start))
                & (pl.col("date") <= pl.lit(end))
            )
            .with_columns(
                pl.col("symbol")
                .replace_strict(symbol_alias_map, return_dtype=pl.Utf8)
                .alias("symbol")
            )
            .select(["date", "symbol", "close"])
            .collect()
        )

    def _prices_for_symbols(self, symbols: list[str], start: date, end: date, account: str) -> pl.DataFrame:
        px = self._local_prices_for_symbols(symbols, start, end)

        present = set(px.select("symbol").unique().get_column("symbol").to_list()) if not px.is_empty() else set()
        local_ranges = (
            px.lazy()
            .group_by("symbol")
            .agg(
                pl.col("date").min().alias("min_date"),
                pl.col("date").max().alias("max_date"),
            )
            .collect()
            if not px.is_empty()
            else pl.DataFrame({"symbol": [], "min_date": [], "max_date": []})
        )
        range_map = {row["symbol"]: (row["min_date"], row["max_date"]) for row in local_ranges.to_dicts()}
        missing = [s for s in symbols if s not in present]
        partial = [
            s
            for s in symbols
            if s in present and (
                range_map[s][0] is None
                or range_map[s][1] is None
                or start < range_map[s][0]
                or end > range_map[s][1]
            )
        ]
        remote_candidates = list(dict.fromkeys([*missing, *partial]))

        if remote_candidates:
            ypx = self.price_vintages.resolve(
                provider="yfinance",
                symbols=remote_candidates,
                start=start,
                end=end,
                fetch=lambda: self._fetch_yfinance_history(
                    remote_candidates, start, end
                ),
            )
            if not ypx.is_empty():
                px = pl.concat([px, ypx], how="vertical_relaxed") if not px.is_empty() else ypx

        present = set(px.select("symbol").unique().get_column("symbol").to_list()) if not px.is_empty() else set()
        local_ranges = (
            px.lazy()
            .group_by("symbol")
            .agg(
                pl.col("date").min().alias("min_date"),
                pl.col("date").max().alias("max_date"),
            )
            .collect()
            if not px.is_empty()
            else pl.DataFrame({"symbol": [], "min_date": [], "max_date": []})
        )
        range_map = {row["symbol"]: (row["min_date"], row["max_date"]) for row in local_ranges.to_dicts()}
        missing = [s for s in symbols if s not in present]
        partial = [
            s
            for s in symbols
            if s in present and (
                range_map[s][0] is None
                or range_map[s][1] is None
                or start < range_map[s][0]
                or end > range_map[s][1]
            )
        ]
        remote_candidates = list(dict.fromkeys([*missing, *partial]))
        if remote_candidates:
            yahoo_rows = [
                self.price_vintages.resolve(
                    provider="yahoo-chart",
                    symbols=[symbol],
                    start=start,
                    end=end,
                    fetch=lambda symbol=symbol: self._fetch_yahoo_chart_history(
                        symbol, start, end
                    ),
                )
                for symbol in remote_candidates
            ]
            yahoo_rows = [frame for frame in yahoo_rows if not frame.is_empty()]
            if yahoo_rows:
                ypx = pl.concat(yahoo_rows, how="vertical_relaxed")
                px = pl.concat([px, ypx], how="vertical_relaxed") if not px.is_empty() else ypx

        present = set(px.select("symbol").unique().get_column("symbol").to_list()) if not px.is_empty() else set()
        missing = [s for s in symbols if s not in present]
        if missing:
            pos_latest = self._positions_latest(account=account)
            if not pos_latest.is_empty():
                mark_map = {
                    row["symbol"]: float(row["mark_price"])
                    for row in pos_latest.to_dicts()
                    if row.get("symbol") in missing and row.get("mark_price") is not None and float(row["mark_price"]) > 0
                }
                if mark_map:
                    cal = _date_range(start, end)
                    fallback_rows = (
                        pl.DataFrame({"symbol": list(mark_map.keys())})
                        .lazy()
                        .join(cal.lazy(), how="cross")
                        .with_columns(
                            pl.col("symbol")
                            .replace_strict(mark_map, return_dtype=pl.Float64)
                            .alias("close")
                        )
                        .select(["date", "symbol", "close"])
                        .collect()
                    )
                    px = pl.concat([px, fallback_rows], how="vertical_relaxed") if not px.is_empty() else fallback_rows

        if px.is_empty():
            return px
        return px.sort(["symbol", "date"]).unique(subset=["date", "symbol"], keep="last")

    def _window_from_data(self, account: str, start: date | None, end: date | None) -> QueryWindow:
        bounds = self.account_bounds(account)
        return QueryWindow(start=start or bounds.start, end=end or bounds.end)

    def _finalize_series(self, base: pl.DataFrame, flow_adjust_col: str = "external_flow") -> pl.DataFrame:
        if base.is_empty():
            return base

        columns = base.columns
        frame = base.lazy().sort("date").with_columns(
            pl.col("value").fill_null(0.0),
            pl.col("external_flow").fill_null(0.0),
            pl.col("internal_flow").fill_null(0.0),
        )

        if flow_adjust_col in columns:
            frame = frame.with_columns(pl.col(flow_adjust_col).fill_null(0.0))
            flow_adjust_expr = pl.col(flow_adjust_col)
        else:
            flow_adjust_expr = pl.col("external_flow")

        series = (
            frame
            .with_columns(pl.col("value").shift(1).fill_null(0.0).alias("prev_value"))
            .with_columns(
                pl.when(pl.col("prev_value") > 0)
                .then(
                    (
                        pl.col("value")
                        - pl.col("prev_value")
                        - flow_adjust_expr
                        + pl.col("internal_flow")
                    )
                    / pl.col("prev_value")
                )
                .otherwise(0.0)
                .alias("daily_return")
            )
            .drop(
                [
                    col
                    for col in ["prev_value", "trade_flow"]
                    if col in columns or col == "prev_value"
                ]
            )
            .collect()
        )
        return self._decorate_series_returns(series)

    def _decorate_series_returns(self, series: pl.DataFrame) -> pl.DataFrame:
        if series.is_empty():
            return series

        return (
            series.lazy()
            .sort("date")
            .with_columns(pl.col("daily_return").fill_null(0.0))
            .with_columns((pl.col("daily_return") + 1.0).cum_prod().alias("wealth_index"))
            .with_columns(pl.col("wealth_index").cum_max().alias("peak"))
            .with_columns(
                pl.when(pl.col("peak") > 0)
                .then(pl.col("wealth_index") / pl.col("peak") - 1.0)
                .otherwise(0.0)
                .alias("drawdown")
            )
            .with_columns(
                pl.col("daily_return")
                .rolling_mean(window_size=63, min_samples=21)
                .alias("rolling_mean_63"),
                pl.col("daily_return")
                .rolling_std(window_size=63, min_samples=21)
                .alias("rolling_std_63"),
            )
            .with_columns(
                pl.when(pl.col("rolling_std_63") > 0)
                .then((pl.col("rolling_mean_63") / pl.col("rolling_std_63")) * sqrt(252.0))
                .otherwise(0.0)
                .alias("rolling_sharpe_63")
            )
            .drop(["wealth_index", "peak", "rolling_mean_63", "rolling_std_63"], strict=False)
            .collect()
        )

    def account_bounds(self, account: str) -> QueryWindow:
        tx = self._transactions(account)
        if tx.is_empty():
            today = date.today()
            return QueryWindow(start=today, end=today)

        min_tx = tx.select(pl.col("date").min()).item()
        max_tx = tx.select(pl.col("date").max()).item()

        pos_latest = self._positions_latest(account)
        max_bound = max_tx
        if not pos_latest.is_empty():
            pos_max = pos_latest.select(pl.col("date").max()).item()
            if pos_max is not None:
                max_bound = max(max_bound, pos_max)

        return QueryWindow(start=min_tx, end=max_bound)

    def _selected_symbols(
        self,
        account: str,
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
        end: date | None = None,
    ) -> list[str]:
        investable_tx = self._investable_transactions(account)
        if end is not None:
            investable_tx = investable_tx.filter(pl.col("date") <= pl.lit(end))

        symbols = (
            investable_tx.filter(pl.col("quantity_delta") != 0)
            .select("symbol")
            .unique()
            .get_column("symbol")
            .to_list()
        )
        if include_symbols:
            include_upper = {symbol.upper() for symbol in include_symbols}
            symbols = [symbol for symbol in symbols if symbol in include_upper]
        if exclude_symbols:
            exclude_upper = {symbol.upper() for symbol in exclude_symbols}
            symbols = [symbol for symbol in symbols if symbol not in exclude_upper]
        return symbols

    def _daily_symbol_values(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> pl.DataFrame:
        window = self._window_from_data(account, start, end)
        bounds = self.account_bounds(account)
        symbols = self._selected_symbols(
            account,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
            end=window.end,
        )
        if not symbols:
            return pl.DataFrame({"date": [], "symbol": [], "quantity": [], "close": [], "value": [], "weight": []})

        calendar = _date_range(bounds.start, window.end)
        investable_tx = self._investable_transactions(account)
        trades = (
            investable_tx.filter((pl.col("symbol").is_in(symbols)) & (pl.col("quantity_delta") != 0))
            .group_by(["date", "symbol"])
            .agg(pl.sum("quantity_delta").alias("qty_change"))
        )

        symbol_frame = pl.DataFrame({"symbol": symbols})
        qty_daily = (
            symbol_frame.lazy()
            .join(calendar.lazy(), how="cross")
            .join(trades.lazy(), on=["date", "symbol"], how="left")
            .with_columns(pl.col("qty_change").fill_null(0.0))
            .sort(["symbol", "date"])
            .with_columns(pl.col("qty_change").cum_sum().over("symbol").alias("quantity"))
            .select(["date", "symbol", "quantity"])
            .collect()
        )

        prices = self._prices_for_symbols(symbols, bounds.start, window.end, account)
        if prices.is_empty():
            return pl.DataFrame({"date": [], "symbol": [], "quantity": [], "close": [], "value": [], "weight": []})

        price_panel = (
            symbol_frame.lazy()
            .join(calendar.lazy(), how="cross")
            .join(prices.lazy(), on=["date", "symbol"], how="left")
            .sort(["symbol", "date"])
            .with_columns(pl.col("close").forward_fill().over("symbol"))
            .with_columns(pl.col("close").fill_null(0.0))
            .select(["date", "symbol", "close"])
            .collect()
        )

        return (
            qty_daily.lazy()
            .join(price_panel.lazy(), on=["date", "symbol"], how="left")
            .with_columns((pl.col("quantity") * pl.col("close")).alias("value"))
            .join(
                qty_daily.lazy()
                .join(price_panel.lazy(), on=["date", "symbol"], how="left")
                .with_columns((pl.col("quantity") * pl.col("close")).alias("value"))
                .group_by("date")
                .agg(pl.sum("value").alias("total_value")),
                on="date",
                how="left",
            )
            .with_columns(
                pl.when(pl.col("total_value") > 0)
                .then(pl.col("value") / pl.col("total_value"))
                .otherwise(0.0)
                .alias("weight")
            )
            .filter((pl.col("date") >= pl.lit(window.start)) & (pl.col("date") <= pl.lit(window.end)))
            .filter(pl.col("value") > 0)
            .select(["date", "symbol", "quantity", "close", "value", "weight"])
            .collect()
        )

    def _held_symbols_in_window(
        self,
        account: str,
        start: date,
        end: date,
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> list[str]:
        bounds = self.account_bounds(account)
        symbols = self._selected_symbols(
            account,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
            end=end,
        )
        if not symbols:
            return []

        calendar = _date_range(bounds.start, end)
        trades = (
            self._investable_transactions(account)
            .filter((pl.col("symbol").is_in(symbols)) & (pl.col("quantity_delta") != 0))
            .group_by(["date", "symbol"])
            .agg(pl.sum("quantity_delta").alias("qty_change"))
        )
        held = (
            pl.DataFrame({"symbol": symbols})
            .lazy()
            .join(calendar.lazy(), how="cross")
            .join(trades.lazy(), on=["date", "symbol"], how="left")
            .with_columns(pl.col("qty_change").fill_null(0.0))
            .sort(["symbol", "date"])
            .with_columns(pl.col("qty_change").cum_sum().over("symbol").alias("quantity"))
            .filter((pl.col("date") >= pl.lit(start)) & (pl.col("quantity").abs() > 1e-12))
            .select("symbol")
            .unique()
            .sort("symbol")
            .collect()
        )
        return held.get_column("symbol").to_list()

    def _symbol_currency_map(
        self,
        account: str,
        symbols: list[str],
        end: date | None = None,
    ) -> dict[str, str]:
        if not symbols:
            return {}

        tx = self._investable_transactions(account).filter(pl.col("symbol").is_in(symbols))
        if end is not None:
            tx = tx.filter(pl.col("date") <= pl.lit(end))

        tx_map = (
            tx.lazy()
            .sort(["symbol", "date"])
            .group_by("symbol")
            .agg(pl.col("currency").last().alias("currency"))
            .collect()
            .to_dicts()
            if not tx.is_empty()
            else []
        )
        currency_map = {str(row["symbol"]): str(row["currency"] or "USD").upper() for row in tx_map}

        missing = [symbol for symbol in symbols if symbol not in currency_map]
        if missing:
            positions = self._positions_latest(account=account)
            if not positions.is_empty():
                for row in positions.filter(pl.col("symbol").is_in(missing)).iter_rows(named=True):
                    currency_map[str(row["symbol"])] = str(row.get("currency") or "USD").upper()

        return {symbol: currency_map.get(symbol, "USD") for symbol in symbols}

    def _selection_series(
        self,
        account: str,
        symbols: list[str],
        start: date | None = None,
        end: date | None = None,
    ) -> pl.DataFrame:
        window = self._window_from_data(account, start, end)
        bounds = self.account_bounds(account)
        tx = self._transactions(account)
        investable_tx = self._investable_transactions(account)
        if tx.is_empty() or not symbols:
            return _date_range(window.start, window.end).with_columns(
                pl.lit(0.0).alias("value"),
                pl.lit(0.0).alias("external_flow"),
                pl.lit(0.0).alias("internal_flow"),
                pl.lit(0.0).alias("daily_return"),
                pl.lit(0.0).alias("drawdown"),
                pl.lit(0.0).alias("rolling_sharpe_63"),
            )

        calendar = _date_range(bounds.start, window.end)

        trades = (
            investable_tx.filter((pl.col("symbol").is_in(symbols)) & (pl.col("quantity_delta") != 0))
            .group_by(["date", "symbol"])
            .agg(pl.sum("quantity_delta").alias("qty_change"))
        )

        symbol_frame = pl.DataFrame({"symbol": symbols})
        qty_daily = (
            symbol_frame.lazy()
            .join(calendar.lazy(), how="cross")
            .join(trades.lazy(), on=["date", "symbol"], how="left")
            .with_columns(pl.col("qty_change").fill_null(0.0))
            .sort(["symbol", "date"])
            .with_columns(pl.col("qty_change").cum_sum().over("symbol").alias("quantity"))
            .select(["date", "symbol", "quantity"])
            .collect()
        )

        px = self._prices_for_symbols(symbols, bounds.start, window.end, account)
        if px.is_empty():
            return _date_range(window.start, window.end).with_columns(
                pl.lit(0.0).alias("value"),
                pl.lit(0.0).alias("external_flow"),
                pl.lit(0.0).alias("internal_flow"),
                pl.lit(0.0).alias("daily_return"),
                pl.lit(0.0).alias("drawdown"),
                pl.lit(0.0).alias("rolling_sharpe_63"),
            )

        price_panel = (
            symbol_frame.lazy()
            .join(calendar.lazy(), how="cross")
            .join(px.lazy(), on=["date", "symbol"], how="left")
            .sort(["symbol", "date"])
            .with_columns(pl.col("close").forward_fill().over("symbol"))
            .with_columns(pl.col("close").fill_null(0.0))
            .select(["date", "symbol", "close"])
            .collect()
        )

        daily_value = (
            qty_daily.lazy()
            .join(price_panel.lazy(), on=["date", "symbol"], how="left")
            .with_columns((pl.col("quantity") * pl.col("close")).alias("value"))
            .group_by("date")
            .agg(pl.sum("value").alias("value"))
            .collect()
        )

        flows = (
            investable_tx.filter(pl.col("symbol").is_in(symbols))
            .lazy()
            .with_columns(
                pl.when(pl.col("action") == "BUY")
                .then((-pl.col("amount") - pl.col("fees")).clip(lower_bound=0.0))
                .when(pl.col("action") == "SELL")
                .then(-(pl.col("amount") + pl.col("fees")).clip(lower_bound=0.0))
                .otherwise(0.0)
                .alias("trade_flow"),
                pl.when(pl.col("action").is_in(["BUY", "SELL"]))
                .then(-pl.col("fees"))
                .otherwise(0.0)
                .alias("trade_fee_flow"),
            )
            .group_by("date")
            .agg(
                pl.sum("trade_flow").alias("external_flow"),
                (pl.sum("internal_flow") + pl.sum("trade_fee_flow")).alias("internal_flow"),
                pl.sum("trade_flow").alias("trade_flow"),
            )
            .collect()
        )

        base = (
            calendar.lazy()
            .join(daily_value.lazy(), on="date", how="left")
            .join(flows.lazy(), on="date", how="left")
            .with_columns(
                pl.col("value").fill_null(0.0),
                pl.col("external_flow").fill_null(0.0),
                pl.col("internal_flow").fill_null(0.0),
                pl.col("trade_flow").fill_null(0.0),
            )
            .collect()
        )

        return self._finalize_series(
            base.filter((pl.col("date") >= pl.lit(window.start)) & (pl.col("date") <= pl.lit(window.end))),
            flow_adjust_col="trade_flow",
        )

    def _window_symbol_performance_panel(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        base_currency: str = "EUR",
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> pl.DataFrame:
        window = self._window_from_data(account, start, end)
        bounds = self.account_bounds(account)
        symbols = self._selected_symbols(
            account,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
            end=window.end,
        )
        if not symbols:
            return self._empty_window_performance_panel()

        calendar = _date_range(bounds.start, window.end)
        investable_tx = self._investable_transactions(account)

        trades = (
            investable_tx.filter((pl.col("symbol").is_in(symbols)) & (pl.col("quantity_delta") != 0))
            .group_by(["date", "symbol"])
            .agg(pl.sum("quantity_delta").alias("qty_change"))
        )

        symbol_frame = pl.DataFrame({"symbol": symbols})
        qty_daily = (
            symbol_frame.lazy()
            .join(calendar.lazy(), how="cross")
            .join(trades.lazy(), on=["date", "symbol"], how="left")
            .with_columns(pl.col("qty_change").fill_null(0.0))
            .sort(["symbol", "date"])
            .with_columns(pl.col("qty_change").cum_sum().over("symbol").alias("quantity"))
            .select(["date", "symbol", "quantity"])
            .collect()
        )

        prices = self._prices_for_symbols(symbols, bounds.start, window.end, account)
        if prices.is_empty():
            return self._empty_window_performance_panel()

        price_panel = (
            symbol_frame.lazy()
            .join(calendar.lazy(), how="cross")
            .join(prices.lazy(), on=["date", "symbol"], how="left")
            .sort(["symbol", "date"])
            .with_columns(pl.col("close").forward_fill().over("symbol"))
            .with_columns(pl.col("close").fill_null(0.0))
            .select(["date", "symbol", "close"])
            .collect()
        )

        flow_panel = (
            investable_tx.filter((pl.col("symbol").is_in(symbols)) & (pl.col("date") <= pl.lit(window.end)))
            .lazy()
            .with_columns(
                pl.when(pl.col("action") == "BUY")
                .then((-pl.col("amount") - pl.col("fees")).clip(lower_bound=0.0))
                .when(pl.col("action") == "SELL")
                .then(-(pl.col("amount") + pl.col("fees")).clip(lower_bound=0.0))
                .otherwise(0.0)
                .alias("trade_flow_local"),
                pl.when(pl.col("action").is_in(["BUY", "SELL"]))
                .then(-pl.col("fees"))
                .otherwise(pl.col("internal_flow"))
                .alias("internal_flow_local"),
            )
            .group_by(["date", "symbol"])
            .agg(
                pl.sum("trade_flow_local").alias("trade_flow_local"),
                pl.sum("internal_flow_local").alias("internal_flow_local"),
            )
            .collect()
        )

        currency_map = self._symbol_currency_map(account, symbols, end=window.end)
        currency_frame = pl.DataFrame(
            {
                "symbol": symbols,
                "currency": [currency_map.get(symbol, "USD").upper() for symbol in symbols],
            }
        )

        currencies = sorted({currency_map.get(symbol, "USD").upper() for symbol in symbols})
        fx_frames = [
            self._fx_history_series(currency, base_currency.upper(), window.start, window.end).with_columns(
                pl.lit(currency).alias("currency")
            )
            for currency in currencies
        ]
        fx_panel = (
            pl.concat(fx_frames, how="vertical_relaxed")
            if fx_frames
            else pl.DataFrame({"date": [], "currency": [], "fx_rate": []})
        )

        panel = (
            qty_daily.lazy()
            .join(price_panel.lazy(), on=["date", "symbol"], how="left")
            .join(flow_panel.lazy(), on=["date", "symbol"], how="left")
            .join(currency_frame.lazy(), on="symbol", how="left")
            .with_columns(
                pl.col("close").fill_null(0.0),
                pl.col("trade_flow_local").fill_null(0.0),
                pl.col("internal_flow_local").fill_null(0.0),
                pl.col("currency").fill_null("USD"),
            )
            .with_columns((pl.col("quantity") * pl.col("close")).alias("value_local"))
            .filter((pl.col("date") >= pl.lit(window.start)) & (pl.col("date") <= pl.lit(window.end)))
            .sort(["symbol", "date"])
            .with_columns(pl.col("value_local").shift(1).over("symbol").fill_null(0.0).alias("prev_value_local"))
            .with_columns(
                (
                    pl.col("value_local")
                    - pl.col("prev_value_local")
                    - pl.col("trade_flow_local")
                    + pl.col("internal_flow_local")
                ).alias("local_numerator_local")
            )
            .with_columns(
                pl.when(pl.col("prev_value_local") > 0)
                .then(pl.col("local_numerator_local") / pl.col("prev_value_local"))
                .otherwise(0.0)
                .alias("daily_local_return")
            )
            .join(fx_panel.lazy(), on=["date", "currency"], how="left")
            .sort(["symbol", "date"])
            .with_columns(pl.col("fx_rate").forward_fill().backward_fill().over("currency").fill_null(1.0))
            .with_columns(pl.col("fx_rate").shift(1).over("symbol").fill_null(pl.col("fx_rate")).alias("prev_fx_rate"))
            .with_columns((pl.col("value_local") * pl.col("fx_rate")).alias("value_base"))
            .with_columns(
                (pl.col("value_local") * pl.col("fx_rate")).first().over("symbol").alias("start_value_base"),
                (pl.col("value_local") - pl.col("trade_flow_local") + pl.col("internal_flow_local")).alias(
                    "value_after_local_local"
                ),
            )
            .with_columns(
                (pl.col("local_numerator_local") * pl.col("prev_fx_rate")).alias("local_step_pnl_base"),
                pl.when(pl.col("prev_value_local") > 0)
                .then(pl.col("value_after_local_local") * (pl.col("fx_rate") - pl.col("prev_fx_rate")))
                .otherwise(0.0)
                .alias("fx_step_pnl_base"),
            )
            .with_columns((pl.col("local_step_pnl_base") + pl.col("fx_step_pnl_base")).alias("total_step_pnl_base"))
            .drop("value_after_local_local")
            .select(
                [
                    "date",
                    "symbol",
                    "currency",
                    "value_local",
                    "prev_value_local",
                    "trade_flow_local",
                    "internal_flow_local",
                    "local_numerator_local",
                    "daily_local_return",
                    "fx_rate",
                    "prev_fx_rate",
                    "value_base",
                    "start_value_base",
                    "local_step_pnl_base",
                    "fx_step_pnl_base",
                    "total_step_pnl_base",
                ]
            )
            .collect()
        )

        cash_panel = self._window_cash_internal_flow_panel(
            account=account,
            start=window.start,
            end=window.end,
            base_currency=base_currency,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )
        if cash_panel.is_empty():
            return panel
        return pl.concat([panel, cash_panel], how="vertical_relaxed").sort(["symbol", "date"])

    def _future_link_factors(self, daily_returns: list[float]) -> list[float]:
        factors = [1.0] * len(daily_returns)
        future_growth = 1.0
        for index in range(len(daily_returns) - 1, -1, -1):
            factors[index] = future_growth
            future_growth *= 1.0 + float(daily_returns[index])
        return factors

    def _window_linked_attribution(self, panel: pl.DataFrame) -> dict[str, object]:
        if panel.is_empty():
            return {
                "daily": pl.DataFrame(
                    {
                        "date": [],
                        "prev_total_base": [],
                        "local_step_pnl_base": [],
                        "fx_step_pnl_base": [],
                        "total_step_pnl_base": [],
                        "daily_local_return": [],
                        "daily_total_return": [],
                        "local_link_factor": [],
                    }
                ),
                "local_twr": 0.0,
                "base_twr": 0.0,
                "fx_residual_return": 0.0,
            }

        daily = (
            panel.lazy()
            .with_columns((pl.col("prev_value_local") * pl.col("prev_fx_rate")).alias("prev_value_base"))
            .group_by("date")
            .agg(
                pl.sum("prev_value_base").alias("prev_total_base"),
                pl.sum("local_step_pnl_base").alias("local_step_pnl_base"),
                pl.sum("fx_step_pnl_base").alias("fx_step_pnl_base"),
                pl.sum("total_step_pnl_base").alias("total_step_pnl_base"),
            )
            .sort("date")
            .with_columns(
                pl.when(pl.col("prev_total_base") > 0)
                .then(pl.col("local_step_pnl_base") / pl.col("prev_total_base"))
                .otherwise(0.0)
                .alias("daily_local_return"),
                pl.when(pl.col("prev_total_base") > 0)
                .then(pl.col("total_step_pnl_base") / pl.col("prev_total_base"))
                .otherwise(0.0)
                .alias("daily_total_return"),
            )
            .collect()
        )

        local_returns = [float(value) for value in daily.get_column("daily_local_return").to_list()]
        total_returns = [float(value) for value in daily.get_column("daily_total_return").to_list()]
        local_link_factors = self._future_link_factors(local_returns)

        daily = daily.with_columns(pl.Series("local_link_factor", local_link_factors))
        local_twr = prod(1.0 + value for value in local_returns) - 1.0 if local_returns else 0.0
        base_twr = prod(1.0 + value for value in total_returns) - 1.0 if total_returns else 0.0

        return {
            "daily": daily,
            "local_twr": float(local_twr),
            "base_twr": float(base_twr),
            "fx_residual_return": float(base_twr - local_twr),
        }

    def _fx_history_series(
        self,
        from_currency: str,
        to_currency: str,
        start: date,
        end: date,
    ) -> pl.DataFrame:
        calendar = _date_range(start, end)
        base = from_currency.upper()
        quote = to_currency.upper()
        if base == quote:
            return calendar.with_columns(pl.lit(1.0).alias("fx_rate"))

        fx_symbol = f"{base}{quote}=X"
        prices = (
            self._prices_for_symbols([fx_symbol], start, end, account="")
            .select(["date", pl.col("close").alias("fx_rate")])
            .sort("date")
        )
        if prices.is_empty():
            return calendar.with_columns(pl.lit(1.0).alias("fx_rate"))

        return (
            calendar.lazy()
            .join(prices.lazy(), on="date", how="left")
            .sort("date")
            .with_columns(pl.col("fx_rate").forward_fill().backward_fill().fill_null(1.0))
            .collect()
        )

    def _fx_rate(self, from_currency: str, to_currency: str, cache: dict[tuple[str, str], float]) -> float:
        return _live_fx_rate(from_currency, to_currency, cache)

    def _cash_balances(self, account: str, as_of: date) -> pl.DataFrame:
        tx = self._transactions(account).filter(pl.col("date") <= pl.lit(as_of))
        if tx.is_empty():
            return pl.DataFrame({"currency": [], "native_value": []})

        cash_rows: list[dict[str, float | str]] = []
        for row in tx.iter_rows(named=True):
            symbol = str(row["symbol"] or "").upper()
            action = str(row["action"] or "").upper()
            currency = str(row["currency"] or "USD").upper()
            amount = float(row["amount"] or 0.0)
            quantity = float(row["quantity"] or 0.0)
            price = float(row["price"] or 0.0)

            if "." in symbol and len(symbol) == 7 and symbol[3] == ".":
                base_currency, quote_currency = symbol.split(".")
                quote_amount = quantity * price
                if action == "BUY":
                    cash_rows.append({"currency": base_currency, "native_value": quantity})
                    cash_rows.append({"currency": quote_currency, "native_value": -quote_amount})
                elif action == "SELL":
                    cash_rows.append({"currency": base_currency, "native_value": -quantity})
                    cash_rows.append({"currency": quote_currency, "native_value": quote_amount})
                continue

            if action == "SPLIT":
                continue

            cash_rows.append({"currency": currency, "native_value": amount})

        if not cash_rows:
            return pl.DataFrame({"currency": [], "native_value": []})

        return (
            pl.from_dicts(cash_rows)
            .group_by("currency")
            .agg(pl.sum("native_value").alias("native_value"))
            .sort("currency")
        )

    def _value_breakdown(
        self,
        rows: pl.DataFrame,
        value_col: str,
        fx_cache: dict[tuple[str, str], float],
    ) -> list[dict[str, float | str]]:
        if rows.is_empty():
            return []

        payload: list[dict[str, float | str]] = []
        for row in rows.sort("currency").iter_rows(named=True):
            currency = str(row["currency"]).upper()
            native_value = float(row[value_col] or 0.0)
            value_eur = native_value * self._fx_rate(currency, "EUR", fx_cache)
            value_usd = native_value * self._fx_rate(currency, "USD", fx_cache)
            payload.append(
                {
                    "currency": currency,
                    "native_value": native_value,
                    "value_eur": value_eur,
                    "value_usd": value_usd,
                }
            )
        return payload

    def portfolio_summary(self, account: str) -> dict[str, object]:
        bounds = self.account_bounds(account)
        positions_latest = self._positions_latest(account)
        positions_as_of = positions_latest.select(pl.col("date").max()).item() if not positions_latest.is_empty() else None
        as_of = max(bounds.end, positions_as_of) if positions_as_of is not None else bounds.end

        position_rows = (
            positions_latest.group_by("currency")
            .agg(pl.sum("market_value").alias("native_value"))
            .sort("currency")
            if not positions_latest.is_empty()
            else pl.DataFrame({"currency": [], "native_value": []})
        )
        cash_rows = self._cash_balances(account, as_of)

        fx_cache: dict[tuple[str, str], float] = {}
        positions_payload = self._value_breakdown(position_rows, "native_value", fx_cache)
        cash_payload = self._value_breakdown(cash_rows, "native_value", fx_cache)

        positions_value_eur = sum(float(row["value_eur"]) for row in positions_payload)
        positions_value_usd = sum(float(row["value_usd"]) for row in positions_payload)
        cash_value_eur = sum(float(row["value_eur"]) for row in cash_payload)
        cash_value_usd = sum(float(row["value_usd"]) for row in cash_payload)

        return {
            "account": account,
            "as_of": as_of,
            "positions_value_eur": positions_value_eur,
            "positions_value_usd": positions_value_usd,
            "cash_value_eur": cash_value_eur,
            "cash_value_usd": cash_value_usd,
            "total_value_eur": positions_value_eur + cash_value_eur,
            "total_value_usd": positions_value_usd + cash_value_usd,
            "positions_rows": positions_payload,
            "cash_rows": cash_payload,
        }

    def portfolio_series(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> pl.DataFrame:
        window = self._window_from_data(account, start, end)
        bounds = self.account_bounds(account)
        tx = self._transactions(account)
        investable_tx = self._investable_transactions(account)
        if tx.is_empty():
            return _date_range(window.start, window.end).with_columns(
                pl.lit(0.0).alias("value"),
                pl.lit(0.0).alias("external_flow"),
                pl.lit(0.0).alias("internal_flow"),
                pl.lit(0.0).alias("daily_return"),
                pl.lit(0.0).alias("drawdown"),
                pl.lit(0.0).alias("rolling_sharpe_63"),
            )

        symbols = (
            investable_tx.filter(pl.col("quantity_delta") != 0)
            .select("symbol")
            .unique()
            .get_column("symbol")
            .to_list()
        )
        if include_symbols:
            include_upper = {s.upper() for s in include_symbols}
            symbols = [s for s in symbols if s in include_upper]
        if exclude_symbols:
            exclude_upper = {s.upper() for s in exclude_symbols}
            symbols = [s for s in symbols if s not in exclude_upper]
        has_symbol_filter = bool(include_symbols or exclude_symbols)

        calendar = _date_range(bounds.start, window.end)
        if not symbols:
            return _date_range(window.start, window.end).with_columns(
                pl.lit(0.0).alias("value"),
                pl.lit(0.0).alias("external_flow"),
                pl.lit(0.0).alias("internal_flow"),
                pl.lit(0.0).alias("daily_return"),
                pl.lit(0.0).alias("drawdown"),
                pl.lit(0.0).alias("rolling_sharpe_63"),
            )

        trades = (
            investable_tx.filter((pl.col("symbol").is_in(symbols)) & (pl.col("quantity_delta") != 0))
            .group_by(["date", "symbol"])
            .agg(pl.sum("quantity_delta").alias("qty_change"))
        )

        symbol_frame = pl.DataFrame({"symbol": symbols})
        qty_daily = (
            symbol_frame.lazy()
            .join(calendar.lazy(), how="cross")
            .join(trades.lazy(), on=["date", "symbol"], how="left")
            .with_columns(pl.col("qty_change").fill_null(0.0))
            .sort(["symbol", "date"])
            .with_columns(pl.col("qty_change").cum_sum().over("symbol").alias("quantity"))
            .select(["date", "symbol", "quantity"])
            .collect()
        )

        px = self._prices_for_symbols(symbols, bounds.start, window.end, account)
        if px.is_empty():
            return _date_range(window.start, window.end).with_columns(
                pl.lit(0.0).alias("value"),
                pl.lit(0.0).alias("external_flow"),
                pl.lit(0.0).alias("internal_flow"),
                pl.lit(0.0).alias("daily_return"),
                pl.lit(0.0).alias("drawdown"),
                pl.lit(0.0).alias("rolling_sharpe_63"),
            )

        price_panel = (
            symbol_frame.lazy()
            .join(calendar.lazy(), how="cross")
            .join(px.lazy(), on=["date", "symbol"], how="left")
            .sort(["symbol", "date"])
            .with_columns(pl.col("close").forward_fill().over("symbol"))
            .with_columns(pl.col("close").fill_null(0.0))
            .select(["date", "symbol", "close"])
            .collect()
        )

        daily_value = (
            qty_daily.lazy()
            .join(price_panel.lazy(), on=["date", "symbol"], how="left")
            .with_columns((pl.col("quantity") * pl.col("close")).alias("value"))
            .group_by("date")
            .agg(pl.sum("value").alias("value"))
            .collect()
        )

        flows = (
            tx.lazy()
            .with_columns(_investable_symbol_expr().alias("is_investable_symbol"))
            .with_columns(
                pl.col("symbol").is_in(symbols).alias("is_selected_symbol"),
            )
            .with_columns(
                (pl.col("is_investable_symbol") & pl.col("is_selected_symbol")).alias("is_selected_investable"),
            )
            .with_columns(
                pl.when(pl.col("is_selected_investable") & (pl.col("action") == "BUY"))
                .then((-pl.col("amount") - pl.col("fees")).clip(lower_bound=0.0))
                .when(pl.col("is_selected_investable") & (pl.col("action") == "SELL"))
                .then(-(pl.col("amount") + pl.col("fees")).clip(lower_bound=0.0))
                .otherwise(0.0)
                .alias("trade_flow"),
                pl.when(pl.col("is_selected_investable") & pl.col("action").is_in(["BUY", "SELL"]))
                .then(-pl.col("fees"))
                .otherwise(0.0)
                .alias("trade_fee_flow"),
                pl.when(pl.lit(has_symbol_filter))
                .then(
                    pl.when(pl.col("is_selected_investable"))
                    .then(pl.col("internal_flow"))
                    .otherwise(0.0)
                )
                .otherwise(pl.col("internal_flow"))
                .alias("selected_internal_flow"),
            )
            .with_columns(
                pl.when(pl.lit(has_symbol_filter))
                .then(pl.col("trade_flow"))
                .otherwise(pl.col("external_flow"))
                .alias("comparison_flow"),
            )
            .group_by("date")
            .agg(
                pl.sum("comparison_flow").alias("external_flow"),
                (pl.sum("selected_internal_flow") + pl.sum("trade_fee_flow")).alias("internal_flow"),
                pl.sum("trade_flow").alias("trade_flow"),
            )
            .collect()
        )

        base = (
            calendar.lazy()
            .join(daily_value.lazy(), on="date", how="left")
            .join(flows.lazy(), on="date", how="left")
            .with_columns(
                pl.col("value").fill_null(0.0),
                pl.col("external_flow").fill_null(0.0),
                pl.col("internal_flow").fill_null(0.0),
                pl.col("trade_flow").fill_null(0.0),
            )
            .collect()
        )

        series = self._finalize_series(
            base.filter((pl.col("date") >= pl.lit(window.start)) & (pl.col("date") <= pl.lit(window.end))),
            flow_adjust_col="trade_flow",
        )
        panel = self._window_symbol_performance_panel(
            account=account,
            start=window.start,
            end=window.end,
            base_currency="EUR",
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )
        if panel.is_empty():
            return series

        linked_daily = self._window_linked_attribution(panel)["daily"].select(
            ["date", pl.col("daily_local_return").alias("linked_daily_return")]
        )
        series = (
            series.lazy()
            .join(linked_daily.lazy(), on="date", how="left")
            .with_columns(
                pl.coalesce([pl.col("linked_daily_return"), pl.col("daily_return")]).alias("daily_return")
            )
            .drop("linked_daily_return")
            .collect()
        )
        return self._decorate_series_returns(series)

    def benchmark_series(
        self,
        account: str,
        benchmark_symbol: str = "SPY",
        start: date | None = None,
        end: date | None = None,
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> pl.DataFrame:
        window = self._window_from_data(account, start, end)
        bounds = self.account_bounds(account)
        tx = self._transactions(account)
        investable_tx = self._investable_transactions(account)
        if tx.is_empty():
            return _date_range(window.start, window.end).with_columns(
                pl.lit(0.0).alias("value"),
                pl.lit(0.0).alias("external_flow"),
                pl.lit(0.0).alias("internal_flow"),
                pl.lit(0.0).alias("daily_return"),
                pl.lit(0.0).alias("drawdown"),
                pl.lit(0.0).alias("rolling_sharpe_63"),
            )

        symbols = (
            investable_tx.filter(pl.col("quantity_delta") != 0)
            .select("symbol")
            .unique()
            .get_column("symbol")
            .to_list()
        )
        if include_symbols:
            include_upper = {s.upper() for s in include_symbols}
            symbols = [s for s in symbols if s in include_upper]
        if exclude_symbols:
            exclude_upper = {s.upper() for s in exclude_symbols}
            symbols = [s for s in symbols if s not in exclude_upper]
        if symbols:
            investable_tx = investable_tx.filter(pl.col("symbol").is_in(symbols))
        else:
            investable_tx = investable_tx.head(0)

        px = (
            self._prices_for_symbols([benchmark_symbol.upper()], bounds.start, window.end, account="")
            .select(["date", "close"])
            .sort("date")
        )
        if px.is_empty():
            return _date_range(window.start, window.end).with_columns(
                pl.lit(0.0).alias("value"),
                pl.lit(0.0).alias("external_flow"),
                pl.lit(0.0).alias("internal_flow"),
                pl.lit(0.0).alias("daily_return"),
                pl.lit(0.0).alias("drawdown"),
                pl.lit(0.0).alias("rolling_sharpe_63"),
            )

        first_px_date = px.select(pl.col("date").min()).item()
        flows = (
            investable_tx.lazy()
            .with_columns(
                pl.when(pl.col("action") == "BUY")
                .then((-pl.col("amount") - pl.col("fees")).clip(lower_bound=0.0))
                .when(pl.col("action") == "SELL")
                .then(-(pl.col("amount") + pl.col("fees")).clip(lower_bound=0.0))
                .otherwise(0.0)
                .alias("benchmark_flow"),
                pl.when(pl.col("action").is_in(["BUY", "SELL"]))
                .then(-pl.col("fees"))
                .otherwise(0.0)
                .alias("benchmark_fee_flow"),
            )
            .group_by("date")
            .agg(
                pl.sum("benchmark_flow").alias("external_flow"),
                pl.sum("benchmark_fee_flow").alias("internal_flow"),
            )
            .sort("date")
            .collect()
        )

        pre_flow = 0.0
        if not flows.is_empty():
            pre_flow = _safe_float(
                flows.filter(pl.col("date") < pl.lit(first_px_date)).select(pl.sum("external_flow")).item()
            )
        flows = flows.filter(pl.col("date") >= pl.lit(first_px_date))

        if pre_flow != 0.0:
            seed_row = pl.DataFrame(
                {"date": [first_px_date], "external_flow": [pre_flow], "internal_flow": [0.0]}
            )
            flows = (
                pl.concat([flows, seed_row], how="vertical_relaxed")
                .group_by("date")
                .agg(
                    pl.sum("external_flow").alias("external_flow"),
                    pl.sum("internal_flow").alias("internal_flow"),
                )
                .sort("date")
            )

        calendar = _date_range(first_px_date, window.end)

        base = (
            calendar.lazy()
            .join(px.lazy(), on="date", how="left")
            .with_columns(pl.col("close").forward_fill().fill_null(0.0))
            .join(flows.lazy(), on="date", how="left")
            .with_columns(pl.col("external_flow").fill_null(0.0), pl.col("internal_flow").fill_null(0.0))
            .with_columns(
                pl.when(pl.col("close") > 0)
                .then(pl.col("external_flow") / pl.col("close"))
                .otherwise(0.0)
                .alias("flow_shares")
            )
            .with_columns(pl.col("flow_shares").cum_sum().alias("shares"))
            .with_columns((pl.col("shares") * pl.col("close")).alias("value"))
            .collect()
        )

        return self._finalize_series(
            base.filter((pl.col("date") >= pl.lit(window.start)) & (pl.col("date") <= pl.lit(window.end)))
        )

    def metrics(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        rf_rate: float = 0.0,
        benchmark: bool = False,
        benchmark_symbol: str = "SPY",
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> dict[str, float | str | list[dict[str, float | int | str]]]:
        series = (
            self.benchmark_series(
                account,
                benchmark_symbol=benchmark_symbol,
                start=start,
                end=end,
                include_symbols=include_symbols,
                exclude_symbols=exclude_symbols,
            )
            if benchmark
            else self.portfolio_series(
                account,
                start=start,
                end=end,
                include_symbols=include_symbols,
                exclude_symbols=exclude_symbols,
            )
        )

        if series.is_empty():
            today = date.today()
            return {
                "account": account,
                "start": today,
                "end": today,
                "total_return": 0.0,
                "twr": 0.0,
                "mwr": 0.0,
                "annualized_return": 0.0,
                "volatility": 0.0,
                "max_drawdown": 0.0,
                "sharpe": 0.0,
                "calmar": 0.0,
                "monthly_returns": [],
                "rolling_sharpe": [],
            }

        start_date = series.select(pl.col("date").min()).item()
        end_date = series.select(pl.col("date").max()).item()
        initial_value = _safe_float(series.select(pl.col("value").first()).item())
        final_value = _safe_float(series.select(pl.col("value").last()).item())
        sum_external = _safe_float(series.select(pl.sum("external_flow")).item())

        twr = float(
            series.select((pl.col("daily_return") + 1.0).product() - 1.0).item()
        )
        total_return = twr

        day_count = max((end_date - start_date).days, 1)
        annualized = (1.0 + twr) ** (365.25 / day_count) - 1.0 if twr > -1.0 else -1.0

        vol = float(series.select(pl.col("daily_return").std()).item() or 0.0) * sqrt(252.0)
        sharpe = ((annualized - rf_rate) / vol) if vol > 0 else 0.0
        max_drawdown = float(series.select(pl.col("drawdown").min()).item() or 0.0)
        calmar = (annualized / abs(max_drawdown)) if max_drawdown < -1e-9 else 0.0

        external_cf_rows: list[tuple[date, float]] = []
        internal_cf_rows: list[tuple[date, float]] = []
        xirr_cashflows: list[tuple[date, float]] = []
        for row in series.select(["date", "external_flow", "internal_flow"]).iter_rows(named=True):
            external_amt = float(row["external_flow"])
            internal_amt = float(row["internal_flow"])
            if abs(external_amt) > 1e-12:
                external_cf_rows.append((row["date"], external_amt))
                xirr_cashflows.append((row["date"], -external_amt))
            if abs(internal_amt) > 1e-12:
                internal_cf_rows.append((row["date"], internal_amt))
                xirr_cashflows.append((row["date"], internal_amt))

        cashflows = [*xirr_cashflows, (end_date, final_value)]
        mwr = _xirr(cashflows)
        if mwr == 0.0 and xirr_cashflows:
            mwr = _modified_dietz(
                start_date=start_date,
                end_date=end_date,
                initial_value=initial_value,
                final_value=final_value,
                external_flows=external_cf_rows,
                internal_flows=internal_cf_rows,
            )

        monthly = (
            series.lazy()
            .with_columns(
                pl.col("date").dt.year().alias("year"),
                pl.col("date").dt.month().alias("month"),
            )
            .group_by(["year", "month"])
            .agg(((pl.col("daily_return") + 1.0).product() - 1.0).alias("return"))
            .sort(["year", "month"])
            .collect()
            .to_dicts()
        )

        rolling = (
            series.select(["date", "rolling_sharpe_63"])
            .rename({"rolling_sharpe_63": "value"})
            .with_columns(pl.col("date").cast(pl.Utf8))
            .with_columns(pl.col("value").fill_nan(0.0).fill_null(0.0))
            .to_dicts()
        )

        return {
            "account": account,
            "start": start_date,
            "end": end_date,
            "total_return": total_return,
            "twr": twr,
            "mwr": mwr,
            "annualized_return": annualized,
            "volatility": vol,
            "max_drawdown": max_drawdown,
            "sharpe": sharpe,
            "calmar": calmar,
            "monthly_returns": monthly,
            "rolling_sharpe": rolling,
        }

    def _risk_distribution_stats(
        self,
        name: str,
        returns: list[float],
        confidence_levels: list[float],
    ) -> dict[str, object]:
        clean = [float(value) for value in returns if np.isfinite(value)]
        if not clean:
            return {
                "name": name,
                "sample_size": 0,
                "mean_return": 0.0,
                "std_dev": 0.0,
                "min_return": 0.0,
                "max_return": 0.0,
                "skewness": 0.0,
                "tail": [],
            }

        values = np.array(clean, dtype=np.float64)
        mean = float(np.mean(values))
        std_dev = float(np.std(values, ddof=1)) if len(clean) > 1 else 0.0
        centered = values - mean
        skewness = (
            float(np.mean(np.power(centered / std_dev, 3)))
            if std_dev > 1e-12 and len(clean) > 2
            else 0.0
        )
        losses = -values

        tail_rows: list[dict[str, float]] = []
        for confidence in confidence_levels:
            clamped = min(max(float(confidence), 0.500001), 0.999999)
            z_score = STANDARD_NORMAL.inv_cdf(clamped)
            pdf = STANDARD_NORMAL.pdf(z_score)
            normal_var = -mean + std_dev * z_score
            normal_tvar = -mean + std_dev * pdf / (1.0 - clamped) if std_dev > 0 else -mean
            historical_var = float(np.quantile(losses, clamped))
            tail_losses = losses[losses >= historical_var]
            historical_tvar = float(np.mean(tail_losses)) if tail_losses.size > 0 else historical_var
            tail_rows.append(
                {
                    "confidence": clamped,
                    "z_score": z_score,
                    "normal_var": normal_var,
                    "normal_tvar": normal_tvar,
                    "historical_var": historical_var,
                    "historical_tvar": historical_tvar,
                }
            )

        return {
            "name": name,
            "sample_size": len(clean),
            "mean_return": mean,
            "std_dev": std_dev,
            "min_return": float(np.min(values)),
            "max_return": float(np.max(values)),
            "skewness": skewness,
            "tail": tail_rows,
        }

    def _risk_histogram(
        self,
        portfolio_returns: list[float],
        benchmark_returns: list[float],
        bins: int,
    ) -> list[dict[str, float | int]]:
        portfolio = np.array([value for value in portfolio_returns if np.isfinite(value)], dtype=np.float64)
        benchmark = np.array([value for value in benchmark_returns if np.isfinite(value)], dtype=np.float64)
        combined = np.concatenate([portfolio, benchmark])
        if combined.size == 0:
            return []

        bin_count = min(max(int(bins), 8), 60)
        low = float(np.min(combined))
        high = float(np.max(combined))
        if abs(high - low) < 1e-12:
            span = max(abs(low) * 0.5, 0.005)
            low -= span
            high += span

        edges = np.linspace(low, high, bin_count + 1)
        portfolio_counts, _ = np.histogram(portfolio, bins=edges)
        benchmark_counts, _ = np.histogram(benchmark, bins=edges)

        return [
            {
                "bin_low": float(edges[index]),
                "bin_high": float(edges[index + 1]),
                "bin_mid": float((edges[index] + edges[index + 1]) / 2.0),
                "portfolio_count": int(portfolio_counts[index]),
                "benchmark_count": int(benchmark_counts[index]),
            }
            for index in range(bin_count)
        ]

    def risk_profile(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        benchmark_symbol: str = "SPY",
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
        bins: int = 24,
    ) -> dict[str, object]:
        portfolio_series = self.portfolio_series(
            account,
            start=start,
            end=end,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )
        benchmark_series = self.benchmark_series(
            account,
            benchmark_symbol=benchmark_symbol,
            start=start,
            end=end,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )

        if portfolio_series.is_empty():
            today = date.today()
            return {
                "account": account,
                "benchmark": benchmark_symbol.upper(),
                "start": today,
                "end": today,
                "confidence_levels": [0.95, 0.99],
                "portfolio": self._risk_distribution_stats(account, [], [0.95, 0.99]),
                "benchmark_stats": self._risk_distribution_stats(benchmark_symbol.upper(), [], [0.95, 0.99]),
                "histogram": [],
                "daily_returns": [],
            }

        start_date = portfolio_series.select(pl.col("date").min()).item()
        end_date = portfolio_series.select(pl.col("date").max()).item()
        confidence_levels = [0.95, 0.99]

        portfolio_returns_df = (
            portfolio_series.select(["date", "daily_return"])
            .filter(pl.col("date") > pl.lit(start_date))
            .rename({"daily_return": "portfolio_return"})
        )
        benchmark_returns_df = (
            benchmark_series.select(["date", "daily_return"])
            .filter(pl.col("date") > pl.lit(start_date))
            .rename({"daily_return": "benchmark_return"})
            if not benchmark_series.is_empty()
            else pl.DataFrame({"date": [], "benchmark_return": []}, schema={"date": pl.Date, "benchmark_return": pl.Float64})
        )
        returns = (
            portfolio_returns_df.join(benchmark_returns_df, on="date", how="left")
            .with_columns(pl.col("benchmark_return").fill_nan(0.0).fill_null(0.0))
            .filter(
                (pl.col("portfolio_return").abs() > 1e-12)
                | (pl.col("benchmark_return").abs() > 1e-12)
            )
            .sort("date")
        )
        portfolio_returns = [
            float(value)
            for value in returns.get_column("portfolio_return").to_list()
            if value is not None and np.isfinite(value)
        ]
        benchmark_returns = [
            float(value)
            for value in returns.get_column("benchmark_return").to_list()
            if value is not None and np.isfinite(value)
        ]

        return {
            "account": account,
            "benchmark": benchmark_symbol.upper(),
            "start": start_date,
            "end": end_date,
            "confidence_levels": confidence_levels,
            "portfolio": self._risk_distribution_stats(account, portfolio_returns, confidence_levels),
            "benchmark_stats": self._risk_distribution_stats(benchmark_symbol.upper(), benchmark_returns, confidence_levels),
            "histogram": self._risk_histogram(portfolio_returns, benchmark_returns, bins=bins),
            "daily_returns": returns.with_columns(
                pl.col("portfolio_return").fill_nan(0.0).fill_null(0.0),
                pl.col("benchmark_return").fill_nan(0.0).fill_null(0.0),
            ).to_dicts(),
        }

    def correlation_profile(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        benchmark_symbol: str = "SPY",
        return_mode: str = "raw",
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> dict[str, object]:
        window = self._window_from_data(account, start, end)
        return_mode = return_mode.lower()
        symbols = self._held_symbols_in_window(
            account,
            start=window.start,
            end=window.end,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )
        portfolio_metrics = self.metrics(
            account,
            start=window.start,
            end=window.end,
            benchmark=False,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )
        benchmark_metrics = self.metrics(
            account,
            start=window.start,
            end=window.end,
            benchmark=True,
            benchmark_symbol=benchmark_symbol,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )

        if not symbols:
            return {
                "account": account,
                "benchmark": benchmark_symbol.upper(),
                "return_mode": return_mode,
                "start": window.start,
                "end": window.end,
                "symbols": [],
                "sample_size": 0,
                "portfolio_volatility": float(portfolio_metrics["volatility"]),
                "benchmark_volatility": float(benchmark_metrics["volatility"]),
                "symbol_stats": [],
                "covariance": [],
                "correlation": [],
            }

        price_start = max(window.start - timedelta(days=7), self.account_bounds(account).start)
        prices = self._prices_for_symbols(symbols, price_start, window.end, account)
        if prices.is_empty():
            return {
                "account": account,
                "benchmark": benchmark_symbol.upper(),
                "return_mode": return_mode,
                "start": window.start,
                "end": window.end,
                "symbols": symbols,
                "sample_size": 0,
                "portfolio_volatility": float(portfolio_metrics["volatility"]),
                "benchmark_volatility": float(benchmark_metrics["volatility"]),
                "symbol_stats": [],
                "covariance": [],
                "correlation": [],
            }

        returns = (
            prices.lazy()
            .filter(pl.col("symbol").is_in(symbols))
            .sort(["symbol", "date"])
            .with_columns(pl.col("close").shift(1).over("symbol").alias("prev_close"))
            .filter(
                (pl.col("date") > pl.lit(window.start))
                & (pl.col("date") <= pl.lit(window.end))
                & (pl.col("close") > 0)
                & (pl.col("prev_close") > 0)
            )
            .with_columns((pl.col("close") / pl.col("prev_close") - 1.0).alias("daily_return"))
            .select(["date", "symbol", "daily_return"])
            .collect()
        )

        if return_mode == "excess":
            benchmark_prices = self._prices_for_symbols([benchmark_symbol.upper()], price_start, window.end, account="")
            if benchmark_prices.is_empty():
                returns = pl.DataFrame(
                    {"date": [], "symbol": [], "daily_return": []},
                    schema={"date": pl.Date, "symbol": pl.Utf8, "daily_return": pl.Float64},
                )
            else:
                benchmark_returns = (
                    benchmark_prices.lazy()
                    .filter(pl.col("symbol") == benchmark_symbol.upper())
                    .sort("date")
                    .with_columns(pl.col("close").shift(1).alias("prev_close"))
                    .filter(
                        (pl.col("date") > pl.lit(window.start))
                        & (pl.col("date") <= pl.lit(window.end))
                        & (pl.col("close") > 0)
                        & (pl.col("prev_close") > 0)
                    )
                    .with_columns((pl.col("close") / pl.col("prev_close") - 1.0).alias("benchmark_return"))
                    .select(["date", "benchmark_return"])
                    .collect()
                )
                returns = (
                    returns.lazy()
                    .join(benchmark_returns.lazy(), on="date", how="inner")
                    .with_columns((pl.col("daily_return") - pl.col("benchmark_return")).alias("daily_return"))
                    .select(["date", "symbol", "daily_return"])
                    .collect()
                )

        returns_by_symbol: dict[str, dict[date, float]] = {symbol: {} for symbol in symbols}
        for row in returns.iter_rows(named=True):
            value = row["daily_return"]
            if value is not None and np.isfinite(value):
                returns_by_symbol[str(row["symbol"])][row["date"]] = float(value)

        symbol_stats: list[dict[str, float | int | str]] = []
        for symbol in symbols:
            values = np.array(list(returns_by_symbol[symbol].values()), dtype=np.float64)
            clean = values[np.isfinite(values)]
            daily_vol = float(np.std(clean, ddof=1)) if clean.size > 1 else 0.0
            symbol_stats.append(
                {
                    "symbol": symbol,
                    "sample_size": int(clean.size),
                    "mean_return": float(np.mean(clean)) if clean.size > 0 else 0.0,
                    "daily_volatility": daily_vol,
                    "annualized_volatility": daily_vol * sqrt(252.0),
                }
            )

        covariance: list[dict[str, float | int | str]] = []
        correlation: list[dict[str, float | int | str]] = []
        max_pair_sample = 0
        for row_symbol in symbols:
            row_returns = returns_by_symbol[row_symbol]
            for column_symbol in symbols:
                column_returns = returns_by_symbol[column_symbol]
                common_dates = sorted(set(row_returns).intersection(column_returns))
                sample_size = len(common_dates)
                max_pair_sample = max(max_pair_sample, sample_size)
                covariance_value = 0.0
                correlation_value = 1.0 if row_symbol == column_symbol and sample_size > 0 else 0.0

                if sample_size > 1:
                    row_values = np.array([row_returns[dt] for dt in common_dates], dtype=np.float64)
                    column_values = np.array([column_returns[dt] for dt in common_dates], dtype=np.float64)
                    row_std = float(np.std(row_values, ddof=1))
                    column_std = float(np.std(column_values, ddof=1))
                    covariance_value = float(np.cov(row_values, column_values, ddof=1)[0, 1])
                    if row_std > 1e-12 and column_std > 1e-12:
                        correlation_value = float(np.corrcoef(row_values, column_values)[0, 1])

                covariance.append(
                    {
                        "row_symbol": row_symbol,
                        "column_symbol": column_symbol,
                        "value": covariance_value,
                        "sample_size": sample_size,
                    }
                )
                correlation.append(
                    {
                        "row_symbol": row_symbol,
                        "column_symbol": column_symbol,
                        "value": correlation_value,
                        "sample_size": sample_size,
                    }
                )

        return {
            "account": account,
            "benchmark": benchmark_symbol.upper(),
            "return_mode": return_mode,
            "start": window.start,
            "end": window.end,
            "symbols": symbols,
            "sample_size": max_pair_sample,
            "portfolio_volatility": float(portfolio_metrics["volatility"]),
            "benchmark_volatility": float(benchmark_metrics["volatility"]),
            "symbol_stats": symbol_stats,
            "covariance": covariance,
            "correlation": correlation,
        }

    def currency_impact(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        base_currency: str = "EUR",
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> dict[str, object]:
        window = self._window_from_data(account, start, end)
        symbols = self._selected_symbols(
            account,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
            end=window.end,
        )
        if not symbols:
            return {
                "account": account,
                "start": window.start,
                "end": window.end,
                "base_currency": base_currency.upper(),
                "total_start_value_base": 0.0,
                "total_local_pnl_base": 0.0,
                "total_fx_pnl_base": 0.0,
                "total_pnl_base": 0.0,
                "total_local_return": 0.0,
                "total_fx_impact_return": 0.0,
                "total_return": 0.0,
                "rows": [],
            }

        panel = self._window_symbol_performance_panel(
            account=account,
            start=window.start,
            end=window.end,
            base_currency=base_currency,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )
        if panel.is_empty():
            return {
                "account": account,
                "start": window.start,
                "end": window.end,
                "base_currency": base_currency.upper(),
                "total_start_value_base": 0.0,
                "total_local_pnl_base": 0.0,
                "total_fx_pnl_base": 0.0,
                "total_pnl_base": 0.0,
                "total_local_return": 0.0,
                "total_fx_impact_return": 0.0,
                "total_return": 0.0,
                "rows": [],
            }

        linked = self._window_linked_attribution(panel)

        rows = (
            panel.lazy()
            .group_by(["date", "currency"])
            .agg(
                pl.sum("value_local").alias("value_local"),
                pl.sum("prev_value_local").alias("prev_value_local"),
                pl.sum("local_numerator_local").alias("local_numerator_local"),
                pl.sum("local_step_pnl_base").alias("local_step_pnl_base"),
                pl.sum("fx_step_pnl_base").alias("fx_step_pnl_base"),
                pl.col("fx_rate").first().alias("fx_rate"),
            )
            .sort(["currency", "date"])
            .with_columns(
                pl.when(pl.col("prev_value_local") > 0)
                .then(pl.col("local_numerator_local") / pl.col("prev_value_local"))
                .otherwise(0.0)
                .alias("daily_local_return")
            )
            .group_by("currency")
            .agg(
                pl.col("value_local").first().alias("start_value_local"),
                pl.col("value_local").last().alias("end_value_local"),
                pl.col("fx_rate").first().alias("fx_rate_start"),
                pl.col("fx_rate").last().alias("fx_rate_end"),
                (pl.col("value_local").first() * pl.col("fx_rate").first()).alias("start_value_base"),
                ((pl.col("daily_local_return") + 1.0).product() - 1.0).alias("local_return"),
                pl.sum("local_step_pnl_base").alias("local_pnl_base"),
                pl.sum("fx_step_pnl_base").alias("fx_pnl_base"),
            )
            .with_columns(
                (pl.col("fx_rate_end") / pl.col("fx_rate_start") - 1.0).fill_nan(0.0).fill_null(0.0).alias(
                    "fx_rate_return"
                ),
                (pl.col("local_pnl_base") + pl.col("fx_pnl_base")).alias("total_pnl_base"),
                pl.lit(0.0).alias("weight_start"),
            )
            .with_columns(
                pl.when(pl.col("start_value_base") > 0)
                .then(pl.col("fx_pnl_base") / pl.col("start_value_base"))
                .otherwise(0.0)
                .alias("fx_impact_return"),
                pl.when(pl.col("start_value_base") > 0)
                .then(pl.col("total_pnl_base") / pl.col("start_value_base"))
                .otherwise(0.0)
                .alias("total_return"),
            )
            .sort("start_value_base", descending=True)
            .select(
                [
                    "currency",
                    "start_value_local",
                    "end_value_local",
                    "fx_rate_start",
                    "fx_rate_end",
                    "start_value_base",
                    "weight_start",
                    "local_return",
                    "fx_rate_return",
                    "fx_impact_return",
                    "total_return",
                    "local_pnl_base",
                    "fx_pnl_base",
                    "total_pnl_base",
                ]
            )
            .collect()
            .to_dicts()
        )

        total_start_value_base = sum(float(row["start_value_base"]) for row in rows)
        total_local_pnl_base = sum(float(row["local_pnl_base"]) for row in rows)
        total_fx_pnl_base = sum(float(row["fx_pnl_base"]) for row in rows)

        if total_start_value_base > 0:
            for row in rows:
                row["weight_start"] = float(row["start_value_base"]) / total_start_value_base

        total_pnl_base = total_local_pnl_base + total_fx_pnl_base
        total_local_return = (total_local_pnl_base / total_start_value_base) if total_start_value_base > 0 else 0.0
        total_fx_impact_return = (total_fx_pnl_base / total_start_value_base) if total_start_value_base > 0 else 0.0

        return {
            "account": account,
            "start": window.start,
            "end": window.end,
            "base_currency": base_currency.upper(),
            "total_start_value_base": total_start_value_base,
            "total_local_pnl_base": total_local_pnl_base,
            "total_fx_pnl_base": total_fx_pnl_base,
            "total_pnl_base": total_pnl_base,
            "total_local_return": float(linked["local_twr"]),
            "total_fx_impact_return": float(linked["fx_residual_return"]),
            "total_return": float(linked["base_twr"]),
            "rows": rows,
        }

    def window_impact(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        base_currency: str = "EUR",
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> dict[str, object]:
        window = self._window_from_data(account, start, end)
        symbols = self._selected_symbols(
            account,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
            end=window.end,
        )
        if not symbols:
            return {
                "account": account,
                "start": window.start,
                "end": window.end,
                "base_currency": base_currency.upper(),
                "total_start_value_base": 0.0,
                "total_local_pnl_base": 0.0,
                "total_local_return": 0.0,
                "rows": [],
            }

        panel = self._window_symbol_performance_panel(
            account=account,
            start=window.start,
            end=window.end,
            base_currency=base_currency,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )
        if panel.is_empty():
            return {
                "account": account,
                "start": window.start,
                "end": window.end,
                "base_currency": base_currency.upper(),
                "total_start_value_base": 0.0,
                "total_local_pnl_base": 0.0,
                "total_local_return": 0.0,
                "rows": [],
            }

        linked = self._window_linked_attribution(panel)
        daily = linked["daily"]

        rows = (
            panel.lazy()
            .join(
                daily.lazy().select(["date", "prev_total_base", "local_link_factor"]),
                on="date",
                how="left",
            )
            .with_columns(
                pl.when(pl.col("prev_total_base") > 0)
                .then((pl.col("local_step_pnl_base") / pl.col("prev_total_base")) * pl.col("local_link_factor"))
                .otherwise(0.0)
                .alias("linked_local_contribution_pct")
            )
            .group_by(["symbol", "currency"])
            .agg(
                pl.col("start_value_base").first().alias("start_value_base"),
                pl.sum("local_step_pnl_base").alias("local_pnl_base"),
                ((pl.col("daily_local_return") + 1.0).product() - 1.0).alias("local_return_pct"),
                pl.sum("linked_local_contribution_pct").alias("local_contribution_pct"),
            )
            .sort("local_contribution_pct", descending=True)
            .collect()
            .to_dicts()
        )

        total_start_value_base = sum(float(row["start_value_base"]) for row in rows)
        total_local_pnl_base = sum(float(row["local_pnl_base"]) for row in rows)

        rows.sort(key=lambda row: abs(float(row["local_contribution_pct"])), reverse=True)

        return {
            "account": account,
            "start": window.start,
            "end": window.end,
            "base_currency": base_currency.upper(),
            "total_start_value_base": total_start_value_base,
            "total_local_pnl_base": total_local_pnl_base,
            "total_local_return": float(linked["local_twr"]),
            "rows": rows,
        }

    def holdings(
        self,
        account: str,
        as_of: date | None = None,
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> pl.DataFrame:
        series = self.portfolio_series(
            account,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )
        if series.is_empty():
            return pl.DataFrame({
                "symbol": [],
                "quantity": [],
                "close": [],
                "value": [],
                "weight": [],
                "pnl": [],
                "contribution": [],
                "first_buy_date": [],
                "last_trade_date": [],
            })

        target_date = as_of or series.select(pl.col("date").max()).item()
        tx = self._investable_transactions(account)
        symbols = self._selected_symbols(
            account,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
            end=target_date,
        )
        holdings_window = self._window_from_data(account, None, target_date)
        if not symbols:
            return pl.DataFrame({
                "symbol": [],
                "quantity": [],
                "close": [],
                "value": [],
                "weight": [],
                "pnl": [],
                "contribution": [],
                "first_buy_date": [],
                "last_trade_date": [],
            })

        positions_latest = self._positions_latest(account)
        latest_snapshot_date = positions_latest.select(pl.col("date").max()).item() if not positions_latest.is_empty() else None
        if (
            not positions_latest.is_empty()
            and latest_snapshot_date is not None
            and target_date >= latest_snapshot_date
        ):
            latest_holdings = (
                positions_latest.lazy()
                .filter((pl.col("quantity") > 0) & pl.col("symbol").is_in(symbols))
                .select(["symbol", "quantity", pl.col("mark_price").alias("close"), pl.col("market_value").alias("value")])
                .sort("value", descending=True)
                .collect()
            )
            total_value = _safe_float(latest_holdings.select(pl.sum("value")).item())
            if total_value <= 0:
                total_value = 1.0

            return (
                latest_holdings.lazy()
                .with_columns(
                    (pl.col("value") / pl.lit(total_value)).alias("weight"),
                    pl.lit(0.0).alias("pnl"),
                    pl.lit(0.0).alias("contribution"),
                )
                .join(
                    tx.lazy()
                    .filter((pl.col("symbol").is_in(symbols)) & (pl.col("date") <= pl.lit(target_date)) & (pl.col("action") == "BUY"))
                    .group_by("symbol")
                    .agg(pl.col("date").min().alias("first_buy_date")),
                    on="symbol",
                    how="left",
                )
                .join(
                    tx.lazy()
                    .filter((pl.col("symbol").is_in(symbols)) & (pl.col("date") <= pl.lit(target_date)) & (pl.col("action").is_in(["BUY", "SELL"])))
                    .group_by("symbol")
                    .agg(pl.col("date").max().alias("last_trade_date")),
                    on="symbol",
                    how="left",
                )
                .select(["symbol", "quantity", "close", "value", "weight", "pnl", "contribution", "first_buy_date", "last_trade_date"])
                .collect()
            )

        qty = (
            tx.filter((pl.col("symbol").is_in(symbols)) & (pl.col("date") <= pl.lit(target_date)))
            .group_by("symbol")
            .agg(pl.sum("quantity_delta").alias("quantity"))
            .filter(pl.col("quantity") != 0)
        )

        px = (
            self._prices_for_symbols(symbols, holdings_window.start, target_date, account)
            .lazy()
            .filter(pl.col("date") <= pl.lit(target_date))
            .sort(["symbol", "date"])
            .group_by("symbol")
            .agg(pl.col("close").last().alias("close"))
            .collect()
        )

        pnl_flows = (
            tx.filter(
                (pl.col("symbol").is_in(symbols))
                & (pl.col("date") <= pl.lit(target_date))
                & (pl.col("action").is_in(["BUY", "SELL", "DIVIDEND", "FEE", "TAX"]))
            )
            .group_by("symbol")
            .agg(pl.sum("amount").alias("flow_sum"))
        )
        trade_dates = (
            tx.filter((pl.col("symbol").is_in(symbols)) & (pl.col("date") <= pl.lit(target_date)))
            .group_by("symbol")
            .agg(
                pl.when(pl.col("action") == "BUY").then(pl.col("date")).otherwise(None).min().alias("first_buy_date"),
                pl.when(pl.col("action").is_in(["BUY", "SELL"])).then(pl.col("date")).otherwise(None).max().alias("last_trade_date"),
            )
        )

        holdings = (
            qty.lazy()
            .join(px.lazy(), on="symbol", how="left")
            .join(pnl_flows.lazy(), on="symbol", how="left")
            .join(trade_dates.lazy(), on="symbol", how="left")
            .with_columns(pl.col("close").fill_null(0.0), pl.col("flow_sum").fill_null(0.0))
            .with_columns(
                (pl.col("quantity") * pl.col("close")).alias("value"),
                (pl.col("quantity") * pl.col("close") + pl.col("flow_sum")).alias("pnl"),
            )
            .collect()
        )

        total_value = _safe_float(holdings.select(pl.sum("value")).item())
        if total_value <= 0:
            total_value = 1.0

        return (
            holdings.lazy()
            .with_columns(
                (pl.col("value") / pl.lit(total_value)).alias("weight"),
                (pl.col("pnl") / pl.lit(total_value)).alias("contribution"),
            )
            .sort("value", descending=True)
            .collect()
        )

    def attribution(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> dict[str, object]:
        window = self._window_from_data(account, start, end)
        tx = self._investable_transactions(account)
        tx_window = tx.filter((pl.col("date") >= pl.lit(window.start)) & (pl.col("date") <= pl.lit(window.end)))

        symbols = self._selected_symbols(
            account,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
            end=window.end,
        )

        if not symbols:
            return {
                "account": account,
                "start": window.start,
                "end": window.end,
                "total_contribution_value": 0.0,
                "total_contribution_pct": 0.0,
                "rows": [],
            }

        start_px = (
            self._prices_for_symbols(symbols, window.start, window.end, account)
            .lazy()
            .filter(pl.col("date") <= pl.lit(window.start))
            .sort(["symbol", "date"])
            .group_by("symbol")
            .agg(pl.col("close").last().alias("close_start"))
            .collect()
        )
        end_px = (
            self._prices_for_symbols(symbols, window.start, window.end, account)
            .lazy()
            .filter(pl.col("date") <= pl.lit(window.end))
            .sort(["symbol", "date"])
            .group_by("symbol")
            .agg(pl.col("close").last().alias("close_end"))
            .collect()
        )

        qty_before_start = (
            self._investable_transactions(account)
            .filter((pl.col("symbol").is_in(symbols)) & (pl.col("date") < pl.lit(window.start)))
            .group_by("symbol")
            .agg(pl.sum("quantity_delta").alias("qty_start"))
        )

        qty_end = (
            self._investable_transactions(account)
            .filter((pl.col("symbol").is_in(symbols)) & (pl.col("date") <= pl.lit(window.end)))
            .group_by("symbol")
            .agg(pl.sum("quantity_delta").alias("qty_end"))
        )

        flow_sum = (
            tx_window
            .filter(pl.col("symbol").is_in(symbols) & pl.col("action").is_in(["BUY", "SELL", "DIVIDEND", "FEE", "TAX"]))
            .group_by("symbol")
            .agg(pl.sum("amount").alias("flow_sum"))
        )

        rows = (
            pl.DataFrame({"symbol": symbols})
            .lazy()
            .join(qty_before_start.lazy(), on="symbol", how="left")
            .join(qty_end.lazy(), on="symbol", how="left")
            .join(start_px.lazy(), on="symbol", how="left")
            .join(end_px.lazy(), on="symbol", how="left")
            .join(flow_sum.lazy(), on="symbol", how="left")
            .with_columns(
                pl.col("qty_start").fill_null(0.0),
                pl.col("qty_end").fill_null(0.0),
                pl.col("close_start").fill_null(0.0),
                pl.col("close_end").fill_null(0.0),
                pl.col("flow_sum").fill_null(0.0),
            )
            .with_columns(
                (pl.col("qty_start") * pl.col("close_start")).alias("start_value"),
                (pl.col("qty_end") * pl.col("close_end")).alias("end_value"),
            )
            .with_columns(
                (pl.col("end_value") - pl.col("start_value") + pl.col("flow_sum")).alias("contribution_value")
            )
            .select(["symbol", "contribution_value"])
            .sort("contribution_value", descending=True)
            .collect()
        )

        series = self.portfolio_series(
            account,
            start=window.start,
            end=window.end,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )
        initial_value = _safe_float(series.select(pl.col("value").first()).item())
        final_value = _safe_float(series.select(pl.col("value").last()).item())
        denom = initial_value if initial_value > 0 else max(final_value, 1.0)

        rows = rows.with_columns((pl.col("contribution_value") / pl.lit(denom)).alias("contribution_pct"))
        total_contribution_value = _safe_float(rows.select(pl.sum("contribution_value")).item())
        total_contribution_pct = total_contribution_value / denom

        return {
            "account": account,
            "start": window.start,
            "end": window.end,
            "total_contribution_value": total_contribution_value,
            "total_contribution_pct": total_contribution_pct,
            "rows": rows.to_dicts(),
        }

    def portfolio_composition(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> dict[str, object]:
        window = self._window_from_data(account, start, end)
        panel = self._daily_symbol_values(
            account,
            start=window.start,
            end=window.end,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )
        if panel.is_empty():
            return {
                "account": account,
                "start": window.start,
                "end": window.end,
                "rows": [],
                "start_snapshot": [],
                "end_snapshot": [],
            }

        start_snapshot_date = panel.select(pl.col("date").min()).item()
        end_snapshot_date = panel.select(pl.col("date").max()).item()
        start_snapshot = (
            panel.lazy()
            .filter(pl.col("date") == pl.lit(start_snapshot_date))
            .select(["symbol", "value", "weight"])
            .sort("value", descending=True)
            .collect()
        )
        end_snapshot = (
            panel.lazy()
            .filter(pl.col("date") == pl.lit(end_snapshot_date))
            .select(["symbol", "value", "weight"])
            .sort("value", descending=True)
            .collect()
        )

        return {
            "account": account,
            "start": window.start,
            "end": window.end,
            "rows": panel.select(["date", "symbol", "value", "weight"]).to_dicts(),
            "start_snapshot": start_snapshot.to_dicts(),
            "end_snapshot": end_snapshot.to_dicts(),
        }

    def portfolio_activity(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> dict[str, object]:
        window = self._window_from_data(account, start, end)
        symbols = self._selected_symbols(
            account,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
            end=window.end,
        )

        tx = self._investable_transactions(account).filter(
            (pl.col("date") >= pl.lit(window.start))
            & (pl.col("date") <= pl.lit(window.end))
            & (pl.col("action").is_in(["BUY", "SELL"]))
        )
        if symbols:
            tx = tx.filter(pl.col("symbol").is_in(symbols))
        else:
            tx = tx.head(0)

        rows = (
            tx.lazy()
            .with_columns(
                (pl.col("quantity") * pl.col("price")).abs().alias("gross_value"),
                pl.col("amount").alias("net_cash"),
            )
            .select(["date", "symbol", "action", "quantity", "price", "gross_value", "net_cash", "currency"])
            .sort(["date", "symbol"], descending=[True, False])
            .collect()
        )

        return {
            "account": account,
            "start": window.start,
            "end": window.end,
            "rows": rows.to_dicts(),
        }

    def portfolio_changes(
        self,
        account: str,
        start: date | None = None,
        end: date | None = None,
        include_symbols: list[str] | None = None,
        exclude_symbols: list[str] | None = None,
    ) -> dict[str, object]:
        window = self._window_from_data(account, start, end)
        tx_all = self._investable_transactions(account)

        symbols = (
            tx_all.filter(pl.col("date") <= pl.lit(window.end))
            .select("symbol")
            .unique()
            .get_column("symbol")
            .to_list()
        )
        if include_symbols:
            include_upper = {s.upper() for s in include_symbols}
            symbols = [s for s in symbols if s in include_upper]
        if exclude_symbols:
            exclude_upper = {s.upper() for s in exclude_symbols}
            symbols = [s for s in symbols if s not in exclude_upper]

        if not symbols:
            return {"account": account, "start": window.start, "end": window.end, "rows": []}

        start_px = (
            self._prices_for_symbols(symbols, window.start, window.end, account)
            .lazy()
            .filter(pl.col("date") <= pl.lit(window.start))
            .sort(["symbol", "date"])
            .group_by("symbol")
            .agg(pl.col("close").last().alias("close_start"))
            .collect()
        )
        end_px = (
            self._prices_for_symbols(symbols, window.start, window.end, account)
            .lazy()
            .filter(pl.col("date") <= pl.lit(window.end))
            .sort(["symbol", "date"])
            .group_by("symbol")
            .agg(pl.col("close").last().alias("close_end"))
            .collect()
        )

        qty_before_start = (
            tx_all.filter((pl.col("symbol").is_in(symbols)) & (pl.col("date") < pl.lit(window.start)))
            .group_by("symbol")
            .agg(pl.sum("quantity_delta").alias("qty_start"))
        )
        qty_end = (
            tx_all.filter((pl.col("symbol").is_in(symbols)) & (pl.col("date") <= pl.lit(window.end)))
            .group_by("symbol")
            .agg(pl.sum("quantity_delta").alias("qty_end"))
        )
        trades_in_window = (
            tx_all.filter((pl.col("symbol").is_in(symbols)) & (pl.col("date") >= pl.lit(window.start)) & (pl.col("date") <= pl.lit(window.end)))
            .with_columns(
                pl.when(pl.col("action") == "BUY")
                .then((-pl.col("amount") - pl.col("fees")).clip(lower_bound=0.0))
                .when(pl.col("action") == "SELL")
                .then(-(pl.col("amount") + pl.col("fees")).clip(lower_bound=0.0))
                .otherwise(0.0)
                .alias("trade_value")
            )
            .group_by("symbol")
            .agg(pl.sum("trade_value").alias("trade_value"))
        )

        rows = (
            pl.DataFrame({"symbol": symbols})
            .lazy()
            .join(qty_before_start.lazy(), on="symbol", how="left")
            .join(qty_end.lazy(), on="symbol", how="left")
            .join(start_px.lazy(), on="symbol", how="left")
            .join(end_px.lazy(), on="symbol", how="left")
            .join(trades_in_window.lazy(), on="symbol", how="left")
            .with_columns(
                pl.col("qty_start").fill_null(0.0),
                pl.col("qty_end").fill_null(0.0),
                pl.col("close_start").fill_null(0.0),
                pl.col("close_end").fill_null(0.0),
                pl.col("trade_value").fill_null(0.0),
            )
            .with_columns(
                (pl.col("qty_start") * pl.col("close_start")).alias("value_start"),
                (pl.col("qty_end") * pl.col("close_end")).alias("value_end"),
            )
            .collect()
        )

        total_start = _safe_float(rows.select(pl.sum("value_start")).item())
        total_end = _safe_float(rows.select(pl.sum("value_end")).item())
        total_start = total_start if total_start > 0 else 1.0
        total_end = total_end if total_end > 0 else 1.0

        rows = (
            rows.lazy()
            .with_columns(
                (pl.col("value_start") / pl.lit(total_start)).alias("weight_start"),
                (pl.col("value_end") / pl.lit(total_end)).alias("weight_end"),
            )
            .with_columns((pl.col("weight_end") - pl.col("weight_start")).alias("weight_change"))
            .with_columns(
                pl.when((pl.col("qty_start") == 0) & (pl.col("qty_end") != 0))
                .then(pl.lit("OPENED"))
                .when((pl.col("qty_start") != 0) & (pl.col("qty_end") == 0))
                .then(pl.lit("CLOSED"))
                .when(pl.col("qty_end").abs() > pl.col("qty_start").abs())
                .then(pl.lit("INCREASED"))
                .when(pl.col("qty_end").abs() < pl.col("qty_start").abs())
                .then(pl.lit("DECREASED"))
                .otherwise(pl.lit("UNCHANGED"))
                .alias("status")
            )
            .filter((pl.col("trade_value") != 0.0) | (pl.col("weight_change").abs() > 1e-12))
            .select(
                [
                    "symbol",
                    "qty_start",
                    "qty_end",
                    "value_start",
                    "value_end",
                    "weight_start",
                    "weight_end",
                    "weight_change",
                    "trade_value",
                    "status",
                ]
            )
            .sort(["status", "weight_change"], descending=[False, True])
            .collect()
        )

        return {
            "account": account,
            "start": window.start,
            "end": window.end,
            "rows": rows.to_dicts(),
        }
