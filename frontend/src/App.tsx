import { useEffect, useMemo, useState } from "react";
import Plot from "react-plotly.js";

import {
  fetchCurrencyImpact,
  fetchPortfolioActivity,
  fetchAttribution,
  fetchBenchmarkSeries,
  fetchFocusToday,
  fetchHoldings,
  fetchPortfolioComposition,
  fetchPortfolioBounds,
  fetchPortfolioChanges,
  fetchPortfolioMetrics,
  fetchPortfolioSeries,
  fetchPortfolioSummary,
  fetchWindowImpact,
} from "./api/client";
import type {
  AttributionResponse,
  BenchmarkSeriesResponse,
  CurrencyImpactResponse,
  FocusTodayResponse,
  HoldingsResponse,
  MetricsResponse,
  PortfolioActivityResponse,
  PortfolioChangesResponse,
  PortfolioCompositionResponse,
  PortfolioSeriesResponse,
  PortfolioSummaryResponse,
  WindowImpactResponse,
  ValueBreakdownRow,
} from "./types";
import { downloadCsv } from "./utils/csv";

function formatPctMagnitude(value: number): string {
  const scaled = value * 100;
  if (!Number.isFinite(scaled) || Math.abs(scaled) < 1e-12) {
    return "0.00";
  }
  const rendered = scaled.toPrecision(2);
  if (rendered.includes("e")) {
    return scaled.toFixed(2);
  }
  return `${Number(rendered)}`;
}

function pct(value: number): string {
  return `${formatPctMagnitude(value)}%`;
}

function signedPct(value: number): string {
  const sign = value > 0 ? "+" : "";
  return `${sign}${formatPctMagnitude(value)}%`;
}

function num(value: number): string {
  return value.toLocaleString(undefined, { maximumFractionDigits: 2 });
}

function money(value: number, currency: "EUR" | "USD"): string {
  return value.toLocaleString(undefined, {
    style: "currency",
    currency,
    maximumFractionDigits: 0,
  });
}

function signedNum(value: number): string {
  const sign = value > 0 ? "+" : "";
  return `${sign}${num(value)}`;
}

function formatDateInput(date: Date): string {
  const year = date.getFullYear();
  const month = `${date.getMonth() + 1}`.padStart(2, "0");
  const day = `${date.getDate()}`.padStart(2, "0");
  return `${year}-${month}-${day}`;
}

function shiftDays(date: Date, days: number): Date {
  const next = new Date(date);
  next.setDate(next.getDate() + days);
  return next;
}

function buildDefaultWindow(boundsStart: string): { start: string; end: string } {
  const today = new Date();
  const end = formatDateInput(today);
  const rollingStart = formatDateInput(shiftDays(today, -7));
  const start = rollingStart < boundsStart ? boundsStart : rollingStart;
  return { start, end: end < start ? start : end };
}

function formatParisDateTime(value: string | null | undefined): string {
  if (!value) return "...";
  return new Intl.DateTimeFormat("fr-FR", {
    timeZone: "Europe/Paris",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function formatParisTime(value: string | null | undefined): string {
  if (!value) return "...";
  return new Intl.DateTimeFormat("fr-FR", {
    timeZone: "Europe/Paris",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function formatNyTime(value: string | null | undefined): string {
  if (!value) return "...";
  return new Intl.DateTimeFormat("en-US", {
    timeZone: "America/New_York",
    hour: "2-digit",
    minute: "2-digit",
    hour12: false,
  }).format(new Date(value));
}

function asInputSymbols(raw: string): string[] {
  return raw
    .split(",")
    .map((item) => item.trim().toUpperCase())
    .filter(Boolean);
}

function buildMonthlyHeatmap(monthly: MetricsResponse["monthly_returns"]): {
  x: string[];
  y: string[];
  z: number[][];
} {
  const years = [...new Set(monthly.map((m) => m.year))].sort((a, b) => a - b);
  const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const matrix = years.map((year) =>
    months.map((_, idx) => {
      const found = monthly.find((m) => m.year === year && m.month === idx + 1);
      return found ? found.return * 100 : null;
    })
  );

  return { x: months, y: years.map(String), z: matrix };
}

function buildCompoundedSeries(rows: Array<{ date: string; daily_return: number }>): Array<{ date: string; cumulative: number }> {
  let wealth = 1;
  return rows.map((row) => {
    wealth *= 1 + row.daily_return;
    return { date: row.date, cumulative: (wealth - 1) * 100 };
  });
}

function deltaClass(value: number): string {
  if (value > 0) return "is-positive";
  if (value < 0) return "is-negative";
  return "is-neutral";
}

function nativeBreakdown(rows: ValueBreakdownRow[]): string {
  const values = rows
    .filter((row) => Math.abs(row.native_value) >= 0.01)
    .map((row) => `${row.currency} ${num(row.native_value)}`);
  return values.length > 0 ? values.join(" · ") : "No balance";
}

function buildCompositionTraces(rows: PortfolioCompositionResponse["rows"]): Array<Record<string, unknown>> {
  const symbols = [...new Set(rows.map((row) => row.symbol))];
  return symbols.map((symbol) => {
    const points = rows.filter((row) => row.symbol === symbol);
    return {
      x: points.map((point) => point.date),
      y: points.map((point) => point.weight * 100),
      type: "scatter",
      mode: "lines",
      stackgroup: "weights",
      groupnorm: "percent",
      name: symbol,
      hovertemplate: `${symbol}<br>%{x}<br>%{y:.2f}%<extra></extra>`,
      line: { width: 1.6 },
    };
  });
}

function MetricCompareCard(props: {
  label: string;
  portfolio: number;
  benchmark?: number;
  format?: "pct" | "num";
}) {
  const { label, portfolio, benchmark = 0, format = "pct" } = props;
  const delta = portfolio - benchmark;
  const formatter = format === "pct" ? pct : (value: number) => value.toFixed(2);
  const deltaFormatter = format === "pct" ? signedPct : signedNum;

  return (
    <article className="metric-card">
      <span className="metric-label">{label}</span>
      <div className="metric-compare-grid">
        <div>
          <span className="metric-caption">Portfolio</span>
          <strong>{formatter(portfolio)}</strong>
        </div>
        <div>
          <span className="metric-caption">SPY</span>
          <strong>{formatter(benchmark)}</strong>
        </div>
        <div className={deltaClass(delta)}>
          <span className="metric-caption">Delta</span>
          <strong>{deltaFormatter(delta)}</strong>
        </div>
      </div>
    </article>
  );
}

function BalanceCard(props: {
  label: string;
  eurValue: number;
  usdValue: number;
  note: string;
}) {
  const { label, eurValue, usdValue, note } = props;
  return (
    <article className="balance-card">
      <span className="metric-label">{label}</span>
      <strong>{money(eurValue, "EUR")}</strong>
      <div className="balance-secondary">{money(usdValue, "USD")}</div>
      <small>{note}</small>
    </article>
  );
}

export default function App() {
  const [view, setView] = useState<"dashboard" | "focus">("dashboard");
  const [account, setAccount] = useState("CTO");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [benchmarkEnabled, setBenchmarkEnabled] = useState(true);
  const [benchmarkSymbol, setBenchmarkSymbol] = useState("SPY");
  const [includeSymbolsRaw, setIncludeSymbolsRaw] = useState("");
  const [excludeSymbolsRaw, setExcludeSymbolsRaw] = useState("");
  const [loading, setLoading] = useState(false);
  const [boundsLoading, setBoundsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [series, setSeries] = useState<PortfolioSeriesResponse | null>(null);
  const [benchmarkSeries, setBenchmarkSeries] = useState<BenchmarkSeriesResponse | null>(null);
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [benchmarkMetrics, setBenchmarkMetrics] = useState<MetricsResponse | null>(null);
  const [currencyImpact, setCurrencyImpact] = useState<CurrencyImpactResponse | null>(null);
  const [windowImpact, setWindowImpact] = useState<WindowImpactResponse | null>(null);
  const [holdings, setHoldings] = useState<HoldingsResponse | null>(null);
  const [attribution, setAttribution] = useState<AttributionResponse | null>(null);
  const [changes, setChanges] = useState<PortfolioChangesResponse | null>(null);
  const [composition, setComposition] = useState<PortfolioCompositionResponse | null>(null);
  const [activity, setActivity] = useState<PortfolioActivityResponse | null>(null);
  const [focusToday, setFocusToday] = useState<FocusTodayResponse | null>(null);
  const [summary, setSummary] = useState<PortfolioSummaryResponse | null>(null);

  const includeSymbols = useMemo(() => asInputSymbols(includeSymbolsRaw), [includeSymbolsRaw]);
  const excludeSymbols = useMemo(() => asInputSymbols(excludeSymbolsRaw), [excludeSymbolsRaw]);

  useEffect(() => {
    let canceled = false;

    async function loadBounds(): Promise<void> {
      try {
        setBoundsLoading(true);
        const [bounds, summaryResponse] = await Promise.all([
          fetchPortfolioBounds(account),
          fetchPortfolioSummary(account),
        ]);
        if (canceled) return;
        const nextWindow = buildDefaultWindow(bounds.start);
        setStart(nextWindow.start);
        setEnd(nextWindow.end);
        setSummary(summaryResponse);
      } catch (err) {
        if (!canceled) {
          setError(err instanceof Error ? err.message : "Unable to load account bounds");
          setStart("");
          setEnd("");
          setSummary(null);
        }
      } finally {
        if (!canceled) {
          setBoundsLoading(false);
        }
      }
    }

    setError(null);
    setStart("");
    setEnd("");
    setSummary(null);
    void loadBounds();

    return () => {
      canceled = true;
    };
  }, [account]);

  useEffect(() => {
    let canceled = false;

    async function load(): Promise<void> {
      if (!start || !end) return;

      try {
        setLoading(true);
        setError(null);

        const [portfolioSeries, portfolioMetrics, portfolioCurrencyImpact, portfolioWindowImpact, currentHoldings, portfolioAttribution, portfolioChanges, portfolioComposition, portfolioActivity, todayFocus] = await Promise.all([
          fetchPortfolioSeries({
            account,
            start,
            end,
            includeSymbols,
            excludeSymbols,
          }),
          fetchPortfolioMetrics({
            account,
            start,
            end,
            benchmark: false,
            includeSymbols,
            excludeSymbols,
          }),
          fetchCurrencyImpact({
            account,
            start,
            end,
            baseCurrency: "EUR",
            includeSymbols,
            excludeSymbols,
          }),
          fetchWindowImpact({
            account,
            start,
            end,
            baseCurrency: "EUR",
            includeSymbols,
            excludeSymbols,
          }),
          fetchHoldings({ account, date: end }),
          fetchAttribution({
            account,
            start,
            end,
            includeSymbols,
            excludeSymbols,
          }),
          fetchPortfolioChanges({
            account,
            start,
            end,
            includeSymbols,
            excludeSymbols,
          }),
          fetchPortfolioComposition({
            account,
            start,
            end,
            includeSymbols,
            excludeSymbols,
          }),
          fetchPortfolioActivity({
            account,
            start,
            end,
            includeSymbols,
            excludeSymbols,
          }),
          fetchFocusToday({
            account,
            benchmarkSymbol,
            baseCurrency: "EUR",
            includeSymbols,
            excludeSymbols,
          }),
        ]);

        let benchmarkSeriesResponse: BenchmarkSeriesResponse | null = null;
        let benchmarkMetricsResponse: MetricsResponse | null = null;

        if (benchmarkEnabled) {
          [benchmarkSeriesResponse, benchmarkMetricsResponse] = await Promise.all([
            fetchBenchmarkSeries({
              account,
              start,
              end,
              benchmarkSymbol,
              includeSymbols,
              excludeSymbols,
            }),
            fetchPortfolioMetrics({
              account,
              start,
              end,
              benchmark: true,
              benchmarkSymbol,
              includeSymbols,
              excludeSymbols,
            }),
          ]);
        }

        if (canceled) return;

        setSeries(portfolioSeries);
        setMetrics(portfolioMetrics);
        setCurrencyImpact(portfolioCurrencyImpact);
        setWindowImpact(portfolioWindowImpact);
        setHoldings(currentHoldings);
        setAttribution(portfolioAttribution);
        setChanges(portfolioChanges);
        setComposition(portfolioComposition);
        setActivity(portfolioActivity);
        setFocusToday(todayFocus);
        setBenchmarkSeries(benchmarkSeriesResponse);
        setBenchmarkMetrics(benchmarkMetricsResponse);
      } catch (err) {
        if (!canceled) {
          setError(err instanceof Error ? err.message : "Unexpected error while loading data");
        }
      } finally {
        if (!canceled) {
          setLoading(false);
        }
      }
    }

    void load();
    return () => {
      canceled = true;
    };
  }, [account, start, end, benchmarkEnabled, benchmarkSymbol, includeSymbols, excludeSymbols]);

  const heatmap = useMemo(() => {
    if (!metrics) return { x: [], y: [], z: [] as Array<Array<number | null>> };
    return buildMonthlyHeatmap(metrics.monthly_returns);
  }, [metrics]);

  const cumulativePortfolio = useMemo(
    () => buildCompoundedSeries(series?.rows ?? []),
    [series]
  );
  const cumulativeBenchmark = useMemo(
    () => buildCompoundedSeries(benchmarkSeries?.rows ?? []),
    [benchmarkSeries]
  );
  const compositionTraces = useMemo(
    () => buildCompositionTraces(composition?.rows ?? []),
    [composition]
  );

  const latestPortfolioValue = series?.rows.at(-1)?.value ?? 0;
  const latestBenchmarkValue = benchmarkSeries?.rows.at(-1)?.value ?? 0;
  const valueGap = latestPortfolioValue - latestBenchmarkValue;
  const cumulativeReturn = metrics?.twr ?? 0;
  const benchmarkCumulativeReturn = benchmarkMetrics?.twr ?? 0;
  const cumulativeGap = cumulativeReturn - benchmarkCumulativeReturn;
  const twrGap = (metrics?.twr ?? 0) - (benchmarkMetrics?.twr ?? 0);
  const drawdownGap = (metrics?.max_drawdown ?? 0) - (benchmarkMetrics?.max_drawdown ?? 0);
  const sharpeGap = (metrics?.sharpe ?? 0) - (benchmarkMetrics?.sharpe ?? 0);
  const topContributors = (attribution?.rows ?? []).slice(0, 5);
  const topDetractors = [...(attribution?.rows ?? [])]
    .sort((a, b) => a.contribution_value - b.contribution_value)
    .slice(0, 5);
  const openedPositions = (changes?.rows ?? []).filter((row) => row.status === "OPENED");
  const closedPositions = (changes?.rows ?? []).filter((row) => row.status === "CLOSED");
  const resizedPositions = (changes?.rows ?? []).filter((row) => row.status === "INCREASED" || row.status === "DECREASED");
  const cashMix = nativeBreakdown(summary?.cash_rows ?? []);
  const positionsMix = nativeBreakdown(summary?.positions_rows ?? []);
  const startAllocation = composition?.start_snapshot ?? [];
  const endAllocation = composition?.end_snapshot ?? [];
  const currencyRows = currencyImpact?.rows ?? [];
  const windowImpactRows = windowImpact?.rows ?? [];
  const focusRows = focusToday?.rows ?? [];
  const focusCurrencyRows = focusToday?.currency_rows ?? [];
  const focusSeries = focusToday?.series ?? [];
  const focusMarkers = focusToday?.trade_markers ?? [];
  const focusImpactRows = useMemo(
    () => [...focusRows].sort((a, b) => Math.abs(b.contribution_pct) - Math.abs(a.contribution_pct)),
    [focusRows]
  );
  const focusWaterfall = useMemo(() => {
    const localRows = focusImpactRows.filter((row) => Math.abs(row.local_pnl) >= 0.01);
    return {
      x: [
        ...localRows.map((row) => row.symbol),
        "Local subtotal",
        "FX translation",
        "EUR total",
      ],
      y: [
        ...localRows.map((row) => ((focusToday?.previous_value ?? 0) > 0 ? (row.local_pnl / (focusToday?.previous_value ?? 1)) * 100 : 0)),
        (focusToday?.local_return ?? 0) * 100,
        (focusToday?.fx_impact_return ?? 0) * 100,
        (focusToday?.portfolio_return ?? 0) * 100,
      ],
      measure: [
        ...localRows.map(() => "relative" as const),
        "total" as const,
        "relative" as const,
        "total" as const,
      ],
      customdata: [
        ...localRows.map((row) => [signedPct(row.local_return_pct), signedNum(row.local_pnl), signedPct((focusToday?.previous_value ?? 0) > 0 ? row.local_pnl / (focusToday?.previous_value ?? 1) : 0)]),
        [signedPct(focusToday?.local_return ?? 0), signedNum(focusToday?.local_pnl ?? 0), signedPct(focusToday?.local_return ?? 0)],
        [signedPct(focusToday?.fx_impact_return ?? 0), signedNum(focusToday?.fx_pnl ?? 0), signedPct(focusToday?.fx_impact_return ?? 0)],
        [signedPct(focusToday?.portfolio_return ?? 0), signedNum(focusToday?.portfolio_pnl ?? 0), signedPct(focusToday?.portfolio_return ?? 0)],
      ],
    };
  }, [focusImpactRows, focusToday]);
  const dashboardWaterfall = useMemo(() => {
    const localRows = windowImpactRows.filter((row) => Math.abs(row.local_pnl_base) >= 0.01);
    return {
      x: [
        ...localRows.map((row) => row.symbol),
        "Local subtotal",
        "FX translation",
        "EUR total",
      ],
      y: [
        ...localRows.map((row) => row.local_contribution_pct * 100),
        (windowImpact?.total_local_return ?? 0) * 100,
        (currencyImpact?.total_fx_impact_return ?? 0) * 100,
        (currencyImpact?.total_return ?? 0) * 100,
      ],
      measure: [
        ...localRows.map(() => "relative" as const),
        "total" as const,
        "relative" as const,
        "total" as const,
      ],
      customdata: [
        ...localRows.map((row) => [signedPct(row.local_return_pct), signedNum(row.local_pnl_base), signedPct(row.local_contribution_pct)]),
        [signedPct(windowImpact?.total_local_return ?? 0), signedNum(windowImpact?.total_local_pnl_base ?? 0), signedPct(windowImpact?.total_local_return ?? 0)],
        [signedPct(currencyImpact?.total_fx_impact_return ?? 0), signedNum(currencyImpact?.total_fx_pnl_base ?? 0), signedPct(currencyImpact?.total_fx_impact_return ?? 0)],
        [signedPct(currencyImpact?.total_return ?? 0), signedNum(currencyImpact?.total_pnl_base ?? 0), signedPct(currencyImpact?.total_return ?? 0)],
      ],
    };
  }, [currencyImpact, windowImpact, windowImpactRows]);
  const focusTopMover = focusImpactRows[0] ?? null;
  const focusWorstMover = [...focusRows].sort((a, b) => a.contribution_pct - b.contribution_pct)[0] ?? null;
  const focusOpenMarkers = [
    focusToday?.premarket_open
      ? {
          value: focusToday.premarket_open,
          label: `Pre-market ${formatParisTime(focusToday.premarket_open)} Paris`,
          color: "#d97706",
          dash: "dot" as const,
          y: 0.92,
        }
      : null,
    focusToday?.market_open
      ? {
          value: focusToday.market_open,
          label: `Cash open ${formatParisTime(focusToday.market_open)} Paris`,
          color: "#0f172a",
          dash: "dash" as const,
          y: 0.78,
        }
      : null,
    focusToday?.market_close
      ? {
          value: focusToday.market_close,
          label: `Cash close ${formatParisTime(focusToday.market_close)} Paris`,
          color: "#475569",
          dash: "dot" as const,
          y: 0.64,
        }
      : null,
  ].filter(Boolean) as Array<{ value: string; label: string; color: string; dash: "dot" | "dash"; y: number }>;

  const plotBaseLayout = {
    paper_bgcolor: "rgba(0,0,0,0)",
    plot_bgcolor: "rgba(0,0,0,0)",
    font: { family: "Manrope, sans-serif", color: "#0f172a" },
    margin: { l: 52, r: 24, t: 30, b: 40 },
    hoverlabel: { bgcolor: "#0f172a", bordercolor: "#cbd5e1", font: { color: "#f8fafc" } },
  } as const;

  return (
    <div className="app-shell">
      <div className="ambient ambient-left" />
      <div className="ambient ambient-right" />

      <main className="page">
        <header className="hero">
          <div className="hero-copy">
            <span className="eyebrow">Portfolio analytics</span>
            <h1>Portfolio vs S&amp;P 500, cash neutralized.</h1>
            <p>
              Comparaison cumulative du portefeuille contre un SPY miroir, avec apports et retraits neutralises, cash affiche a part, attribution et changements de book sur la periode.
            </p>
          </div>

          <div className="hero-board">
            <div className="hero-kpi">
              <span>Cumulative return</span>
              <strong>{signedPct(cumulativeReturn)}</strong>
              <small>{account}, flow-adjusted</small>
            </div>
            <div className="hero-kpi">
              <span>{benchmarkSymbol} return</span>
              <strong>{signedPct(benchmarkCumulativeReturn)}</strong>
              <small>same trade timing</small>
            </div>
            <div className={`hero-kpi ${deltaClass(cumulativeGap)}`}>
              <span>Return gap</span>
              <strong>{signedPct(cumulativeGap)}</strong>
              <small>portfolio - benchmark</small>
            </div>
            <div className="hero-kpi">
              <span>Selected window</span>
              <strong>{start || "..."}</strong>
              <small>{end || "..."}</small>
            </div>
          </div>
        </header>

        <nav className="view-nav" aria-label="Main views">
          <button
            type="button"
            className={`view-tab ${view === "dashboard" ? "is-active" : ""}`}
            onClick={() => setView("dashboard")}
          >
            Dashboard
          </button>
          <button
            type="button"
            className={`view-tab ${view === "focus" ? "is-active" : ""}`}
            onClick={() => setView("focus")}
          >
            Today Focus
          </button>
        </nav>

        <section className="summary-strip">
          <BalanceCard
            label="Invested positions"
            eurValue={summary?.positions_value_eur ?? 0}
            usdValue={summary?.positions_value_usd ?? 0}
            note={positionsMix}
          />
          <BalanceCard
            label="Cash balance"
            eurValue={summary?.cash_value_eur ?? 0}
            usdValue={summary?.cash_value_usd ?? 0}
            note={cashMix}
          />
          <BalanceCard
            label="Total account value"
            eurValue={summary?.total_value_eur ?? 0}
            usdValue={summary?.total_value_usd ?? 0}
            note={`Snapshot ${summary?.as_of ?? "..."}`}
          />
          <article className={`balance-card balance-card-accent ${deltaClass(valueGap)}`}>
            <span className="metric-label">Filtered end value</span>
            <strong>{num(latestPortfolioValue)}</strong>
            <div className="balance-secondary">{benchmarkEnabled ? `${benchmarkSymbol} ${num(latestBenchmarkValue)}` : "Benchmark hidden"}</div>
            <small>{start || "..."} to {end || "..."}</small>
          </article>
        </section>

        {view === "focus" ? (
        <section className="panel focus-panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Today focus</span>
              <h2>Previous close to latest quoted price</h2>
            </div>
            <div className="panel-badge">
              {focusToday?.session ?? "regular"} · {formatParisDateTime(focusToday?.as_of)}
            </div>
          </div>

          <div className="focus-timeline-meta">
            <span className="status-pill">Paris snapshot {formatParisDateTime(focusToday?.as_of)}</span>
            <span className="status-pill">US pre-market {formatNyTime(focusToday?.premarket_open)} NY · {formatParisTime(focusToday?.premarket_open)} Paris</span>
            <span className="status-pill">US cash open {formatNyTime(focusToday?.market_open)} NY · {formatParisTime(focusToday?.market_open)} Paris</span>
            <span className="status-pill">US cash close {formatNyTime(focusToday?.market_close)} NY · {formatParisTime(focusToday?.market_close)} Paris</span>
          </div>

          <div className="focus-strip">
            <article className="focus-card">
              <span className="metric-label">Portfolio day return</span>
              <strong className={deltaClass(focusToday?.portfolio_return ?? 0)}>{signedPct(focusToday?.portfolio_return ?? 0)}</strong>
              <small>{signedNum(focusToday?.portfolio_pnl ?? 0)} EUR</small>
            </article>
            <article className="focus-card">
              <span className="metric-label">{benchmarkSymbol} day return</span>
              <strong className={deltaClass(focusToday?.benchmark_return ?? 0)}>{signedPct(focusToday?.benchmark_return ?? 0)}</strong>
              <small>{signedNum(focusToday?.benchmark_pnl ?? 0)} EUR</small>
            </article>
            <article className={`focus-card ${deltaClass(focusToday?.return_gap ?? 0)}`}>
              <span className="metric-label">Day gap</span>
              <strong>{signedPct(focusToday?.return_gap ?? 0)}</strong>
              <small>portfolio - benchmark</small>
            </article>
            <article className={`focus-card ${deltaClass(focusToday?.local_pnl ?? 0)}`}>
              <span className="metric-label">Local move</span>
              <strong>{signedPct(focusToday?.local_return ?? 0)}</strong>
              <small>{signedNum(focusToday?.local_pnl ?? 0)} EUR before FX</small>
            </article>
            <article className={`focus-card ${deltaClass(focusToday?.fx_pnl ?? 0)}`}>
              <span className="metric-label">FX translation</span>
              <strong>{signedPct(focusToday?.fx_impact_return ?? 0)}</strong>
              <small>{signedNum(focusToday?.fx_pnl ?? 0)} EUR from FX</small>
            </article>
            <article className="focus-card">
              <span className="metric-label">Reference base</span>
              <strong>{money(focusToday?.previous_value ?? 0, "EUR")}</strong>
              <small>yesterday close invested book</small>
            </article>
            <article className={`focus-card ${deltaClass(focusTopMover?.contribution_pct ?? 0)}`}>
              <span className="metric-label">Top driver</span>
              <strong>{focusTopMover?.symbol ?? "..."}</strong>
              <small>{focusTopMover ? `${signedPct(focusTopMover.contribution_pct)} · ${signedNum(focusTopMover.pnl)} EUR` : "No move"}</small>
            </article>
            <article className={`focus-card ${deltaClass(focusWorstMover?.contribution_pct ?? 0)}`}>
              <span className="metric-label">Lagging name</span>
              <strong>{focusWorstMover?.symbol ?? "..."}</strong>
              <small>{focusWorstMover ? `${signedPct(focusWorstMover.contribution_pct)} · ${signedNum(focusWorstMover.pnl)} EUR` : "No move"}</small>
            </article>
          </div>

          <article className="panel panel-inner">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Intraday</span>
                <h2>Portfolio vs {benchmarkSymbol} through the session</h2>
              </div>
            </div>
            <Plot
              style={{ width: "100%", height: 340 }}
              data={[
                {
                  x: focusSeries.map((row) => row.timestamp),
                  y: focusSeries.map((row) => row.portfolio_return * 100),
                  type: "scatter",
                  mode: "lines",
                  name: "Portfolio",
                  line: { color: "#2563eb", width: 3 },
                },
                {
                  x: focusSeries.map((row) => row.timestamp),
                  y: focusSeries.map((row) => row.benchmark_return * 100),
                  type: "scatter",
                  mode: "lines",
                  name: benchmarkSymbol,
                  line: { color: "#0f766e", width: 2.5 },
                },
                {
                  x: focusMarkers.map((row) => row.timestamp),
                  y: focusMarkers.map((row) => row.portfolio_return * 100),
                  type: "scatter",
                  mode: "markers",
                  name: "Trades",
                  marker: {
                    size: 11,
                    color: focusMarkers.map((row) => (row.action === "BUY" ? "#22c55e" : "#f43f5e")),
                    symbol: focusMarkers.map((row) => (row.action === "BUY" ? "triangle-up" : "triangle-down")),
                    line: { color: "#ffffff", width: 1.5 },
                  },
                  text: focusMarkers.map((row) => `${row.action} ${row.symbol} ${num(row.quantity)} @ ${num(row.price)}`),
                  hovertemplate: "%{text}<br>%{x}<br>Portfolio %{y:.2f}%<extra></extra>",
                },
              ]}
              layout={{
                ...plotBaseLayout,
                yaxis: { ticksuffix: "%", gridcolor: "#e5e7eb", zerolinecolor: "#cbd5e1" },
                xaxis: { gridcolor: "#f1f5f9" },
                legend: { orientation: "h", x: 0, y: 1.08 },
                shapes: focusOpenMarkers.map((marker) => ({
                  type: "line",
                  x0: marker.value,
                  x1: marker.value,
                  y0: 0,
                  y1: 1,
                  yref: "paper",
                  line: { color: marker.color, dash: marker.dash, width: 2 },
                })),
                annotations: focusOpenMarkers.map((marker) => ({
                  x: marker.value,
                  y: marker.y,
                  yref: "paper",
                  text: marker.label,
                  showarrow: false,
                  xanchor: "left",
                  bgcolor: "#ffffff",
                  bordercolor: marker.color,
                  borderpad: 4,
                  font: { color: marker.color, size: 11 },
                })),
              }}
              config={{ responsive: true, displaylogo: false }}
            />
          </article>

          <article className="panel panel-inner focus-section-gap">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Deep dive</span>
                <h2>Contribution by stock today</h2>
              </div>
            </div>
            <div className="focus-impact-note">
              <span className="status-pill">Stocks first, then local subtotal, then FX, then EUR total</span>
              <span className="status-pill">Bars show contribution to performance, labels show local return</span>
              <span className="status-pill">Hover keeps P&amp;L in EUR</span>
            </div>
            <Plot
              style={{ width: "100%", height: 380 }}
              data={[
                {
                  type: "waterfall",
                  orientation: "v",
                  x: focusWaterfall.x,
                  y: focusWaterfall.y,
                  measure: focusWaterfall.measure,
                  connector: { line: { color: "#cbd5e1" } },
                  increasing: { marker: { color: "#2563eb" } },
                  decreasing: { marker: { color: "#f43f5e" } },
                  totals: { marker: { color: "#0f172a" } },
                  customdata: focusWaterfall.customdata,
                  text: focusWaterfall.customdata.map((row) => row[0]),
                  textposition: "outside",
                  hovertemplate: "%{x}<br>Contribution %{customdata[2]}<br>Local return %{customdata[0]}<br>P&L %{customdata[1]} EUR<extra></extra>",
                },
              ]}
              layout={{
                ...plotBaseLayout,
                margin: { l: 60, r: 20, t: 24, b: 64 },
                yaxis: {
                  title: { text: "Contribution to return" },
                  ticksuffix: "%",
                  gridcolor: "#e5e7eb",
                  zerolinecolor: "#cbd5e1",
                },
                xaxis: { tickangle: -18 },
                showlegend: false,
              }}
              config={{ responsive: true, displaylogo: false }}
            />
          </article>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Ccy</th>
                  <th>Quantity</th>
                  <th>Prev close</th>
                  <th>Current</th>
                  <th>Local return</th>
                  <th>FX move</th>
                  <th>P&amp;L</th>
                  <th>Local P&amp;L</th>
                  <th>FX P&amp;L</th>
                  <th>Contribution</th>
                  <th>Weight</th>
                </tr>
              </thead>
              <tbody>
                {focusRows.map((row) => (
                  <tr key={`focus-${row.symbol}`}>
                    <td>{row.symbol}</td>
                    <td>{row.currency}</td>
                    <td>{num(row.quantity)}</td>
                    <td>{num(row.previous_close)}</td>
                    <td>{num(row.current_price)}</td>
                    <td className={deltaClass(row.local_return_pct)}>{signedPct(row.local_return_pct)}</td>
                    <td className={deltaClass(row.fx_return_pct)}>{signedPct(row.fx_return_pct)}</td>
                    <td className={deltaClass(row.pnl)}>{signedNum(row.pnl)} EUR</td>
                    <td className={deltaClass(row.local_pnl)}>{signedNum(row.local_pnl)} EUR</td>
                    <td className={deltaClass(row.fx_pnl)}>{signedNum(row.fx_pnl)} EUR</td>
                    <td className={deltaClass(row.contribution_pct)}>{signedPct(row.contribution_pct)}</td>
                    <td>{pct(row.weight)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="panel-head">
            <div>
              <span className="panel-kicker">Currency view</span>
              <h2>Local move translated into EUR</h2>
            </div>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Currency</th>
                  <th>Prev book</th>
                  <th>Local return</th>
                  <th>FX move</th>
                  <th>EUR return</th>
                  <th>Local P&amp;L</th>
                  <th>FX P&amp;L</th>
                  <th>Total P&amp;L</th>
                  <th>Weight</th>
                </tr>
              </thead>
              <tbody>
                {focusCurrencyRows.map((row) => (
                  <tr key={`focus-ccy-${row.currency}`}>
                    <td>{row.currency}</td>
                    <td>{num(row.previous_value)} EUR</td>
                    <td className={deltaClass(row.local_return_pct)}>{signedPct(row.local_return_pct)}</td>
                    <td className={deltaClass(row.fx_return_pct)}>{signedPct(row.fx_return_pct)}</td>
                    <td className={deltaClass(row.return_pct)}>{signedPct(row.return_pct)}</td>
                    <td className={deltaClass(row.local_pnl)}>{signedNum(row.local_pnl)} EUR</td>
                    <td className={deltaClass(row.fx_pnl)}>{signedNum(row.fx_pnl)} EUR</td>
                    <td className={deltaClass(row.pnl)}>{signedNum(row.pnl)} EUR</td>
                    <td>{pct(row.weight)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
        ) : null}

        {view === "dashboard" ? (
        <>
        <section className="control-panel">
          <div className="control-grid">
            <label className="field">
              <span>Account</span>
              <select value={account} onChange={(e) => setAccount(e.target.value)}>
                <option value="CTO">CTO</option>
                <option value="PEA">PEA</option>
              </select>
            </label>

            <label className="field">
              <span>Start</span>
              <input type="date" value={start} onChange={(e) => setStart(e.target.value)} />
            </label>

            <label className="field">
              <span>End</span>
              <input type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
            </label>

            <label className="field toggle-field">
              <span>Benchmark overlay</span>
              <button
                type="button"
                className={`toggle-chip ${benchmarkEnabled ? "is-active" : ""}`}
                onClick={() => setBenchmarkEnabled((prev) => !prev)}
              >
                {benchmarkEnabled ? "SPY on" : "Off"}
              </button>
            </label>

            <label className="field">
              <span>Benchmark symbol</span>
              <input value={benchmarkSymbol} onChange={(e) => setBenchmarkSymbol(e.target.value.toUpperCase())} />
            </label>

            <label className="field field-wide">
              <span>Include symbols</span>
              <input value={includeSymbolsRaw} onChange={(e) => setIncludeSymbolsRaw(e.target.value)} placeholder="NVDA,GOOGL" />
            </label>

            <label className="field field-wide">
              <span>Exclude symbols</span>
              <input value={excludeSymbolsRaw} onChange={(e) => setExcludeSymbolsRaw(e.target.value)} placeholder="WBD" />
            </label>
          </div>

          <div className="control-meta">
            <span className={`status-pill ${(loading || boundsLoading) ? "is-loading" : ""}`}>
              {(loading || boundsLoading) ? "Refreshing" : error ? "Load issue" : "Data loaded"}
            </span>
            {error ? <span className="status-pill is-error">{error}</span> : null}
            {!error && metrics && benchmarkMetrics ? (
              <>
                <span className={`status-pill ${deltaClass(twrGap)}`}>TWR gap {signedPct(twrGap)}</span>
                <span className={`status-pill ${deltaClass(sharpeGap)}`}>Sharpe gap {signedNum(sharpeGap)}</span>
                <span className={`status-pill ${deltaClass(-drawdownGap)}`}>Drawdown gap {signedPct(drawdownGap)}</span>
              </>
            ) : null}
          </div>
        </section>

        <section className="metric-strip">
          <MetricCompareCard label="Time-weighted return" portfolio={metrics?.twr ?? 0} benchmark={benchmarkMetrics?.twr ?? 0} />
          <MetricCompareCard label="Money-weighted return" portfolio={metrics?.mwr ?? 0} benchmark={benchmarkMetrics?.mwr ?? 0} />
          <MetricCompareCard label="Annualized return" portfolio={metrics?.annualized_return ?? 0} benchmark={benchmarkMetrics?.annualized_return ?? 0} />
          <MetricCompareCard label="Volatility" portfolio={metrics?.volatility ?? 0} benchmark={benchmarkMetrics?.volatility ?? 0} />
          <MetricCompareCard label="Max drawdown" portfolio={metrics?.max_drawdown ?? 0} benchmark={benchmarkMetrics?.max_drawdown ?? 0} />
          <MetricCompareCard label="Sharpe ratio" portfolio={metrics?.sharpe ?? 0} benchmark={benchmarkMetrics?.sharpe ?? 0} format="num" />
        </section>

        <section className="dashboard-grid">
          <article className="panel panel-main">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Overview</span>
                <h2>Cumulative return, cash flows neutralized</h2>
              </div>
              <div className="panel-badge">{account} vs {benchmarkSymbol}</div>
            </div>
            <Plot
              style={{ width: "100%", height: 420 }}
              data={[
                {
                  x: cumulativePortfolio.map((r) => r.date),
                  y: cumulativePortfolio.map((r) => r.cumulative),
                  type: "scatter",
                  mode: "lines",
                  name: `${account} cumulative`,
                  line: { color: "#2563eb", width: 3 },
                },
                {
                  x: cumulativeBenchmark.map((r) => r.date),
                  y: cumulativeBenchmark.map((r) => r.cumulative),
                  type: "scatter",
                  mode: "lines",
                  name: `${benchmarkSymbol} cumulative`,
                  line: { color: "#0f766e", width: 2.5 },
                  visible: benchmarkEnabled ? true : "legendonly",
                },
              ]}
              layout={{
                ...plotBaseLayout,
                legend: { orientation: "h", x: 0, y: 1.08 },
                yaxis: { ticksuffix: "%", gridcolor: "#e5e7eb", zerolinecolor: "#cbd5e1" },
                xaxis: { gridcolor: "#f1f5f9" },
              }}
              config={{ responsive: true, displaylogo: false }}
            />
          </article>

          <article className="panel panel-side">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Invested capital</span>
                <h2>Filtered end-of-day value</h2>
              </div>
            </div>
            <Plot
              style={{ width: "100%", height: 420 }}
              data={[
                {
                  x: series?.rows.map((r) => r.date) ?? [],
                  y: series?.rows.map((r) => r.value) ?? [],
                  type: "scatter",
                  mode: "lines",
                  name: `${account} value`,
                  line: { color: "#2563eb", width: 2.5 },
                },
                {
                  x: benchmarkSeries?.rows.map((r) => r.date) ?? [],
                  y: benchmarkSeries?.rows.map((r) => r.value) ?? [],
                  type: "scatter",
                  mode: "lines",
                  name: `${benchmarkSymbol} mirrored value`,
                  line: { color: "#64748b", width: 2.5 },
                  visible: benchmarkEnabled ? true : "legendonly",
                },
              ]}
              layout={{
                ...plotBaseLayout,
                yaxis: { gridcolor: "#e5e7eb", zerolinecolor: "#cbd5e1" },
                xaxis: { gridcolor: "#f1f5f9" },
                legend: { orientation: "h", x: 0, y: 1.08 },
              }}
              config={{ responsive: true, displaylogo: false }}
            />
          </article>
        </section>

        <section className="dashboard-grid">
          <article className="panel">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Composition</span>
                <h2>Portfolio weights over time</h2>
              </div>
              <div className="panel-badge">Daily weights by symbol</div>
            </div>
            <Plot
              style={{ width: "100%", height: 360 }}
              data={compositionTraces}
              layout={{
                ...plotBaseLayout,
                yaxis: { ticksuffix: "%", gridcolor: "#e5e7eb", zerolinecolor: "#cbd5e1" },
                xaxis: { gridcolor: "#f1f5f9" },
                legend: { orientation: "h", x: 0, y: 1.08 },
              }}
              config={{ responsive: true, displaylogo: false }}
            />
          </article>

          <article className="panel">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Allocation</span>
                <h2>Start vs end mix</h2>
              </div>
            </div>
            <div className="donut-grid">
              <Plot
                style={{ width: "100%", height: 320 }}
                data={[
                  {
                    labels: startAllocation.map((row) => row.symbol),
                    values: startAllocation.map((row) => row.weight * 100),
                    type: "pie",
                    hole: 0.62,
                    sort: false,
                    textinfo: "label+percent",
                  },
                ]}
                layout={{
                  ...plotBaseLayout,
                  showlegend: false,
                  margin: { l: 10, r: 10, t: 30, b: 10 },
                  annotations: [{ text: "Start", x: 0.5, y: 0.5, showarrow: false, font: { size: 18, color: "#0f172a" } }],
                }}
                config={{ responsive: true, displaylogo: false }}
              />
              <Plot
                style={{ width: "100%", height: 320 }}
                data={[
                  {
                    labels: endAllocation.map((row) => row.symbol),
                    values: endAllocation.map((row) => row.weight * 100),
                    type: "pie",
                    hole: 0.62,
                    sort: false,
                    textinfo: "label+percent",
                  },
                ]}
                layout={{
                  ...plotBaseLayout,
                  showlegend: false,
                  margin: { l: 10, r: 10, t: 30, b: 10 },
                  annotations: [{ text: "End", x: 0.5, y: 0.5, showarrow: false, font: { size: 18, color: "#0f172a" } }],
                }}
                config={{ responsive: true, displaylogo: false }}
              />
            </div>
          </article>
        </section>

        <section className="dashboard-grid">
          <article className="panel">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Risk</span>
                <h2>Drawdown overlay</h2>
              </div>
            </div>
            <Plot
              style={{ width: "100%", height: 320 }}
              data={[
                {
                  x: series?.rows.map((r) => r.date) ?? [],
                  y: series?.rows.map((r) => r.drawdown * 100) ?? [],
                  type: "scatter",
                  mode: "lines",
                  fill: "tozeroy",
                  line: { color: "#ef4444", width: 2.5 },
                  fillcolor: "rgba(239, 68, 68, 0.12)",
                  name: `${account} drawdown`,
                },
                {
                  x: benchmarkSeries?.rows.map((r) => r.date) ?? [],
                  y: benchmarkSeries?.rows.map((r) => r.drawdown * 100) ?? [],
                  type: "scatter",
                  mode: "lines",
                  line: { color: "#f59e0b", width: 2 },
                  name: `${benchmarkSymbol} drawdown`,
                  visible: benchmarkEnabled ? true : "legendonly",
                },
              ]}
              layout={{
                ...plotBaseLayout,
                yaxis: { ticksuffix: "%", gridcolor: "#e5e7eb", zerolinecolor: "#cbd5e1" },
                xaxis: { gridcolor: "#f1f5f9" },
                legend: { orientation: "h", x: 0, y: 1.08 },
              }}
              config={{ responsive: true, displaylogo: false }}
            />
          </article>

          <article className="panel">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Stability</span>
                <h2>Rolling Sharpe (63d)</h2>
              </div>
            </div>
            <Plot
              style={{ width: "100%", height: 320 }}
              data={[
                {
                  x: metrics?.rolling_sharpe.map((r) => r.date) ?? [],
                  y: metrics?.rolling_sharpe.map((r) => r.value) ?? [],
                  type: "scatter",
                  mode: "lines",
                  line: { color: "#0f766e", width: 2.5 },
                  name: `${account} rolling Sharpe`,
                },
                {
                  x: benchmarkMetrics?.rolling_sharpe.map((r) => r.date) ?? [],
                  y: benchmarkMetrics?.rolling_sharpe.map((r) => r.value) ?? [],
                  type: "scatter",
                  mode: "lines",
                  line: { color: "#2563eb", width: 2.2 },
                  name: `${benchmarkSymbol} rolling Sharpe`,
                  visible: benchmarkEnabled ? true : "legendonly",
                },
              ]}
              layout={{
                ...plotBaseLayout,
                yaxis: { gridcolor: "#e5e7eb", zerolinecolor: "#cbd5e1" },
                xaxis: { gridcolor: "#f1f5f9" },
                legend: { orientation: "h", x: 0, y: 1.08 },
              }}
              config={{ responsive: true, displaylogo: false }}
            />
          </article>
        </section>

        <section className="dashboard-grid">
          <article className="panel">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Returns</span>
                <h2>Monthly heatmap</h2>
              </div>
            </div>
            <Plot
              style={{ width: "100%", height: 360 }}
              data={[
                {
                  x: heatmap.x,
                  y: heatmap.y,
                  z: heatmap.z,
                  type: "heatmap",
                  colorscale: [
                    [0, "#fca5a5"],
                    [0.5, "#f8fafc"],
                    [1, "#86efac"],
                  ],
                  zmid: 0,
                  hovertemplate: "Year %{y}<br>%{x}: %{z:.2f}%<extra></extra>",
                },
              ]}
              layout={{
                ...plotBaseLayout,
                xaxis: { side: "top" },
                yaxis: { autorange: "reversed" },
              }}
              config={{ responsive: true, displaylogo: false }}
            />
          </article>

          <article className="panel">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Attribution</span>
                <h2>Waterfall by stock</h2>
              </div>
            </div>
            <Plot
              style={{ width: "100%", height: 360 }}
              data={[
                {
                  type: "waterfall",
                  orientation: "v",
                  x: attribution?.rows.map((r) => r.symbol) ?? [],
                  y: attribution?.rows.map((r) => r.contribution_value) ?? [],
                  measure: (attribution?.rows.map(() => "relative") ?? []) as Array<"relative" | "absolute" | "total">,
                  connector: { line: { color: "#cbd5e1" } },
                  increasing: { marker: { color: "#22c55e" } },
                  decreasing: { marker: { color: "#f43f5e" } },
                },
              ]}
              layout={plotBaseLayout}
              config={{ responsive: true, displaylogo: false }}
            />
          </article>
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Window impact</span>
              <h2>Stocks first, then local subtotal, then FX</h2>
            </div>
            <div className="panel-badge">
              {signedPct(windowImpact?.total_local_return ?? 0)} local + {signedPct(currencyImpact?.total_fx_impact_return ?? 0)} FX
            </div>
          </div>
          <div className="focus-impact-note">
            <span className="status-pill">Bars show contribution to performance on the selected window</span>
            <span className="status-pill">Labels show local return per stock</span>
            <span className="status-pill">Hover keeps P&amp;L in EUR</span>
          </div>
          <Plot
            style={{ width: "100%", height: 360 }}
            data={[
              {
                type: "waterfall",
                orientation: "v",
                x: dashboardWaterfall.x,
                y: dashboardWaterfall.y,
                measure: dashboardWaterfall.measure,
                connector: { line: { color: "#cbd5e1" } },
                increasing: { marker: { color: "#2563eb" } },
                decreasing: { marker: { color: "#f43f5e" } },
                totals: { marker: { color: "#0f172a" } },
                customdata: dashboardWaterfall.customdata,
                text: dashboardWaterfall.customdata.map((row) => row[0]),
                textposition: "outside",
                hovertemplate: "%{x}<br>Contribution %{customdata[2]}<br>Local return %{customdata[0]}<br>P&L %{customdata[1]} EUR<extra></extra>",
              },
            ]}
            layout={{
              ...plotBaseLayout,
              margin: { l: 60, r: 20, t: 24, b: 64 },
              yaxis: { title: { text: "Contribution to return" }, ticksuffix: "%", gridcolor: "#e5e7eb", zerolinecolor: "#cbd5e1" },
              xaxis: { tickangle: -16 },
              showlegend: false,
            }}
            config={{ responsive: true, displaylogo: false }}
          />
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Currency detail</span>
              <h2>Return stack on the selected window</h2>
            </div>
            <div className="panel-badge">
              Start book {money(currencyImpact?.total_start_value_base ?? 0, "EUR")}
            </div>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Currency</th>
                  <th>Start local</th>
                  <th>Start weight</th>
                  <th>Local return</th>
                  <th>FX move</th>
                  <th>FX impact</th>
                  <th>EUR return</th>
                  <th>Local P&amp;L</th>
                  <th>FX P&amp;L</th>
                </tr>
              </thead>
              <tbody>
                {currencyRows.map((row) => (
                  <tr key={`currency-${row.currency}`}>
                    <td>{row.currency}</td>
                    <td>{num(row.start_value_local)} {row.currency}</td>
                    <td>{pct(row.weight_start)}</td>
                    <td className={deltaClass(row.local_return)}>{signedPct(row.local_return)}</td>
                    <td className={deltaClass(row.fx_rate_return)}>{signedPct(row.fx_rate_return)}</td>
                    <td className={deltaClass(row.fx_impact_return)}>{signedPct(row.fx_impact_return)}</td>
                    <td className={deltaClass(row.total_return)}>{signedPct(row.total_return)}</td>
                    <td className={deltaClass(row.local_pnl_base)}>{signedNum(row.local_pnl_base)} EUR</td>
                    <td className={deltaClass(row.fx_pnl_base)}>{signedNum(row.fx_pnl_base)} EUR</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="insight-grid">
          <article className="panel insight-panel">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Winners</span>
                <h2>Top contributors</h2>
              </div>
            </div>
            <ul className="insight-list">
              {topContributors.map((row) => (
                <li key={`top-${row.symbol}`}>
                  <span>{row.symbol}</span>
                  <strong className={deltaClass(row.contribution_value)}>{signedNum(row.contribution_value)}</strong>
                </li>
              ))}
            </ul>
          </article>

          <article className="panel insight-panel">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Losers</span>
                <h2>Top detractors</h2>
              </div>
            </div>
            <ul className="insight-list">
              {topDetractors.map((row) => (
                <li key={`low-${row.symbol}`}>
                  <span>{row.symbol}</span>
                  <strong className={deltaClass(row.contribution_value)}>{signedNum(row.contribution_value)}</strong>
                </li>
              ))}
            </ul>
          </article>
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Activity</span>
              <h2>Trade timeline</h2>
            </div>
            <div className="panel-badge">{activity?.rows.length ?? 0} trades in window</div>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Symbol</th>
                  <th>Action</th>
                  <th>Quantity</th>
                  <th>Price</th>
                  <th>Gross value</th>
                  <th>Net cash</th>
                </tr>
              </thead>
              <tbody>
                {(activity?.rows ?? []).map((row) => (
                  <tr key={`${row.date}-${row.symbol}-${row.action}-${row.quantity}`}>
                    <td>{row.date}</td>
                    <td>{row.symbol}</td>
                    <td className={deltaClass(row.action === "BUY" ? 1 : -1)}>{row.action}</td>
                    <td>{num(row.quantity)}</td>
                    <td>{num(row.price)}</td>
                    <td>{num(row.gross_value)} {row.currency}</td>
                    <td className={deltaClass(row.net_cash)}>{signedNum(row.net_cash)} {row.currency}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Portfolio changes</span>
              <h2>Opened, closed, increased, decreased</h2>
            </div>
            <div className="panel-badge">
              {openedPositions.length} opened, {closedPositions.length} closed, {resizedPositions.length} resized
            </div>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Status</th>
                  <th>Trade value</th>
                  <th>Weight start</th>
                  <th>Weight end</th>
                  <th>Weight change</th>
                  <th>Value start</th>
                  <th>Value end</th>
                </tr>
              </thead>
              <tbody>
                {(changes?.rows ?? []).map((row) => (
                  <tr key={`${row.symbol}-${row.status}`}>
                    <td>{row.symbol}</td>
                    <td>
                      <span className={`status-tag status-${row.status.toLowerCase()}`}>{row.status}</span>
                    </td>
                    <td className={deltaClass(row.trade_value)}>{signedNum(row.trade_value)}</td>
                    <td>{pct(row.weight_start)}</td>
                    <td>{pct(row.weight_end)}</td>
                    <td className={deltaClass(row.weight_change)}>{signedPct(row.weight_change)}</td>
                    <td>{num(row.value_start)}</td>
                    <td>{num(row.value_end)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Current book</span>
              <h2>Holdings</h2>
            </div>
            <button type="button" className="button" onClick={() => downloadCsv(`holdings_${account}.csv`, holdings?.rows ?? [])}>
              Export CSV
            </button>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>First buy</th>
                  <th>Last trade</th>
                  <th>Quantity</th>
                  <th>Close</th>
                  <th>Value</th>
                  <th>Weight</th>
                  <th>P&amp;L</th>
                  <th>Contribution</th>
                </tr>
              </thead>
              <tbody>
                {(holdings?.rows ?? []).map((row) => (
                  <tr key={row.symbol}>
                    <td>{row.symbol}</td>
                    <td>{row.first_buy_date ?? "-"}</td>
                    <td>{row.last_trade_date ?? "-"}</td>
                    <td>{num(row.quantity)}</td>
                    <td>{num(row.close)}</td>
                    <td>{num(row.value)}</td>
                    <td>{pct(row.weight)}</td>
                    <td className={deltaClass(row.pnl)}>{signedNum(row.pnl)}</td>
                    <td className={deltaClass(row.contribution)}>{signedPct(row.contribution)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Allocation snapshots</span>
              <h2>Current vs entry mix</h2>
            </div>
            <button type="button" className="button" onClick={() => downloadCsv(`composition_${account}.csv`, composition?.rows ?? [])}>
              Export CSV
            </button>
          </div>

          <div className="donut-grid">
            <Plot
              style={{ width: "100%", height: 320 }}
              data={[
                {
                  labels: startAllocation.map((row) => row.symbol),
                  values: startAllocation.map((row) => row.value),
                  type: "pie",
                  hole: 0.62,
                  sort: false,
                  textinfo: "label+percent",
                },
              ]}
              layout={{
                ...plotBaseLayout,
                showlegend: false,
                margin: { l: 10, r: 10, t: 30, b: 10 },
                annotations: [{ text: "Entry mix", x: 0.5, y: 0.5, showarrow: false, font: { size: 18, color: "#0f172a" } }],
              }}
              config={{ responsive: true, displaylogo: false }}
            />
            <Plot
              style={{ width: "100%", height: 320 }}
              data={[
                {
                  labels: endAllocation.map((row) => row.symbol),
                  values: endAllocation.map((row) => row.value),
                  type: "pie",
                  hole: 0.62,
                  sort: false,
                  textinfo: "label+percent",
                },
              ]}
              layout={{
                ...plotBaseLayout,
                showlegend: false,
                margin: { l: 10, r: 10, t: 30, b: 10 },
                annotations: [{ text: "Current mix", x: 0.5, y: 0.5, showarrow: false, font: { size: 18, color: "#0f172a" } }],
              }}
              config={{ responsive: true, displaylogo: false }}
            />
          </div>
        </section>
        </>
        ) : null}
      </main>
    </div>
  );
}
