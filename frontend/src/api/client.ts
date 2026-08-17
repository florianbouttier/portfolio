import type {
  AttributionResponse,
  BenchmarkSeriesResponse,
  CorrelationResponse,
  CurrencyImpactResponse,
  FocusTodayResponse,
  FreshnessResponse,
  MethodologyIdentityResponse,
  HoldingsResponse,
  MetricsResponse,
  PortfolioActivityResponse,
  PortfolioBoundsResponse,
  PortfolioChangesResponse,
  PortfolioCompositionResponse,
  RiskProfileResponse,
  PortfolioSeriesResponse,
  PortfolioSummaryResponse,
  WindowImpactResponse,
} from "../types";

function defaultApiBase(): string {
  return "/api";
}

const API_BASE = import.meta.env.VITE_API_URL ?? defaultApiBase();
const API_BASES = [API_BASE];

function toQuery(params: Record<string, string | number | boolean | undefined>): string {
  const query = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === "") {
      continue;
    }
    query.append(key, String(value));
  }
  return query.toString();
}

async function request<T>(path: string): Promise<T> {
  let lastError: Error | null = null;

  for (const base of API_BASES) {
    for (let attempt = 0; attempt < 3; attempt += 1) {
      try {
        const response = await fetch(`${base}${path}`);
        const contentType = response.headers.get("content-type") ?? "";
        if (!response.ok) {
          const message = await response.text();
          throw new Error(message || `API request failed (${response.status})`);
        }
        if (!contentType.includes("application/json")) {
          throw new Error(`Unexpected response from ${base}`);
        }
        return (await response.json()) as T;
      } catch (error) {
        lastError = error instanceof Error ? error : new Error("Unexpected request failure");
        if (attempt < 2) {
          await new Promise((resolve) => {
            window.setTimeout(resolve, 250 * (attempt + 1));
          });
        }
      }
    }
  }

  throw lastError ?? new Error("API request failed");
}

export async function fetchPortfolioBounds(account: string): Promise<PortfolioBoundsResponse> {
  const query = toQuery({ account });
  return request<PortfolioBoundsResponse>(`/portfolio/bounds?${query}`);
}

export async function fetchPortfolioFreshness(account: string): Promise<FreshnessResponse> {
  const query = toQuery({ account });
  return request<FreshnessResponse>(`/portfolio/freshness?${query}`);
}

export async function fetchMethodologyIdentity(): Promise<MethodologyIdentityResponse> {
  return request<MethodologyIdentityResponse>("/methodology/identity");
}

export async function fetchPortfolioSummary(account: string): Promise<PortfolioSummaryResponse> {
  const query = toQuery({ account });
  return request<PortfolioSummaryResponse>(`/portfolio/summary?${query}`);
}

export async function fetchFocusToday(params: {
  account: string;
  date?: string;
  benchmarkSymbol?: string;
  baseCurrency?: string;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<FocusTodayResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.date) query.append("date", params.date);
  if (params.benchmarkSymbol) query.append("benchmark_symbol", params.benchmarkSymbol);
  if (params.baseCurrency) query.append("base_currency", params.baseCurrency);
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));
  return request<FocusTodayResponse>(`/focus/today?${query.toString()}`);
}

export async function fetchPortfolioSeries(params: {
  account: string;
  start?: string;
  end?: string;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<PortfolioSeriesResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.start) query.append("start", params.start);
  if (params.end) query.append("end", params.end);
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));

  return request<PortfolioSeriesResponse>(`/portfolio/series?${query.toString()}`);
}

export async function fetchPortfolioMetrics(params: {
  account: string;
  start?: string;
  end?: string;
  benchmark?: boolean;
  benchmarkSymbol?: string;
  rfRate?: number;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<MetricsResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.start) query.append("start", params.start);
  if (params.end) query.append("end", params.end);
  if (params.benchmark !== undefined) query.append("benchmark", String(params.benchmark));
  if (params.benchmarkSymbol) query.append("benchmark_symbol", params.benchmarkSymbol);
  if (params.rfRate !== undefined) query.append("rf_rate", String(params.rfRate));
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));

  return request<MetricsResponse>(`/portfolio/metrics?${query.toString()}`);
}

export async function fetchRiskProfile(params: {
  account: string;
  start?: string;
  end?: string;
  benchmarkSymbol?: string;
  bins?: number;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<RiskProfileResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.start) query.append("start", params.start);
  if (params.end) query.append("end", params.end);
  if (params.benchmarkSymbol) query.append("benchmark_symbol", params.benchmarkSymbol);
  if (params.bins !== undefined) query.append("bins", String(params.bins));
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));

  return request<RiskProfileResponse>(`/portfolio/risk-profile?${query.toString()}`);
}

export async function fetchCorrelation(params: {
  account: string;
  start?: string;
  end?: string;
  benchmarkSymbol?: string;
  returnMode?: "raw" | "excess";
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<CorrelationResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.start) query.append("start", params.start);
  if (params.end) query.append("end", params.end);
  if (params.benchmarkSymbol) query.append("benchmark_symbol", params.benchmarkSymbol);
  if (params.returnMode) query.append("return_mode", params.returnMode);
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));

  return request<CorrelationResponse>(`/portfolio/correlation?${query.toString()}`);
}

export async function fetchCurrencyImpact(params: {
  account: string;
  start?: string;
  end?: string;
  baseCurrency?: string;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<CurrencyImpactResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.start) query.append("start", params.start);
  if (params.end) query.append("end", params.end);
  if (params.baseCurrency) query.append("base_currency", params.baseCurrency);
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));
  return request<CurrencyImpactResponse>(`/portfolio/currency-impact?${query.toString()}`);
}

export async function fetchHoldings(params: {
  account: string;
  date?: string;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<HoldingsResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.date) query.append("date", params.date);
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));
  return request<HoldingsResponse>(`/portfolio/holdings?${query.toString()}`);
}

export async function fetchAttribution(params: {
  account: string;
  start?: string;
  end?: string;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<AttributionResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.start) query.append("start", params.start);
  if (params.end) query.append("end", params.end);
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));
  return request<AttributionResponse>(`/portfolio/attribution?${query.toString()}`);
}

export async function fetchPortfolioComposition(params: {
  account: string;
  start?: string;
  end?: string;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<PortfolioCompositionResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.start) query.append("start", params.start);
  if (params.end) query.append("end", params.end);
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));
  return request<PortfolioCompositionResponse>(`/portfolio/composition?${query.toString()}`);
}

export async function fetchPortfolioActivity(params: {
  account: string;
  start?: string;
  end?: string;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<PortfolioActivityResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.start) query.append("start", params.start);
  if (params.end) query.append("end", params.end);
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));
  return request<PortfolioActivityResponse>(`/portfolio/activity?${query.toString()}`);
}

export async function fetchBenchmarkSeries(params: {
  account: string;
  start?: string;
  end?: string;
  benchmarkSymbol?: string;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<BenchmarkSeriesResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.start) query.append("start", params.start);
  if (params.end) query.append("end", params.end);
  if (params.benchmarkSymbol) query.append("benchmark_symbol", params.benchmarkSymbol);
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));
  return request<BenchmarkSeriesResponse>(`/benchmark/series?${query.toString()}`);
}

export async function fetchPortfolioChanges(params: {
  account: string;
  start?: string;
  end?: string;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<PortfolioChangesResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.start) query.append("start", params.start);
  if (params.end) query.append("end", params.end);
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));
  return request<PortfolioChangesResponse>(`/portfolio/changes?${query.toString()}`);
}

export async function fetchWindowImpact(params: {
  account: string;
  start?: string;
  end?: string;
  baseCurrency?: string;
  includeSymbols?: string[];
  excludeSymbols?: string[];
}): Promise<WindowImpactResponse> {
  const query = new URLSearchParams();
  query.append("account", params.account);
  if (params.start) query.append("start", params.start);
  if (params.end) query.append("end", params.end);
  if (params.baseCurrency) query.append("base_currency", params.baseCurrency);
  params.includeSymbols?.forEach((s) => query.append("include_symbols", s));
  params.excludeSymbols?.forEach((s) => query.append("exclude_symbols", s));
  return request<WindowImpactResponse>(`/portfolio/window-impact?${query.toString()}`);
}
