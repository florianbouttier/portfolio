from __future__ import annotations

from datetime import date
from typing import Annotated

import polars as pl
from fastapi import APIRouter, File, HTTPException, Query, UploadFile

from app.analytics.engine import AnalyticsEngine
from app.core.config import settings
from app.models.schemas import (
    AttributionResponse,
    BenchmarkSeriesResponse,
    CorrelationResponse,
    CurrencyImpactResponse,
    FallbackLineageResponse,
    FocusTodayResponse,
    FreshnessResponse,
    HoldingsResponse,
    IngestResponse,
    MetricsResponse,
    MethodologyIdentityResponse,
    PositionDiffResponse,
    PortfolioActivityResponse,
    PortfolioBoundsResponse,
    PortfolioChangesResponse,
    PortfolioCompositionResponse,
    RiskProfileResponse,
    PortfolioSeriesResponse,
    PortfolioSummaryResponse,
    WindowImpactResponse,
)
from app.services.ingest import ingest_transactions_csv
from app.services.methodology_identity import load_methodology_identity
from app.services.portfolio_data import read_latest_position_diffs
from app.services.live_valuation import portfolio_focus_today


router = APIRouter()
engine = AnalyticsEngine()


def _series_to_rows(series: pl.DataFrame) -> list[dict[str, object]]:
    result = (
        series.select(["date", "value", "external_flow", "internal_flow", "daily_return", "drawdown"])
        .with_columns(
            pl.col("value").round(6),
            pl.col("external_flow").round(6),
            pl.col("internal_flow").round(6),
            pl.col("daily_return").round(10),
            pl.col("drawdown").round(10),
        )
        .to_dicts()
    )
    return result


@router.post("/ingest/transactions", response_model=IngestResponse)
async def ingest_transactions(file: UploadFile = File(...)) -> IngestResponse:
    if not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Only CSV files are supported")

    content = await file.read()
    rows = ingest_transactions_csv(content)
    return IngestResponse(rows_ingested=rows, parquet_path=str(settings.transactions_parquet))


@router.get("/portfolio/series", response_model=PortfolioSeriesResponse)
def get_portfolio_series(
    account: str = Query(default="CTO"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> PortfolioSeriesResponse:
    account = account.upper()
    series = engine.portfolio_series(
        account=account,
        start=start,
        end=end,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    rows = _series_to_rows(series)
    if not rows:
        today = date.today()
        return PortfolioSeriesResponse(account=account, start=today, end=today, rows=[])
    return PortfolioSeriesResponse(account=account, start=rows[0]["date"], end=rows[-1]["date"], rows=rows)


@router.get("/portfolio/bounds", response_model=PortfolioBoundsResponse)
def get_portfolio_bounds(
    account: str = Query(default="CTO"),
) -> PortfolioBoundsResponse:
    account = account.upper()
    bounds = engine.account_bounds(account)
    return PortfolioBoundsResponse(account=account, start=bounds.start, end=bounds.end)


@router.get("/portfolio/freshness", response_model=FreshnessResponse)
def get_portfolio_freshness(
    account: str = Query(default="CTO"),
    as_of: date | None = Query(default=None),
) -> FreshnessResponse:
    payload = engine.freshness_contract(account.upper(), as_of=as_of)
    return FreshnessResponse(**payload)


@router.get("/portfolio/fallbacks", response_model=FallbackLineageResponse)
def get_portfolio_fallbacks() -> FallbackLineageResponse:
    return FallbackLineageResponse(**engine.fallback_contract())


@router.get("/methodology/identity", response_model=MethodologyIdentityResponse)
def get_methodology_identity() -> MethodologyIdentityResponse:
    return MethodologyIdentityResponse(
        **load_methodology_identity(settings.methodology_identity_path)
    )


@router.get("/portfolio/summary", response_model=PortfolioSummaryResponse)
def get_portfolio_summary(
    account: str = Query(default="CTO"),
) -> PortfolioSummaryResponse:
    account = account.upper()
    payload = engine.portfolio_summary(account)
    return PortfolioSummaryResponse(**payload)


@router.get("/focus/today", response_model=FocusTodayResponse)
def get_focus_today(
    account: str = Query(default="CTO"),
    date_value: date | None = Query(default=None, alias="date"),
    benchmark_symbol: str = Query(default="SPY"),
    base_currency: str = Query(default="EUR"),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> FocusTodayResponse:
    payload = portfolio_focus_today(
        account=account.upper(),
        benchmark_symbol=benchmark_symbol,
        base_currency=base_currency,
        focus_date=date_value,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    return FocusTodayResponse(**payload)


@router.get("/portfolio/metrics", response_model=MetricsResponse)
def get_portfolio_metrics(
    account: str = Query(default="CTO"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    rf_rate: float = Query(default=0.0),
    benchmark: bool = Query(default=False),
    benchmark_symbol: str = Query(default="SPY"),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> MetricsResponse:
    account = account.upper()
    metrics = engine.metrics(
        account=account,
        start=start,
        end=end,
        rf_rate=rf_rate,
        benchmark=benchmark,
        benchmark_symbol=benchmark_symbol,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    return MetricsResponse(**metrics)


@router.get("/portfolio/risk-profile", response_model=RiskProfileResponse)
def get_portfolio_risk_profile(
    account: str = Query(default="CTO"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    benchmark_symbol: str = Query(default="SPY"),
    bins: int = Query(default=24, ge=8, le=60),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> RiskProfileResponse:
    account = account.upper()
    payload = engine.risk_profile(
        account=account,
        start=start,
        end=end,
        benchmark_symbol=benchmark_symbol,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
        bins=bins,
    )
    return RiskProfileResponse(**payload)


@router.get("/portfolio/correlation", response_model=CorrelationResponse)
def get_portfolio_correlation(
    account: str = Query(default="CTO"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    benchmark_symbol: str = Query(default="SPY"),
    return_mode: str = Query(default="raw", pattern="^(raw|excess)$"),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> CorrelationResponse:
    account = account.upper()
    payload = engine.correlation_profile(
        account=account,
        start=start,
        end=end,
        benchmark_symbol=benchmark_symbol,
        return_mode=return_mode,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    return CorrelationResponse(**payload)


@router.get("/portfolio/currency-impact", response_model=CurrencyImpactResponse)
def get_currency_impact(
    account: str = Query(default="CTO"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    base_currency: str = Query(default="EUR"),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> CurrencyImpactResponse:
    account = account.upper()
    payload = engine.currency_impact(
        account=account,
        start=start,
        end=end,
        base_currency=base_currency,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    return CurrencyImpactResponse(**payload)


@router.get("/portfolio/holdings", response_model=HoldingsResponse)
def get_holdings(
    account: str = Query(default="CTO"),
    date_value: date | None = Query(default=None, alias="date"),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> HoldingsResponse:
    account = account.upper()
    if date_value is None:
        base_series = engine.portfolio_series(
            account=account,
            include_symbols=include_symbols,
            exclude_symbols=exclude_symbols,
        )
        if not base_series.is_empty():
            date_value = base_series.select(pl.col("date").max()).item()
    holdings = engine.holdings(
        account=account,
        as_of=date_value,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    if holdings.is_empty():
        target = date_value or date.today()
        return HoldingsResponse(account=account, date=target, rows=[])

    rows = holdings.to_dicts()
    target_date = date_value or date.today()
    return HoldingsResponse(account=account, date=target_date, rows=rows)


@router.get("/portfolio/attribution", response_model=AttributionResponse)
def get_attribution(
    account: str = Query(default="CTO"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> AttributionResponse:
    account = account.upper()
    payload = engine.attribution(
        account=account,
        start=start,
        end=end,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    return AttributionResponse(**payload)


@router.get("/portfolio/window-impact", response_model=WindowImpactResponse)
def get_window_impact(
    account: str = Query(default="CTO"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    base_currency: str = Query(default="EUR"),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> WindowImpactResponse:
    account = account.upper()
    payload = engine.window_impact(
        account=account,
        start=start,
        end=end,
        base_currency=base_currency,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    return WindowImpactResponse(**payload)


@router.get("/portfolio/composition", response_model=PortfolioCompositionResponse)
def get_portfolio_composition(
    account: str = Query(default="CTO"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> PortfolioCompositionResponse:
    account = account.upper()
    payload = engine.portfolio_composition(
        account=account,
        start=start,
        end=end,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    return PortfolioCompositionResponse(**payload)


@router.get("/portfolio/activity", response_model=PortfolioActivityResponse)
def get_portfolio_activity(
    account: str = Query(default="CTO"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> PortfolioActivityResponse:
    account = account.upper()
    payload = engine.portfolio_activity(
        account=account,
        start=start,
        end=end,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    return PortfolioActivityResponse(**payload)


@router.get("/portfolio/changes", response_model=PortfolioChangesResponse)
def get_portfolio_changes(
    account: str = Query(default="CTO"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> PortfolioChangesResponse:
    account = account.upper()
    payload = engine.portfolio_changes(
        account=account,
        start=start,
        end=end,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    return PortfolioChangesResponse(**payload)


@router.get("/portfolio/position-diffs", response_model=PositionDiffResponse)
def get_portfolio_position_diffs(
    account: str = Query(default="CTO"),
) -> PositionDiffResponse:
    account = account.upper()
    rows = read_latest_position_diffs(account=account)
    if rows.is_empty():
        today = date.today()
        return PositionDiffResponse(account=account, date=today, previous_date=today, rows=[])

    snapshot_date = rows.select(pl.col("date").max()).item()
    previous_date = rows.select(pl.col("previous_date").max()).item()
    payload_rows = rows.select(
        [
            "symbol",
            "previous_quantity",
            "quantity",
            "quantity_delta",
            "previous_market_value",
            "market_value",
            "market_value_delta",
            "status",
            "currency",
        ]
    ).to_dicts()
    return PositionDiffResponse(account=account, date=snapshot_date, previous_date=previous_date, rows=payload_rows)


@router.get("/benchmark/series", response_model=BenchmarkSeriesResponse)
def get_benchmark_series(
    account: str = Query(default="CTO"),
    start: date | None = Query(default=None),
    end: date | None = Query(default=None),
    benchmark_symbol: str = Query(default="SPY"),
    include_symbols: Annotated[list[str] | None, Query()] = None,
    exclude_symbols: Annotated[list[str] | None, Query()] = None,
) -> BenchmarkSeriesResponse:
    account = account.upper()
    series = engine.benchmark_series(
        account=account,
        benchmark_symbol=benchmark_symbol,
        start=start,
        end=end,
        include_symbols=include_symbols,
        exclude_symbols=exclude_symbols,
    )
    rows = _series_to_rows(series)
    if not rows:
        today = date.today()
        return BenchmarkSeriesResponse(
            account=account,
            benchmark=benchmark_symbol.upper(),
            start=today,
            end=today,
            rows=[],
        )
    return BenchmarkSeriesResponse(
        account=account,
        benchmark=benchmark_symbol.upper(),
        start=rows[0]["date"],
        end=rows[-1]["date"],
        rows=rows,
    )


@router.post("/reload")
def reload_data() -> dict[str, str]:
    engine.refresh_prices()
    return {"status": "ok"}
