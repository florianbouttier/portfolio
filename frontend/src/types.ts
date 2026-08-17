export type Account = "CTO" | "PEA" | "TOTAL";

export interface SeriesPoint {
  date: string;
  value: number;
  external_flow: number;
  internal_flow: number;
  daily_return: number;
  drawdown: number;
}

export interface PortfolioSeriesResponse {
  account: Account;
  start: string;
  end: string;
  rows: SeriesPoint[];
}

export interface PortfolioBoundsResponse {
  account: Account;
  start: string;
  end: string;
}

export interface FreshnessSourceRow {
  source: "positions" | "cash" | "transactions" | "prices" | "fx" | "valuation";
  observed_through: string | null;
  age_days: number | null;
  staleness_threshold_days: number;
  status: "current" | "stale" | "missing" | "future_invalid";
}

export interface FreshnessResponse {
  account: Account;
  as_of: string;
  status: "final" | "provisional";
  sources: FreshnessSourceRow[];
  warnings: string[];
}

export interface MethodologyIdentityResponse {
  methodology_version: string;
  data_vintage: string;
  commit: string;
  status: "provisional" | "final" | "superseded";
  warnings: string[];
}

export interface ValueBreakdownRow {
  currency: string;
  native_value: number;
  value_eur: number;
  value_usd: number;
}

export interface PortfolioSummaryResponse {
  account: Account;
  as_of: string;
  positions_value_eur: number;
  positions_value_usd: number;
  cash_value_eur: number;
  cash_value_usd: number;
  total_value_eur: number;
  total_value_usd: number;
  positions_rows: ValueBreakdownRow[];
  cash_rows: ValueBreakdownRow[];
}

export interface MetricsResponse {
  account: Account;
  start: string;
  end: string;
  total_return: number;
  twr: number;
  mwr: number;
  annualized_return: number;
  volatility: number;
  max_drawdown: number;
  sharpe: number;
  calmar: number;
  monthly_returns: Array<{ year: number; month: number; return: number }>;
  rolling_sharpe: Array<{ date: string; value: number }>;
}

export interface RiskTailMetric {
  confidence: number;
  z_score: number;
  normal_var: number;
  normal_tvar: number;
  historical_var: number;
  historical_tvar: number;
}

export interface RiskDistributionStats {
  name: string;
  sample_size: number;
  mean_return: number;
  std_dev: number;
  min_return: number;
  max_return: number;
  skewness: number;
  tail: RiskTailMetric[];
}

export interface RiskHistogramBin {
  bin_low: number;
  bin_high: number;
  bin_mid: number;
  portfolio_count: number;
  benchmark_count: number;
}

export interface RiskDailyReturnRow {
  date: string;
  portfolio_return: number;
  benchmark_return: number;
}

export interface RiskProfileResponse {
  account: Account;
  benchmark: string;
  start: string;
  end: string;
  confidence_levels: number[];
  portfolio: RiskDistributionStats;
  benchmark_stats: RiskDistributionStats;
  histogram: RiskHistogramBin[];
  daily_returns: RiskDailyReturnRow[];
}

export interface MatrixCell {
  row_symbol: string;
  column_symbol: string;
  value: number;
  sample_size: number;
}

export interface SymbolRiskRow {
  symbol: string;
  sample_size: number;
  mean_return: number;
  daily_volatility: number;
  annualized_volatility: number;
}

export interface CorrelationResponse {
  account: Account;
  benchmark: string;
  return_mode: "raw" | "excess";
  start: string;
  end: string;
  symbols: string[];
  sample_size: number;
  portfolio_volatility: number;
  benchmark_volatility: number;
  symbol_stats: SymbolRiskRow[];
  covariance: MatrixCell[];
  correlation: MatrixCell[];
}

export interface CurrencyImpactRow {
  currency: string;
  start_value_local: number;
  end_value_local: number;
  fx_rate_start: number;
  fx_rate_end: number;
  start_value_base: number;
  weight_start: number;
  local_return: number;
  fx_rate_return: number;
  fx_impact_return: number;
  total_return: number;
  local_pnl_base: number;
  fx_pnl_base: number;
  total_pnl_base: number;
}

export interface CurrencyImpactResponse {
  account: Account;
  start: string;
  end: string;
  base_currency: string;
  total_start_value_base: number;
  total_local_pnl_base: number;
  total_fx_pnl_base: number;
  total_pnl_base: number;
  total_local_return: number;
  total_fx_impact_return: number;
  total_return: number;
  rows: CurrencyImpactRow[];
}

export interface HoldingRow {
  symbol: string;
  quantity: number;
  close: number;
  value: number;
  weight: number;
  pnl: number;
  contribution: number;
  first_buy_date: string | null;
  last_trade_date: string | null;
}

export interface HoldingsResponse {
  account: Account;
  date: string;
  rows: HoldingRow[];
}

export interface AttributionRow {
  symbol: string;
  contribution_value: number;
  contribution_pct: number;
}

export interface AttributionResponse {
  account: Account;
  start: string;
  end: string;
  total_contribution_value: number;
  total_contribution_pct: number;
  rows: AttributionRow[];
}

export interface WindowImpactRow {
  symbol: string;
  currency: string;
  start_value_base: number;
  local_pnl_base: number;
  local_return_pct: number;
  local_contribution_pct: number;
}

export interface WindowImpactResponse {
  account: Account;
  start: string;
  end: string;
  base_currency: string;
  total_start_value_base: number;
  total_local_pnl_base: number;
  total_local_return: number;
  rows: WindowImpactRow[];
}

export interface PortfolioChangeRow {
  symbol: string;
  qty_start: number;
  qty_end: number;
  value_start: number;
  value_end: number;
  weight_start: number;
  weight_end: number;
  weight_change: number;
  trade_value: number;
  status: string;
}

export interface PortfolioChangesResponse {
  account: Account;
  start: string;
  end: string;
  rows: PortfolioChangeRow[];
}

export interface PortfolioCompositionPoint {
  date: string;
  symbol: string;
  value: number;
  weight: number;
}

export interface PortfolioCompositionSnapshotRow {
  symbol: string;
  value: number;
  weight: number;
}

export interface PortfolioCompositionResponse {
  account: Account;
  start: string;
  end: string;
  rows: PortfolioCompositionPoint[];
  start_snapshot: PortfolioCompositionSnapshotRow[];
  end_snapshot: PortfolioCompositionSnapshotRow[];
}

export interface PortfolioActivityRow {
  date: string;
  symbol: string;
  action: string;
  quantity: number;
  price: number;
  gross_value: number;
  net_cash: number;
  currency: string;
}

export interface PortfolioActivityResponse {
  account: Account;
  start: string;
  end: string;
  rows: PortfolioActivityRow[];
}

export interface FocusTodayRow {
  symbol: string;
  quantity: number;
  currency: string;
  previous_close: number;
  current_price: number;
  previous_fx: number;
  current_fx: number;
  previous_value: number;
  current_value: number;
  local_pnl: number;
  fx_pnl: number;
  pnl: number;
  local_return_pct: number;
  fx_return_pct: number;
  return_pct: number;
  contribution_pct: number;
  weight: number;
}

export interface FocusTodayCurrencyRow {
  currency: string;
  previous_value: number;
  current_value: number;
  weight: number;
  local_pnl: number;
  fx_pnl: number;
  pnl: number;
  local_return_pct: number;
  fx_return_pct: number;
  return_pct: number;
}

export interface FocusTodaySeriesPoint {
  timestamp: string;
  portfolio_return: number;
  benchmark_return: number;
  portfolio_value: number;
}

export interface FocusTodayTradeMarker {
  timestamp: string;
  symbol: string;
  action: string;
  quantity: number;
  price: number;
  portfolio_return: number;
}

export interface FocusTodayResponse {
  account: Account;
  benchmark: string;
  base_currency: string;
  focus_date: string;
  baseline_mode: string;
  baseline_at: string;
  session: string;
  as_of: string;
  premarket_open: string | null;
  market_open: string | null;
  market_close: string | null;
  market_timezone: string | null;
  benchmark_local_return: number;
  benchmark_local_pnl: number;
  portfolio_return: number;
  benchmark_return: number;
  return_gap: number;
  local_pnl: number;
  fx_pnl: number;
  local_return: number;
  fx_impact_return: number;
  portfolio_pnl: number;
  benchmark_pnl: number;
  previous_value: number;
  current_value: number;
  benchmark_current_value: number;
  rows: FocusTodayRow[];
  currency_rows: FocusTodayCurrencyRow[];
  series: FocusTodaySeriesPoint[];
  trade_markers: FocusTodayTradeMarker[];
}

export interface BenchmarkSeriesResponse {
  account: Account;
  benchmark: string;
  start: string;
  end: string;
  rows: SeriesPoint[];
}
