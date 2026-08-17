from __future__ import annotations

from datetime import date, datetime
from enum import Enum
from typing import Optional

from pydantic import BaseModel, Field


class Account(str, Enum):
    PEA = "PEA"
    CTO = "CTO"
    TOTAL = "TOTAL"


class Action(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    DIVIDEND = "DIVIDEND"
    DEPOSIT = "DEPOSIT"
    WITHDRAWAL = "WITHDRAWAL"
    FEE = "FEE"
    TAX = "TAX"
    INTEREST = "INTEREST"
    TRANSFER = "TRANSFER"
    SPLIT = "SPLIT"


class TransactionIn(BaseModel):
    date: date
    account: Account
    symbol: Optional[str] = None
    action: Action
    quantity: Optional[float] = Field(default=0.0)
    price: Optional[float] = Field(default=0.0)
    currency: str = "EUR"
    fees: Optional[float] = Field(default=0.0)
    fx_rate: Optional[float] = Field(default=1.0)
    amount: Optional[float] = None


class IngestResponse(BaseModel):
    rows_ingested: int
    parquet_path: str


class SeriesPoint(BaseModel):
    date: date
    value: float
    external_flow: float = 0.0
    internal_flow: float = 0.0
    daily_return: float = 0.0
    drawdown: float = 0.0


class PortfolioSeriesResponse(BaseModel):
    account: Account
    start: date
    end: date
    rows: list[SeriesPoint]


class PortfolioBoundsResponse(BaseModel):
    account: Account
    start: date
    end: date


class FreshnessSourceRow(BaseModel):
    source: str
    observed_through: date | None
    age_days: int | None
    staleness_threshold_days: int
    status: str


class FreshnessResponse(BaseModel):
    account: Account
    as_of: date
    status: str
    sources: list[FreshnessSourceRow]
    warnings: list[str]


class FallbackEventRow(BaseModel):
    source: str
    error_type: str
    cause_type: str
    cause: str
    fallback: str
    degraded: bool
    observed_at: datetime


class FallbackLineageResponse(BaseModel):
    status: str
    fallback_count: int
    events: list[FallbackEventRow]


class MethodologyIdentityResponse(BaseModel):
    methodology_version: str
    data_vintage: str
    commit: str
    status: str
    warnings: list[str]


class ValueBreakdownRow(BaseModel):
    currency: str
    native_value: float
    value_eur: float
    value_usd: float


class PortfolioSummaryResponse(BaseModel):
    account: Account
    as_of: date
    positions_value_eur: float
    positions_value_usd: float
    cash_value_eur: float
    cash_value_usd: float
    total_value_eur: float
    total_value_usd: float
    positions_rows: list[ValueBreakdownRow]
    cash_rows: list[ValueBreakdownRow]


class MetricsResponse(BaseModel):
    account: Account
    start: date
    end: date
    total_return: float
    twr: float
    mwr: float
    annualized_return: float
    volatility: float
    max_drawdown: float
    sharpe: float
    calmar: float
    monthly_returns: list[dict[str, float | int | str]]
    rolling_sharpe: list[dict[str, float | str]]


class RiskTailMetric(BaseModel):
    confidence: float
    z_score: float
    normal_var: float
    normal_tvar: float
    historical_var: float
    historical_tvar: float


class RiskDistributionStats(BaseModel):
    name: str
    sample_size: int
    mean_return: float
    std_dev: float
    min_return: float
    max_return: float
    skewness: float
    tail: list[RiskTailMetric]


class RiskHistogramBin(BaseModel):
    bin_low: float
    bin_high: float
    bin_mid: float
    portfolio_count: int
    benchmark_count: int


class RiskDailyReturnRow(BaseModel):
    date: date
    portfolio_return: float
    benchmark_return: float


class RiskProfileResponse(BaseModel):
    account: Account
    benchmark: str
    start: date
    end: date
    confidence_levels: list[float]
    portfolio: RiskDistributionStats
    benchmark_stats: RiskDistributionStats
    histogram: list[RiskHistogramBin]
    daily_returns: list[RiskDailyReturnRow]


class MatrixCell(BaseModel):
    row_symbol: str
    column_symbol: str
    value: float
    sample_size: int


class SymbolRiskRow(BaseModel):
    symbol: str
    sample_size: int
    mean_return: float
    daily_volatility: float
    annualized_volatility: float


class CorrelationResponse(BaseModel):
    account: Account
    benchmark: str
    return_mode: str
    start: date
    end: date
    symbols: list[str]
    sample_size: int
    portfolio_volatility: float
    benchmark_volatility: float
    symbol_stats: list[SymbolRiskRow]
    covariance: list[MatrixCell]
    correlation: list[MatrixCell]


class CurrencyImpactRow(BaseModel):
    currency: str
    start_value_local: float
    end_value_local: float
    fx_rate_start: float
    fx_rate_end: float
    start_value_base: float
    weight_start: float
    local_return: float
    fx_rate_return: float
    fx_impact_return: float
    total_return: float
    local_pnl_base: float
    fx_pnl_base: float
    total_pnl_base: float


class CurrencyImpactResponse(BaseModel):
    account: Account
    start: date
    end: date
    base_currency: str
    total_start_value_base: float
    total_local_pnl_base: float
    total_fx_pnl_base: float
    total_pnl_base: float
    total_local_return: float
    total_fx_impact_return: float
    total_return: float
    rows: list[CurrencyImpactRow]


class HoldingRow(BaseModel):
    symbol: str
    quantity: float
    close: float
    value: float
    weight: float
    pnl: float
    contribution: float
    first_buy_date: date | None = None
    last_trade_date: date | None = None


class HoldingsResponse(BaseModel):
    account: Account
    date: date
    rows: list[HoldingRow]


class AttributionRow(BaseModel):
    symbol: str
    contribution_value: float
    contribution_pct: float


class AttributionResponse(BaseModel):
    account: Account
    start: date
    end: date
    total_contribution_value: float
    total_contribution_pct: float
    rows: list[AttributionRow]


class WindowImpactRow(BaseModel):
    symbol: str
    currency: str
    start_value_base: float
    local_pnl_base: float
    local_return_pct: float
    local_contribution_pct: float


class WindowImpactResponse(BaseModel):
    account: Account
    start: date
    end: date
    base_currency: str
    total_start_value_base: float
    total_local_pnl_base: float
    total_local_return: float
    rows: list[WindowImpactRow]


class PortfolioChangeRow(BaseModel):
    symbol: str
    qty_start: float
    qty_end: float
    value_start: float
    value_end: float
    weight_start: float
    weight_end: float
    weight_change: float
    trade_value: float
    status: str


class PortfolioChangesResponse(BaseModel):
    account: Account
    start: date
    end: date
    rows: list[PortfolioChangeRow]


class PositionDiffRow(BaseModel):
    symbol: str
    previous_quantity: float
    quantity: float
    quantity_delta: float
    previous_market_value: float
    market_value: float
    market_value_delta: float
    status: str
    currency: str


class PositionDiffResponse(BaseModel):
    account: Account
    date: date
    previous_date: date
    rows: list[PositionDiffRow]


class PortfolioCompositionPoint(BaseModel):
    date: date
    symbol: str
    value: float
    weight: float


class PortfolioCompositionSnapshotRow(BaseModel):
    symbol: str
    value: float
    weight: float


class PortfolioCompositionResponse(BaseModel):
    account: Account
    start: date
    end: date
    rows: list[PortfolioCompositionPoint]
    start_snapshot: list[PortfolioCompositionSnapshotRow]
    end_snapshot: list[PortfolioCompositionSnapshotRow]


class PortfolioActivityRow(BaseModel):
    date: date
    symbol: str
    action: str
    quantity: float
    price: float
    gross_value: float
    net_cash: float
    currency: str


class PortfolioActivityResponse(BaseModel):
    account: Account
    start: date
    end: date
    rows: list[PortfolioActivityRow]


class FocusTodayRow(BaseModel):
    symbol: str
    quantity: float
    currency: str
    previous_close: float
    current_price: float
    previous_fx: float
    current_fx: float
    previous_value: float
    current_value: float
    local_pnl: float
    fx_pnl: float
    pnl: float
    local_return_pct: float
    fx_return_pct: float
    return_pct: float
    contribution_pct: float
    weight: float


class FocusTodayCurrencyRow(BaseModel):
    currency: str
    previous_value: float
    current_value: float
    weight: float
    local_pnl: float
    fx_pnl: float
    pnl: float
    local_return_pct: float
    fx_return_pct: float
    return_pct: float


class FocusTodaySeriesPoint(BaseModel):
    timestamp: str
    portfolio_return: float
    benchmark_return: float
    portfolio_value: float


class FocusTodayTradeMarker(BaseModel):
    timestamp: str
    symbol: str
    action: str
    quantity: float
    price: float
    portfolio_return: float


class FocusTodayResponse(BaseModel):
    account: Account
    benchmark: str
    base_currency: str
    focus_date: date
    baseline_mode: str
    baseline_at: str
    session: str
    as_of: str
    premarket_open: str | None = None
    market_open: str | None = None
    market_close: str | None = None
    market_timezone: str | None = None
    benchmark_local_return: float
    benchmark_local_pnl: float
    portfolio_return: float
    benchmark_return: float
    return_gap: float
    local_pnl: float
    fx_pnl: float
    local_return: float
    fx_impact_return: float
    portfolio_pnl: float
    benchmark_pnl: float
    previous_value: float
    current_value: float
    benchmark_current_value: float
    rows: list[FocusTodayRow]
    currency_rows: list[FocusTodayCurrencyRow]
    series: list[FocusTodaySeriesPoint]
    trade_markers: list[FocusTodayTradeMarker]


class BenchmarkSeriesResponse(BaseModel):
    account: Account
    benchmark: str
    start: date
    end: date
    rows: list[SeriesPoint]
