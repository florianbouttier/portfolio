import { useEffect, useMemo, useState } from "react";
import rehypeKatex from "rehype-katex";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";

import {
  fetchCorrelation,
  fetchCurrencyImpact,
  fetchPortfolioActivity,
  fetchBenchmarkSeries,
  fetchFocusToday,
  fetchHoldings,
  fetchMethodologyIdentity,
  fetchPortfolioComposition,
  fetchPortfolioBounds,
  fetchPortfolioFreshness,
  fetchPortfolioChanges,
  fetchPortfolioMetrics,
  fetchPortfolioSeries,
  fetchPortfolioSummary,
  fetchRiskProfile,
  fetchWindowImpact,
} from "./api/client";
import type {
  Account,
  BenchmarkSeriesResponse,
  CorrelationResponse,
  CurrencyImpactResponse,
  FocusTodayResponse,
  FreshnessResponse,
  HoldingsResponse,
  MetricsResponse,
  MethodologyIdentityResponse,
  PortfolioActivityResponse,
  PortfolioChangesResponse,
  PortfolioCompositionResponse,
  PortfolioSeriesResponse,
  PortfolioSummaryResponse,
  RiskDistributionStats,
  RiskProfileResponse,
  WindowImpactResponse,
  ValueBreakdownRow,
} from "./types";
import { CompositionChangeBarChart, MultiLineChart, ReturnHistogramChart, WaterfallChart } from "./components/charts";
import alpharankRepositoryGuideMarkdown from "./docs/alpharank-repository-guide.md?raw";
import performanceMethodologyMarkdown from "./docs/performance-methodology.md?raw";
import {
  DEFAULT_LIFE_AREA_ID,
  LIFE_AREAS,
  getLifeArea,
  type LifeAreaDefinition,
  type LifeAreaId,
} from "./lifeHub";
import { themeColor } from "./theme";
import { downloadCsv } from "./utils/csv";

const DEFAULT_BENCHMARK_SYMBOL = "SPY";
const THEME_STORAGE_KEY = "alpharank-theme";

type AppView = "dashboard" | "focus" | "risk" | "correlation" | "research" | "docs";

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

type CompositionDonutRow = {
  label: string;
  value: number;
};

type CompositionChangeDataset = {
  dates: string[];
  symbols: string[];
  rows: Array<Record<string, string | number>>;
  snapshotsByDate: Record<string, CompositionDonutRow[]>;
};

function buildCompositionChangeDataset(
  rows: PortfolioCompositionResponse["rows"],
  activityRows: PortfolioActivityResponse["rows"]
): CompositionChangeDataset {
  const compositionDates = Array.from(new Set(rows.map((row) => row.date))).sort((a, b) => a.localeCompare(b));
  if (compositionDates.length === 0) {
    return { dates: [], symbols: [], rows: [], snapshotsByDate: {} };
  }

  const weightsByDate = new Map<string, Map<string, number>>();
  for (const row of rows) {
    const current = weightsByDate.get(row.date) ?? new Map<string, number>();
    current.set(row.symbol, row.weight * 100);
    weightsByDate.set(row.date, current);
  }

  const firstDate = compositionDates[0];
  const tradeDates = Array.from(new Set(activityRows.map((row) => row.date)))
    .filter((date) => weightsByDate.has(date))
    .sort((a, b) => a.localeCompare(b));
  const dates = [firstDate, ...tradeDates.filter((date) => date !== firstDate)];
  const displayDates = dates.length > 0 ? dates : [compositionDates[compositionDates.length - 1]];

  const allSymbols = Array.from(
    new Set(
      displayDates.flatMap((date) => Array.from((weightsByDate.get(date) ?? new Map<string, number>()).keys()))
    )
  );
  const lastDate = displayDates[displayDates.length - 1];
  const rankedSymbols = allSymbols
    .map((symbol) => ({
      symbol,
      finalWeight: weightsByDate.get(lastDate)?.get(symbol) ?? 0,
      maxWeight: displayDates.reduce(
        (currentMax, date) => Math.max(currentMax, (weightsByDate.get(date)?.get(symbol) ?? 0)),
        0
      ),
    }))
    .sort((a, b) => b.finalWeight - a.finalWeight || b.maxWeight - a.maxWeight);

  const symbols = rankedSymbols.map((item) => item.symbol);

  const snapshotsByDate = Object.fromEntries(
    displayDates.map((date) => {
      const snapshot = weightsByDate.get(date) ?? new Map<string, number>();
      const rowsForDate = symbols
        .map((symbol) => ({
          label: symbol,
          value: snapshot.get(symbol) ?? 0,
        }))
        .filter((row) => row.value > 0.01);
      rowsForDate.sort((a, b) => b.value - a.value);
      return [date, rowsForDate];
    })
  ) as Record<string, CompositionDonutRow[]>;

  const chartRows = displayDates.map((date) => {
    const snapshot = snapshotsByDate[date] ?? [];
    const baseRow: Record<string, string | number> = { date };
    for (const row of snapshot) {
      baseRow[row.label] = row.value;
    }
    for (const symbol of symbols) {
      if (!(symbol in baseRow)) {
        baseRow[symbol] = 0;
      }
    }
    return baseRow;
  });

  return { dates: displayDates, symbols, rows: chartRows, snapshotsByDate };
}

function formatShortDate(value: string): string {
  return new Intl.DateTimeFormat("fr-FR", {
    month: "short",
    day: "2-digit",
  }).format(new Date(value));
}

function formatLongDate(value: string): string {
  return new Intl.DateTimeFormat("fr-FR", {
    year: "numeric",
    month: "long",
    day: "2-digit",
  }).format(new Date(value));
}

function formatShortTime(value: string): string {
  return new Intl.DateTimeFormat("fr-FR", {
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function MetricCompareCard(props: {
  label: string;
  portfolio: number;
  benchmark?: number;
  benchmarkLabel?: string;
  format?: "pct" | "num";
}) {
  const { label, portfolio, benchmark = 0, benchmarkLabel = DEFAULT_BENCHMARK_SYMBOL, format = "pct" } = props;
  const delta = portfolio - benchmark;
  const formatter = format === "pct" ? pct : (value: number) => value.toFixed(2);
  const deltaFormatter = format === "pct" ? signedPct : signedNum;

  return (
    <article className="metric-card bg-panel border border-border text-text-primary">
      <span className="metric-label">{label}</span>
      <div className="metric-compare-grid">
        <div>
          <span className="metric-caption">Portfolio</span>
          <strong>{formatter(portfolio)}</strong>
        </div>
        <div>
          <span className="metric-caption">{benchmarkLabel}</span>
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
    <article className="balance-card bg-panel border border-border text-text-primary">
      <span className="metric-label">{label}</span>
      <strong>{money(eurValue, "EUR")}</strong>
      <div className="balance-secondary">{money(usdValue, "USD")}</div>
      <small>{note}</small>
    </article>
  );
}

function RiskMetricCard(props: {
  label: string;
  portfolio: number;
  benchmark: number;
  benchmarkLabel: string;
  lowerIsBetter?: boolean;
}) {
  const { benchmark, benchmarkLabel, label, lowerIsBetter = false, portfolio } = props;
  const delta = portfolio - benchmark;
  const deltaScore = lowerIsBetter ? -delta : delta;
  return (
    <article className="metric-card">
      <span className="metric-label">{label}</span>
      <div className="metric-compare-grid">
        <div>
          <span className="metric-label">Portfolio</span>
          <strong>{pct(portfolio)}</strong>
        </div>
        <div>
          <span className="metric-label">{benchmarkLabel}</span>
          <strong>{pct(benchmark)}</strong>
        </div>
        <div className={deltaClass(deltaScore)}>
          <span className="metric-label">Delta</span>
          <strong>{signedPct(delta)}</strong>
        </div>
      </div>
    </article>
  );
}

function tailMetric(stats: RiskDistributionStats | null | undefined, confidence: number) {
  return stats?.tail.find((row) => Math.abs(row.confidence - confidence) < 1e-9) ?? null;
}

function formatMatrixValue(value: number, mode: "correlation" | "covariance"): string {
  if (mode === "correlation") {
    return value.toFixed(2);
  }
  return `${(value * 10000).toFixed(2)}`;
}

function matrixCellBackground(value: number, maxAbs: number, mode: "correlation" | "covariance"): string {
  const denominator = mode === "correlation" ? 1 : Math.max(maxAbs, 1e-12);
  const intensity = Math.min(42, Math.max(0, Math.abs(value) / denominator) * 42);
  const source = value < 0 ? "var(--color-error)" : "var(--color-success)";
  return `color-mix(in srgb, ${source} ${intensity}%, var(--table-bg))`;
}

function MatrixView(props: {
  title: string;
  subtitle: string;
  symbols: string[];
  cells: CorrelationResponse["correlation"];
  mode: "correlation" | "covariance";
}) {
  const { cells, mode, subtitle, symbols, title } = props;
  const maxAbs = cells.reduce((current, cell) => Math.max(current, Math.abs(cell.value)), 0);
  const cellMap = new Map(cells.map((cell) => [`${cell.row_symbol}-${cell.column_symbol}`, cell]));

  return (
    <article className="panel panel-inner correlation-section">
      <div className="panel-head">
        <div>
          <span className="panel-kicker">{title}</span>
          <h2>{subtitle}</h2>
        </div>
        <div className="panel-badge">{symbols.length} symbols</div>
      </div>
      <div className="correlation-matrix-wrap">
        <table className="correlation-matrix">
          <thead>
            <tr>
              <th className="correlation-sticky correlation-corner">Symbol</th>
              {symbols.map((symbol) => (
                <th key={`${title}-${symbol}`}>{symbol}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {symbols.map((rowSymbol) => (
              <tr key={`${title}-${rowSymbol}`}>
                <th className="correlation-sticky correlation-row-label">{rowSymbol}</th>
                {symbols.map((columnSymbol) => {
                  const cell = cellMap.get(`${rowSymbol}-${columnSymbol}`);
                  const value = cell?.value ?? 0;
                  return (
                    <td
                      key={`${title}-${rowSymbol}-${columnSymbol}`}
                      title={`${rowSymbol} / ${columnSymbol} · ${cell?.sample_size ?? 0} daily returns`}
                      style={{ background: matrixCellBackground(value, maxAbs, mode) }}
                    >
                      <strong>{formatMatrixValue(value, mode)}</strong>
                      <small>{cell?.sample_size ?? 0}d</small>
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </article>
  );
}

function DocumentationView() {
  const documents = {
    alpharank: {
      label: "Guide AlphaRank",
      title: "Architecture, données et méthodes AlphaRank",
      description:
        "Le parcours complet d'une donnée jusqu'au portefeuille, les deux algorithmes, les contrôles anti-fuite et l'organisation du dépôt.",
      content: alpharankRepositoryGuideMarkdown,
    },
    portfolio: {
      label: "Méthodologie Portfolio",
      title: "Calcul des performances et décomposition locale / FX",
      description:
        "Les formules utilisées par le dashboard pour les achats, ventes, dividendes, frais, réinvestissements et effets de change.",
      content: performanceMethodologyMarkdown,
    },
  } as const;
  const [document, setDocument] = useState<keyof typeof documents>("alpharank");
  const activeDocument = documents[document];

  return (
    <section className="docs-view">
      <div className="docs-header">
        <div className="docs-header-top">
          <span className="panel-kicker">Documentation</span>
          <div className="docs-switcher" role="tablist" aria-label="Documentation">
            {Object.entries(documents).map(([key, item]) => (
              <button
                key={key}
                type="button"
                role="tab"
                aria-selected={document === key}
                className={document === key ? "is-active" : ""}
                onClick={() => setDocument(key as keyof typeof documents)}
              >
                {item.label}
              </button>
            ))}
          </div>
        </div>
        <h2>{activeDocument.title}</h2>
        <p>{activeDocument.description}</p>
      </div>
      <article className="docs-markdown">
        <ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>
          {activeDocument.content}
        </ReactMarkdown>
      </article>
    </section>
  );
}

const PURCHASE_VIEW_HASH = "#avant-achat";

function AlphaResearchView() {
  const reports = {
    purchase: {
      title: "Avant achat",
      description:
        "Simulez le panier et examinez chaque titre. Les positions du fichier privé restent dans cet onglet.",
      href: "/research/avant_achat.html",
    },
    performance: {
      title: "Rapport de backtest complet",
      description:
        "33 KPI filtrables dans le temps, toutes les stratégies, model cards par année de départ et chaque portefeuille historique.",
      href: "/research/backtest_performance_report.html",
    },
    methodology: {
      title: "Étude causale v2 auditée",
      description:
        "KPI complets, positions à chaque mois, journal économique, qualité du modèle, fins de cotation et rapprochement v1/v2.",
      href: "/research/methodology_v2_study.html",
    },
    attribution: {
      title: "Attribution du backtest Legacy",
      description:
        "Contribution de chaque ticker et de chaque mois, avec audit de l'impact du preprocessing.",
      href: "/research/legacy-attribution/index.html",
    },
    center: {
      title: "Centre de recherche central",
      description:
        "Legacy EMA, boosting, SHAP, risque, production et historique du backtest.",
      href: "/research/alpharank_research_center.html",
    },
    comparison: {
      title: "Comparaison Legacy, Boosting et SPY",
      description:
        "Top 5, 10, 15 et 20, univers SEC comparable, performances annuelles et tests de robustesse.",
      href: "/research/strategy_comparison.html",
    },
  } as const;
  const [report, setReport] = useState<keyof typeof reports>(() =>
    window.location.hash === PURCHASE_VIEW_HASH ? "purchase" : "performance",
  );
  const activeReport = reports[report];

  useEffect(() => {
    if (report === "purchase") {
      document.getElementById("avant-achat")?.scrollIntoView({ block: "start" });
    } else if (window.location.hash === PURCHASE_VIEW_HASH) {
      window.history.replaceState(null, "", window.location.pathname + window.location.search);
    }
  }, [report]);

  return (
    <section className="research-view" id={report === "purchase" ? "avant-achat" : undefined}>
      <div className="research-toolbar">
        <div>
          <span className="panel-kicker">AlphaRank research</span>
          <h2>{activeReport.title}</h2>
          <p>{activeReport.description}</p>
        </div>
        <div className="research-actions">
          <div className="research-switcher" role="tablist" aria-label="Rapport AlphaRank">
            <button
              type="button"
              role="tab"
              aria-selected={report === "performance"}
              className={report === "performance" ? "is-active" : ""}
              onClick={() => setReport("performance")}
            >
              Backtest complet
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={report === "purchase"}
              className={report === "purchase" ? "is-active" : ""}
              onClick={() => setReport("purchase")}
            >
              Avant achat
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={report === "methodology"}
              className={report === "methodology" ? "is-active" : ""}
              onClick={() => setReport("methodology")}
            >
              Étude causale v2
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={report === "attribution"}
              className={report === "attribution" ? "is-active" : ""}
              onClick={() => setReport("attribution")}
            >
              Attribution Legacy
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={report === "center"}
              className={report === "center" ? "is-active" : ""}
              onClick={() => setReport("center")}
            >
              Centre central
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={report === "comparison"}
              className={report === "comparison" ? "is-active" : ""}
              onClick={() => setReport("comparison")}
            >
              Comparaison stratégies
            </button>
          </div>
          <a
            className="button research-open-link"
            href={activeReport.href}
            target="_blank"
            rel="noreferrer"
          >
            {report === "purchase" ? "Plein écran" : "Ouvrir en plein écran"}
          </a>
        </div>
      </div>
      <iframe
        className="research-frame"
        src={activeReport.href}
        title={activeReport.title}
      />
    </section>
  );
}

type LifeHubSidebarProps = {
  account: Account;
  activeAreaId: LifeAreaId;
  financeView: AppView;
  focusAccountNote: string;
  onFinanceViewChange: (view: AppView) => void;
  onLifeAreaChange: (areaId: LifeAreaId) => void;
};

function LifeHubSidebar(props: LifeHubSidebarProps) {
  const {
    account,
    activeAreaId,
    financeView,
    focusAccountNote,
    onFinanceViewChange,
    onLifeAreaChange,
  } = props;

  return (
    <aside className="workspace-sidebar">
      <section className="sidebar-brand life-hub-brand">
        <span className="sidebar-kicker">Florian Hub</span>
        <h2>Centre de vie</h2>
        <p>Un seul point d'entrée, des espaces séparés.</p>
      </section>

      <nav className="life-area-nav" aria-label="Espaces de vie">
        <span className="sidebar-section-label">Espaces</span>
        {LIFE_AREAS.map((area) => (
          <button
            key={area.id}
            type="button"
            className={`life-area-tab ${activeAreaId === area.id ? "is-active" : ""}`}
            aria-current={activeAreaId === area.id ? "page" : undefined}
            onClick={() => onLifeAreaChange(area.id)}
          >
            <span className="life-area-monogram" aria-hidden="true">{area.shortLabel}</span>
            <span className="life-area-copy">
              <strong>{area.label}</strong>
              <small>{area.status === "active" ? "Ouvert" : "À construire"}</small>
            </span>
          </button>
        ))}
      </nav>

      {activeAreaId === "finance" ? (
        <>
          <nav className="sidebar-nav finance-nav" aria-label="Vues Finance">
            <span className="sidebar-section-label">Finance</span>
            <button
              type="button"
              className={`sidebar-tab ${financeView === "dashboard" ? "is-active" : ""}`}
              onClick={() => onFinanceViewChange("dashboard")}
            >
              Dashboard
            </button>
            <button
              type="button"
              className={`sidebar-tab ${financeView === "focus" ? "is-active" : ""}`}
              onClick={() => onFinanceViewChange("focus")}
            >
              Today Focus
            </button>
            <button
              type="button"
              className={`sidebar-tab ${financeView === "risk" ? "is-active" : ""}`}
              onClick={() => onFinanceViewChange("risk")}
            >
              Risk
            </button>
            <button
              type="button"
              className={`sidebar-tab ${financeView === "correlation" ? "is-active" : ""}`}
              onClick={() => onFinanceViewChange("correlation")}
            >
              Correlation
            </button>
            <button
              type="button"
              className={`sidebar-tab ${financeView === "docs" ? "is-active" : ""}`}
              onClick={() => onFinanceViewChange("docs")}
            >
              Documentation
            </button>
            <button
              type="button"
              className={`sidebar-tab ${financeView === "research" ? "is-active" : ""}`}
              onClick={() => onFinanceViewChange("research")}
            >
              Alpha research
            </button>
          </nav>

          <article className="sidebar-card">
            <span className="metric-label">Focus account</span>
            <strong>{account}</strong>
            <small>{focusAccountNote}</small>
          </article>
        </>
      ) : (
        <article className="sidebar-card life-area-context">
          <span className="metric-label">État de l'espace</span>
          <strong>Base prête</strong>
          <small>Les futures données resteront séparées de Finance.</small>
        </article>
      )}
    </aside>
  );
}

type LifeAreaPlaceholderProps = {
  area: LifeAreaDefinition;
  nextThemeLabel: string;
  onToggleTheme: () => void;
};

function LifeAreaPlaceholder(props: LifeAreaPlaceholderProps) {
  const { area, nextThemeLabel, onToggleTheme } = props;

  return (
    <>
      <header className="page-header life-area-header">
        <div className="page-header-copy">
          <span className="page-kicker">{area.eyebrow}</span>
          <h1>{area.label}</h1>
          <p>{area.description}</p>
        </div>
        <div className="page-header-meta">
          <button
            type="button"
            className="button theme-toggle"
            aria-label={`Switch to ${nextThemeLabel.toLowerCase()}`}
            onClick={onToggleTheme}
          >
            {nextThemeLabel}
          </button>
          <span className="panel-badge">À construire</span>
        </div>
      </header>

      <section className="panel life-area-placeholder">
        <div className="life-area-placeholder-copy">
          <span className="panel-kicker">Espace préparé</span>
          <h2>La place est prête, les données ne sont pas encore connectées.</h2>
          <p>
            Cet écran reste volontairement vide pour ne rien inventer. Un prochain agent peut construire
            cet espace sans déplacer ni modifier les fonctions de Finance.
          </p>
        </div>
        <div className="life-area-readiness" aria-label="État de préparation">
          <article>
            <span className="metric-label">Navigation</span>
            <strong>Prête</strong>
            <small>L'espace est enregistré dans le shell central.</small>
          </article>
          <article>
            <span className="metric-label">Données</span>
            <strong>Non connectées</strong>
            <small>Aucune donnée personnelle fictive ou partagée avec Finance.</small>
          </article>
          <article>
            <span className="metric-label">Mode d'emploi</span>
            <strong>LIFE_HUB_AGENT_GUIDE.md</strong>
            <small>Architecture, permissions et contrôles avant livraison.</small>
          </article>
        </div>
      </section>
    </>
  );
}

function AdditionalLifeArea(props: LifeAreaPlaceholderProps) {
  const { area } = props;

  switch (area.id) {
    default:
      return <LifeAreaPlaceholder {...props} />;
  }
}

export default function App() {
  const [activeAreaId, setActiveAreaId] = useState<LifeAreaId>(DEFAULT_LIFE_AREA_ID);
  const [view, setView] = useState<AppView>(() =>
    window.location.hash === PURCHASE_VIEW_HASH ? "research" : "dashboard",
  );
  const [themeMode, setThemeMode] = useState<"light" | "dark">(() => {
    if (typeof window === "undefined") {
      return "dark";
    }
    const stored = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (stored === "light" || stored === "dark") {
      return stored;
    }
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  });
  const [account, setAccount] = useState<Account>("CTO");
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [focusDate, setFocusDate] = useState(formatDateInput(new Date()));
  const [benchmarkEnabled, setBenchmarkEnabled] = useState(true);
  const [benchmarkSymbol, setBenchmarkSymbol] = useState(DEFAULT_BENCHMARK_SYMBOL);
  const [correlationReturnMode, setCorrelationReturnMode] = useState<"raw" | "excess">("raw");
  const [includeSymbolsRaw, setIncludeSymbolsRaw] = useState("");
  const [excludeSymbolsRaw, setExcludeSymbolsRaw] = useState("");
  const [dashboardLoading, setDashboardLoading] = useState(false);
  const [benchmarkLoading, setBenchmarkLoading] = useState(false);
  const [focusLoading, setFocusLoading] = useState(false);
  const [riskLoading, setRiskLoading] = useState(false);
  const [correlationLoading, setCorrelationLoading] = useState(false);
  const [boundsLoading, setBoundsLoading] = useState(false);
  const [activeCompositionDate, setActiveCompositionDate] = useState<string | null>(null);
  const [dashboardError, setDashboardError] = useState<string | null>(null);
  const [benchmarkError, setBenchmarkError] = useState<string | null>(null);
  const [focusError, setFocusError] = useState<string | null>(null);
  const [riskError, setRiskError] = useState<string | null>(null);
  const [correlationError, setCorrelationError] = useState<string | null>(null);

  const [series, setSeries] = useState<PortfolioSeriesResponse | null>(null);
  const [benchmarkSeries, setBenchmarkSeries] = useState<BenchmarkSeriesResponse | null>(null);
  const [metrics, setMetrics] = useState<MetricsResponse | null>(null);
  const [benchmarkMetrics, setBenchmarkMetrics] = useState<MetricsResponse | null>(null);
  const [currencyImpact, setCurrencyImpact] = useState<CurrencyImpactResponse | null>(null);
  const [windowImpact, setWindowImpact] = useState<WindowImpactResponse | null>(null);
  const [holdings, setHoldings] = useState<HoldingsResponse | null>(null);
  const [changes, setChanges] = useState<PortfolioChangesResponse | null>(null);
  const [composition, setComposition] = useState<PortfolioCompositionResponse | null>(null);
  const [activity, setActivity] = useState<PortfolioActivityResponse | null>(null);
  const [focusToday, setFocusToday] = useState<FocusTodayResponse | null>(null);
  const [riskProfile, setRiskProfile] = useState<RiskProfileResponse | null>(null);
  const [correlationProfile, setCorrelationProfile] = useState<CorrelationResponse | null>(null);
  const [summary, setSummary] = useState<PortfolioSummaryResponse | null>(null);
  const [freshness, setFreshness] = useState<FreshnessResponse | null>(null);
  const [methodologyIdentity, setMethodologyIdentity] = useState<MethodologyIdentityResponse | null>(null);

  const includeSymbols = useMemo(() => asInputSymbols(includeSymbolsRaw), [includeSymbolsRaw]);
  const excludeSymbols = useMemo(() => asInputSymbols(excludeSymbolsRaw), [excludeSymbolsRaw]);

  useEffect(() => {
    const isDark = themeMode === "dark";
    document.documentElement.classList.toggle("dark", isDark);
    document.body.classList.toggle("dark", isDark);
    window.localStorage.setItem(THEME_STORAGE_KEY, themeMode);
  }, [themeMode]);

  useEffect(() => {
    let canceled = false;

    async function loadBounds(): Promise<void> {
      try {
        setBoundsLoading(true);
        const [bounds, summaryResponse, freshnessResponse, methodologyResponse] = await Promise.all([
          fetchPortfolioBounds(account),
          fetchPortfolioSummary(account),
          fetchPortfolioFreshness(account),
          fetchMethodologyIdentity(),
        ]);
        if (canceled) return;
        const nextWindow = buildDefaultWindow(bounds.start);
        setStart(nextWindow.start);
        setEnd(nextWindow.end);
        setSummary(summaryResponse);
        setFreshness(freshnessResponse);
        setMethodologyIdentity(methodologyResponse);
      } catch (err) {
        if (!canceled) {
          setDashboardError(err instanceof Error ? err.message : "Unable to load account bounds");
          setStart("");
          setEnd("");
          setSummary(null);
          setFreshness(null);
          setMethodologyIdentity(null);
        }
      } finally {
        if (!canceled) {
          setBoundsLoading(false);
        }
      }
    }

    setDashboardError(null);
    setBenchmarkError(null);
    setFocusError(null);
    setRiskError(null);
    setCorrelationError(null);
    setStart("");
    setEnd("");
    setSummary(null);
    setFreshness(null);
    setMethodologyIdentity(null);
    setSeries(null);
    setBenchmarkSeries(null);
    setMetrics(null);
    setBenchmarkMetrics(null);
    setCurrencyImpact(null);
    setWindowImpact(null);
    setHoldings(null);
    setChanges(null);
    setComposition(null);
    setActivity(null);
    setFocusToday(null);
    setRiskProfile(null);
    setCorrelationProfile(null);
    void loadBounds();

    return () => {
      canceled = true;
    };
  }, [account]);

  useEffect(() => {
    let canceled = false;

    async function load(): Promise<void> {
      if (!start || !end) return;

      if (view !== "dashboard") return;

      try {
        setDashboardLoading(true);
        setDashboardError(null);
        const tasks = [
          {
            label: "series",
            run: fetchPortfolioSeries({
              account,
              start,
              end,
              includeSymbols,
              excludeSymbols,
            }).then((value) => {
              if (!canceled) setSeries(value);
            }),
          },
          {
            label: "metrics",
            run: fetchPortfolioMetrics({
              account,
              start,
              end,
              benchmark: false,
              includeSymbols,
              excludeSymbols,
            }).then((value) => {
              if (!canceled) setMetrics(value);
            }),
          },
          {
            label: "currency impact",
            run: fetchCurrencyImpact({
              account,
              start,
              end,
              baseCurrency: "EUR",
              includeSymbols,
              excludeSymbols,
            }).then((value) => {
              if (!canceled) setCurrencyImpact(value);
            }),
          },
          {
            label: "window impact",
            run: fetchWindowImpact({
              account,
              start,
              end,
              baseCurrency: "EUR",
              includeSymbols,
              excludeSymbols,
            }).then((value) => {
              if (!canceled) setWindowImpact(value);
            }),
          },
          {
            label: "holdings",
            run: fetchHoldings({
              account,
              date: end,
              includeSymbols,
              excludeSymbols,
            }).then((value) => {
              if (!canceled) setHoldings(value);
            }),
          },
          {
            label: "changes",
            run: fetchPortfolioChanges({
              account,
              start,
              end,
              includeSymbols,
              excludeSymbols,
            }).then((value) => {
              if (!canceled) setChanges(value);
            }),
          },
          {
            label: "composition",
            run: fetchPortfolioComposition({
              account,
              start,
              end,
              includeSymbols,
              excludeSymbols,
            }).then((value) => {
              if (!canceled) setComposition(value);
            }),
          },
          {
            label: "activity",
            run: fetchPortfolioActivity({
              account,
              start,
              end,
              includeSymbols,
              excludeSymbols,
            }).then((value) => {
              if (!canceled) setActivity(value);
            }),
          },
        ];

        const results = await Promise.allSettled(tasks.map((task) => task.run));
        if (canceled) return;

        const failed = results.flatMap((result, index) =>
          result.status === "rejected" ? [tasks[index].label] : []
        );

        if (failed.length === tasks.length) {
          throw new Error("Dashboard data unavailable");
        }

        if (failed.length > 0) {
          setDashboardError(`Some widgets failed: ${failed.join(", ")}`);
        }
      } catch (err) {
        if (!canceled) {
          setDashboardError(err instanceof Error ? err.message : "Unexpected error while loading dashboard data");
        }
      } finally {
        if (!canceled) {
          setDashboardLoading(false);
        }
      }
    }

    void load();
    return () => {
      canceled = true;
    };
  }, [view, account, start, end, includeSymbols, excludeSymbols]);

  useEffect(() => {
    let canceled = false;

    async function loadBenchmark(): Promise<void> {
      if (view !== "dashboard" || !start || !end) return;
      if (!benchmarkEnabled) {
        setBenchmarkSeries(null);
        setBenchmarkMetrics(null);
        setBenchmarkError(null);
        return;
      }

      try {
        setBenchmarkLoading(true);
        setBenchmarkError(null);
        setBenchmarkSeries(null);
        setBenchmarkMetrics(null);
        const [seriesResponse, metricsResponse] = await Promise.all([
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
        if (canceled) return;
        setBenchmarkSeries(seriesResponse);
        setBenchmarkMetrics(metricsResponse);
      } catch (err) {
        if (!canceled) {
          setBenchmarkError(err instanceof Error ? err.message : "Unexpected error while loading benchmark data");
          setBenchmarkSeries(null);
          setBenchmarkMetrics(null);
        }
      } finally {
        if (!canceled) {
          setBenchmarkLoading(false);
        }
      }
    }

    void loadBenchmark();
    return () => {
      canceled = true;
    };
  }, [view, account, start, end, benchmarkEnabled, benchmarkSymbol, includeSymbols, excludeSymbols]);

  useEffect(() => {
    let canceled = false;

    async function loadFocus(): Promise<void> {
      if (view !== "focus") return;

      try {
        setFocusLoading(true);
        setFocusError(null);
        const todayFocus = await fetchFocusToday({
          account,
          date: focusDate,
          benchmarkSymbol,
          baseCurrency: "EUR",
          includeSymbols,
          excludeSymbols,
        });
        if (canceled) return;
        setFocusToday(todayFocus);
      } catch (err) {
        if (!canceled) {
          setFocusError(err instanceof Error ? err.message : "Unexpected error while loading today focus");
        }
      } finally {
        if (!canceled) {
          setFocusLoading(false);
        }
      }
    }

    void loadFocus();
    return () => {
      canceled = true;
    };
  }, [view, account, focusDate, benchmarkSymbol, includeSymbols, excludeSymbols]);

  useEffect(() => {
    let canceled = false;

    async function loadRisk(): Promise<void> {
      if (view !== "risk" || !start || !end) return;

      try {
        setRiskLoading(true);
        setRiskError(null);
        const profile = await fetchRiskProfile({
          account,
          start,
          end,
          benchmarkSymbol,
          bins: 24,
          includeSymbols,
          excludeSymbols,
        });
        if (canceled) return;
        setRiskProfile(profile);
      } catch (err) {
        if (!canceled) {
          setRiskError(err instanceof Error ? err.message : "Unexpected error while loading risk profile");
          setRiskProfile(null);
        }
      } finally {
        if (!canceled) {
          setRiskLoading(false);
        }
      }
    }

    void loadRisk();
    return () => {
      canceled = true;
    };
  }, [view, account, start, end, benchmarkSymbol, includeSymbols, excludeSymbols]);

  useEffect(() => {
    let canceled = false;

    async function loadCorrelation(): Promise<void> {
      if (view !== "correlation" || !start || !end) return;

      try {
        setCorrelationLoading(true);
        setCorrelationError(null);
        const profile = await fetchCorrelation({
          account,
          start,
          end,
          benchmarkSymbol,
          returnMode: correlationReturnMode,
          includeSymbols,
          excludeSymbols,
        });
        if (canceled) return;
        setCorrelationProfile(profile);
      } catch (err) {
        if (!canceled) {
          setCorrelationError(err instanceof Error ? err.message : "Unexpected error while loading correlation profile");
          setCorrelationProfile(null);
        }
      } finally {
        if (!canceled) {
          setCorrelationLoading(false);
        }
      }
    }

    void loadCorrelation();
    return () => {
      canceled = true;
    };
  }, [view, account, start, end, benchmarkSymbol, correlationReturnMode, includeSymbols, excludeSymbols]);

  const cumulativePortfolio = useMemo(
    () => buildCompoundedSeries(series?.rows ?? []),
    [series]
  );
  const cumulativeBenchmark = useMemo(
    () => buildCompoundedSeries(benchmarkSeries?.rows ?? []),
    [benchmarkSeries]
  );
  const compositionChanges = useMemo(
    () => buildCompositionChangeDataset(composition?.rows ?? [], activity?.rows ?? []),
    [composition, activity]
  );

  useEffect(() => {
    if (compositionChanges.dates.length === 0) {
      setActiveCompositionDate(null);
      return;
    }
    setActiveCompositionDate((current) =>
      current && compositionChanges.dates.includes(current)
        ? current
        : compositionChanges.dates[compositionChanges.dates.length - 1]
    );
  }, [compositionChanges]);
  const dashboardStatusError = dashboardError;
  const benchmarkStatusError = benchmarkError;
  const focusStatusError = focusError;
  const riskStatusError = riskError;
  const correlationStatusError = correlationError;
  const loading =
    view === "dashboard"
      ? (dashboardLoading || benchmarkLoading)
      : view === "risk"
        ? riskLoading
        : view === "correlation"
          ? correlationLoading
          : focusLoading;
  const error =
    view === "dashboard"
      ? dashboardStatusError
      : view === "risk"
        ? riskStatusError
        : view === "correlation"
          ? correlationStatusError
          : focusStatusError;

  const cumulativeReturn = metrics?.twr ?? 0;
  const benchmarkCumulativeReturn = benchmarkMetrics?.twr ?? 0;
  const cumulativeGap = cumulativeReturn - benchmarkCumulativeReturn;
  const dashboardFxImpact = currencyImpact?.total_fx_impact_return ?? 0;
  const twrGap = (metrics?.twr ?? 0) - (benchmarkMetrics?.twr ?? 0);
  const drawdownGap = (metrics?.max_drawdown ?? 0) - (benchmarkMetrics?.max_drawdown ?? 0);
  const sharpeGap = (metrics?.sharpe ?? 0) - (benchmarkMetrics?.sharpe ?? 0);
  const openedPositions = (changes?.rows ?? []).filter((row) => row.status === "OPENED");
  const closedPositions = (changes?.rows ?? []).filter((row) => row.status === "CLOSED");
  const resizedPositions = (changes?.rows ?? []).filter((row) => row.status === "INCREASED" || row.status === "DECREASED");
  const cashMix = nativeBreakdown(summary?.cash_rows ?? []);
  const positionsMix = nativeBreakdown(summary?.positions_rows ?? []);
  const windowImpactRows = windowImpact?.rows ?? [];
  const focusRows = focusToday?.rows ?? [];
  const focusCurrencyRows = focusToday?.currency_rows ?? [];
  const focusSeries = focusToday?.series ?? [];
  const focusBenchmarkLocalReturn = focusToday?.benchmark_local_return ?? 0;
  const focusLocalGap = (focusToday?.local_return ?? 0) - focusBenchmarkLocalReturn;
  const activeCompositionSnapshot = activeCompositionDate ? (compositionChanges.snapshotsByDate[activeCompositionDate] ?? []) : [];
  const activeCompositionLabel = activeCompositionDate ? formatLongDate(activeCompositionDate) : "...";
  const todayInput = formatDateInput(new Date());
  const focusSelectedDate = focusToday?.focus_date ?? focusDate;
  const focusReplayMode = focusSelectedDate < todayInput;
  const dashboardBaselineNote = start
    ? `Daily series is close-to-close. ${formatLongDate(start)} is the baseline close, so the line starts at 0.00% on that date.`
    : "Daily series is close-to-close.";
  const focusImpactRows = useMemo(
    () => [...focusRows].sort((a, b) => Math.abs(b.contribution_pct) - Math.abs(a.contribution_pct)),
    [focusRows]
  );
  const focusWaterfall = useMemo(() => {
    const localRows = focusImpactRows.filter((row) => Math.abs(row.local_pnl) >= 0.01);
    return [
      ...localRows.map((row) => ({
        label: row.symbol,
        delta: ((focusToday?.previous_value ?? 0) > 0 ? row.local_pnl / (focusToday?.previous_value ?? 1) : 0) * 100,
        displayValue: signedPct((focusToday?.previous_value ?? 0) > 0 ? row.local_pnl / (focusToday?.previous_value ?? 1) : 0),
        localReturnLabel: signedPct(row.local_return_pct),
        pnlLabel: `${signedNum(row.local_pnl)} EUR`,
      })),
      {
        label: "Local subtotal",
        delta: (focusToday?.local_return ?? 0) * 100,
        displayValue: signedPct(focusToday?.local_return ?? 0),
        localReturnLabel: signedPct(focusToday?.local_return ?? 0),
        pnlLabel: `${signedNum(focusToday?.local_pnl ?? 0)} EUR`,
        isTotal: true,
      },
      {
        label: "FX translation",
        delta: (focusToday?.fx_impact_return ?? 0) * 100,
        displayValue: signedPct(focusToday?.fx_impact_return ?? 0),
        pnlLabel: `${signedNum(focusToday?.fx_pnl ?? 0)} EUR`,
      },
      {
        label: "EUR total",
        delta: (focusToday?.portfolio_return ?? 0) * 100,
        displayValue: signedPct(focusToday?.portfolio_return ?? 0),
        pnlLabel: `${signedNum(focusToday?.portfolio_pnl ?? 0)} EUR`,
        isTotal: true,
      },
    ];
  }, [focusImpactRows, focusToday]);
  const dashboardWaterfall = useMemo(() => {
    const localRows = windowImpactRows.filter((row) => Math.abs(row.local_pnl_base) >= 0.01);
    return [
      ...localRows.map((row) => ({
        label: row.symbol,
        delta: row.local_contribution_pct * 100,
        displayValue: signedPct(row.local_contribution_pct),
        localReturnLabel: signedPct(row.local_return_pct),
        pnlLabel: `${signedNum(row.local_pnl_base)} EUR`,
      })),
      {
        label: "Local subtotal",
        delta: (windowImpact?.total_local_return ?? 0) * 100,
        displayValue: signedPct(windowImpact?.total_local_return ?? 0),
        localReturnLabel: signedPct(windowImpact?.total_local_return ?? 0),
        pnlLabel: `${signedNum(windowImpact?.total_local_pnl_base ?? 0)} EUR`,
        isTotal: true,
      },
      {
        label: "FX translation",
        delta: (currencyImpact?.total_fx_impact_return ?? 0) * 100,
        displayValue: signedPct(currencyImpact?.total_fx_impact_return ?? 0),
        pnlLabel: `${signedNum(currencyImpact?.total_fx_pnl_base ?? 0)} EUR`,
      },
      {
        label: "EUR total",
        delta: (currencyImpact?.total_return ?? 0) * 100,
        displayValue: signedPct(currencyImpact?.total_return ?? 0),
        pnlLabel: `${signedNum(currencyImpact?.total_pnl_base ?? 0)} EUR`,
        isTotal: true,
      },
    ];
  }, [currencyImpact, windowImpact, windowImpactRows]);
  const focusTopMover = focusImpactRows[0] ?? null;
  const focusWorstMover = [...focusRows].sort((a, b) => a.contribution_pct - b.contribution_pct)[0] ?? null;
  const focusOpenMarkers = [
    focusToday?.premarket_open
      ? {
          value: focusToday.premarket_open,
          label: `Pre-market ${formatParisTime(focusToday.premarket_open)} Paris`,
          color: themeColor.warning,
          dash: "dot" as const,
          y: 0.92,
        }
      : null,
    focusToday?.market_open
      ? {
          value: focusToday.market_open,
          label: `Cash open ${formatParisTime(focusToday.market_open)} Paris`,
          color: themeColor.textPrimary,
          dash: "dash" as const,
          y: 0.78,
        }
      : null,
    focusToday?.market_close
      ? {
          value: focusToday.market_close,
          label: `Cash close ${formatParisTime(focusToday.market_close)} Paris`,
          color: themeColor.textSecondary,
          dash: "dot" as const,
          y: 0.64,
        }
      : null,
  ].filter(Boolean) as Array<{ value: string; label: string; color: string; dash: "dot" | "dash"; y: number }>;
  const activeArea = getLifeArea(activeAreaId);
  const pageTitle = "Finance";
  const pageSubtitle = "Portfolio monitoring · Florian Bouttier";
  const focusAccountNote = benchmarkEnabled ? `Benchmark ${benchmarkSymbol}` : "Benchmark off";
  const pageKicker =
    view === "dashboard"
      ? "Dashboard"
      : view === "focus"
        ? "Today focus"
        : view === "risk"
          ? "Risk"
          : view === "correlation"
            ? "Correlation"
            : view === "research"
              ? "Alpha research"
              : "Documentation";
  const nextThemeLabel = themeMode === "dark" ? "Light mode" : "Dark mode";
  const pageWindowLabel =
    view === "focus"
      ? `Focus ${focusSelectedDate}`
      : view === "dashboard" || view === "risk" || view === "correlation"
        ? `${start || "..."} -> ${end || "..."}`
        : null;
  const riskPortfolioTail95 = tailMetric(riskProfile?.portfolio, 0.95);
  const riskBenchmarkTail95 = tailMetric(riskProfile?.benchmark_stats, 0.95);
  const riskPortfolioTail99 = tailMetric(riskProfile?.portfolio, 0.99);
  const riskBenchmarkTail99 = tailMetric(riskProfile?.benchmark_stats, 0.99);
  const correlationVolatilityGap = (correlationProfile?.portfolio_volatility ?? 0) - (correlationProfile?.benchmark_volatility ?? 0);
  const correlationModeIsExcess = correlationReturnMode === "excess";
  const correlationMatrixTitle = correlationModeIsExcess ? "Excess correlation matrix" : "Correlation matrix";
  const correlationCovarianceTitle = correlationModeIsExcess ? "Excess covariance matrix" : "Covariance matrix";
  const correlationReturnLabel = correlationModeIsExcess ? `daily stock return - ${benchmarkSymbol}` : "daily stock return";
  const correlationStatsTitle = correlationModeIsExcess
    ? `Daily excess return statistics vs ${benchmarkSymbol}`
    : "Daily return statistics by selected stock";

  if (activeAreaId !== "finance") {
    return (
      <div className="app-shell bg-background text-text-primary">
        <main className="page">
          <div className="workspace-layout">
            <LifeHubSidebar
              account={account}
              activeAreaId={activeAreaId}
              financeView={view}
              focusAccountNote={focusAccountNote}
              onFinanceViewChange={setView}
              onLifeAreaChange={setActiveAreaId}
            />
            <div className="workspace-main">
              <AdditionalLifeArea
                area={activeArea}
                nextThemeLabel={nextThemeLabel}
                onToggleTheme={() => setThemeMode((current) => (current === "dark" ? "light" : "dark"))}
              />
            </div>
          </div>
        </main>
      </div>
    );
  }

  return (
    <div className="app-shell bg-background text-text-primary">
      <main className="page">
        <div className="workspace-layout">
          <LifeHubSidebar
            account={account}
            activeAreaId={activeAreaId}
            financeView={view}
            focusAccountNote={focusAccountNote}
            onFinanceViewChange={setView}
            onLifeAreaChange={setActiveAreaId}
          />

          <div className="workspace-main">
            <header className="page-header">
              <div className="page-header-copy">
                <span className="page-kicker">{pageKicker}</span>
                <h1>{pageTitle}</h1>
                <p>{pageSubtitle}</p>
              </div>
              <div className="page-header-meta">
                <button
                  type="button"
                  className="button theme-toggle"
                  aria-label={`Switch to ${nextThemeLabel.toLowerCase()}`}
                  onClick={() => setThemeMode((current) => (current === "dark" ? "light" : "dark"))}
                >
                  {nextThemeLabel}
                </button>
                <span className="panel-badge">Account {account}</span>
                {pageWindowLabel ? <span className="panel-badge">{pageWindowLabel}</span> : null}
                <span className="panel-badge">{benchmarkEnabled ? `${benchmarkSymbol} on` : "Benchmark off"}</span>
              </div>
            </header>

            {view === "dashboard" ? (
            <section className="return-strip">
                <div className="hero-kpi">
                  <span>Portfolio local return</span>
                  <strong>{signedPct(cumulativeReturn)}</strong>
                  <small>{account} · local return · FX excluded</small>
                </div>
                <div className="hero-kpi">
                  <span>{benchmarkSymbol} local return</span>
                  <strong>{signedPct(benchmarkCumulativeReturn)}</strong>
                  <small>same timing · benchmark local currency</small>
                </div>
                <div className={`hero-kpi ${deltaClass(cumulativeGap)}`}>
                  <span>Excess vs benchmark</span>
                  <strong>{signedPct(cumulativeGap)}</strong>
                  <small>portfolio - benchmark · FX excluded</small>
                </div>
                <div className={`hero-kpi ${deltaClass(dashboardFxImpact)}`}>
                  <span>FX translation</span>
                  <strong>{signedPct(dashboardFxImpact)}</strong>
                  <small>{signedNum(currencyImpact?.total_fx_pnl_base ?? 0)} EUR on selected period</small>
                </div>
            </section>
            ) : null}

            {methodologyIdentity ? (
            <section className={`methodology-banner methodology-${methodologyIdentity.status}`}>
              <div>
                <span className="panel-kicker">Methodology</span>
                <strong>{methodologyIdentity.methodology_version}</strong>
              </div>
              <span>Vintage: {methodologyIdentity.data_vintage}</span>
              <span>Commit: {methodologyIdentity.commit.slice(0, 12)}</span>
              <span>Status: {methodologyIdentity.status}</span>
              {methodologyIdentity.warnings.length > 0 ? (
                <small>{methodologyIdentity.warnings.join(" · ")}</small>
              ) : null}
            </section>
            ) : null}

            {view !== "docs" && view !== "research" && freshness ? (
            <section className={`freshness-banner freshness-${freshness.status}`}>
              <div>
                <span className="panel-kicker">Data contract</span>
                <strong>{freshness.status === "final" ? "Final" : "Provisional"}</strong>
              </div>
              <div className="freshness-sources">
                {freshness.sources.map((source) => (
                  <span key={source.source} className={`freshness-source freshness-source-${source.status}`}>
                    {source.source}: {source.observed_through ?? "missing"}
                  </span>
                ))}
              </div>
              {freshness.warnings.length > 0 ? (
                <small>Warnings: {freshness.warnings.join(" · ")}</small>
              ) : null}
            </section>
            ) : null}

            {view !== "docs" && view !== "research" ? (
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
              <article className="balance-card balance-card-accent">
                <span className="metric-label">Book snapshot date</span>
                <strong>{summary?.as_of ?? "..."}</strong>
                <div className="balance-secondary">Positions + cash inventory source</div>
                <small>Live valuation refresh is handled separately from the book snapshot</small>
              </article>
            </section>
            ) : null}

        {view === "docs" ? <DocumentationView /> : null}
        {view === "research" ? <AlphaResearchView /> : null}

        {view === "focus" ? (
        <section className="panel focus-panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Today focus</span>
              <h2>Paris midnight to latest quoted price</h2>
            </div>
            <div className="focus-head-actions">
              <label className="field focus-date-field">
                <span>Focus date</span>
                <input type="date" value={focusDate} max={todayInput} onChange={(e) => setFocusDate(e.target.value)} />
              </label>
              <div className="panel-badge">
                {focusReplayMode ? "replay" : (focusToday?.session ?? "regular")} · {formatParisDateTime(focusToday?.as_of)}
              </div>
            </div>
          </div>

          <div className="focus-timeline-meta">
            <span className="status-pill">Reference {focusSelectedDate} 00:00 Paris</span>
            <span className="status-pill">Paris snapshot {formatParisDateTime(focusToday?.as_of)}</span>
            <span className="status-pill">Stocks use the last known quote at or before midnight, FX uses midnight bars when available</span>
            <span className="status-pill">US pre-market {formatNyTime(focusToday?.premarket_open)} NY · {formatParisTime(focusToday?.premarket_open)} Paris</span>
            <span className="status-pill">US cash open {formatNyTime(focusToday?.market_open)} NY · {formatParisTime(focusToday?.market_open)} Paris</span>
            <span className="status-pill">US cash close {formatNyTime(focusToday?.market_close)} NY · {formatParisTime(focusToday?.market_close)} Paris</span>
          </div>

          <div className="focus-strip">
            <article className="focus-card">
              <span className="metric-label">Portfolio local return</span>
              <strong className={deltaClass(focusToday?.local_return ?? 0)}>{signedPct(focusToday?.local_return ?? 0)}</strong>
              <small>{signedNum(focusToday?.local_pnl ?? 0)} EUR, FX excluded</small>
            </article>
            <article className="focus-card">
              <span className="metric-label">{benchmarkSymbol} local return</span>
              <strong className={deltaClass(focusBenchmarkLocalReturn)}>{signedPct(focusBenchmarkLocalReturn)}</strong>
              <small>{signedNum(focusToday?.benchmark_local_pnl ?? 0)} EUR, benchmark local move</small>
            </article>
            <article className={`focus-card ${deltaClass(focusLocalGap)}`}>
              <span className="metric-label">Local gap</span>
              <strong>{signedPct(focusLocalGap)}</strong>
              <small>portfolio - benchmark, FX excluded</small>
            </article>
            <article className={`focus-card ${deltaClass(focusToday?.portfolio_return ?? 0)}`}>
              <span className="metric-label">EUR total return</span>
              <strong>{signedPct(focusToday?.portfolio_return ?? 0)}</strong>
              <small>{signedNum(focusToday?.portfolio_pnl ?? 0)} EUR after FX</small>
            </article>
            <article className={`focus-card ${deltaClass(focusToday?.fx_pnl ?? 0)}`}>
              <span className="metric-label">FX translation</span>
              <strong>{signedPct(focusToday?.fx_impact_return ?? 0)}</strong>
              <small>{signedNum(focusToday?.fx_pnl ?? 0)} EUR from FX</small>
            </article>
            <article className="focus-card">
              <span className="metric-label">Reference base</span>
              <strong>{money(focusToday?.previous_value ?? 0, "EUR")}</strong>
              <small>invested book at Paris midnight</small>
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
                <h2>Portfolio vs {benchmarkSymbol} in local return through the session</h2>
              </div>
            </div>
            <MultiLineChart
              height={340}
              data={focusSeries.map((row) => ({
                timestamp: row.timestamp,
                portfolio: row.portfolio_return * 100,
                benchmark: row.benchmark_return * 100,
              }))}
              xKey="timestamp"
              lines={[
                { key: "portfolio", name: "Portfolio local", color: themeColor.chart1, strokeWidth: 3 },
                { key: "benchmark", name: `${benchmarkSymbol} local`, color: themeColor.chart6, strokeWidth: 2.5 },
              ]}
              yTickFormatter={(value) => `${value.toFixed(1)}%`}
              xTickFormatter={formatShortTime}
              tooltipFormatter={(key, value) => `${key === "portfolio" ? "Portfolio" : benchmarkSymbol} ${value.toFixed(2)}%`}
              referenceLines={focusOpenMarkers.map((marker) => ({
                x: marker.value,
                label: marker.label,
                color: marker.color,
                dash: marker.dash === "dot" ? "2 4" : "6 4",
              }))}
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
            <WaterfallChart height={380} points={focusWaterfall} yAxisLabel="Contribution to return" />
          </article>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Symbol</th>
                  <th>Ccy</th>
                  <th>Quantity</th>
                  <th>Midnight ref</th>
                  <th>Latest</th>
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
                  <th>Midnight book</th>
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

        {view === "risk" ? (
        <>
        <section className="control-panel">
          <div className="control-grid">
            <label className="field">
              <span>Account</span>
              <select value={account} onChange={(e) => setAccount(e.target.value as Account)}>
                <option value="TOTAL">TOTAL (CTO + PEA)</option>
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
            <span className={`status-pill ${(riskLoading || boundsLoading) ? "is-loading" : ""}`}>
              {(riskLoading || boundsLoading) ? "Refreshing" : riskError ? "Load issue" : "Risk loaded"}
            </span>
            {riskError ? <span className="status-pill is-error">{riskError}</span> : null}
            <span className="status-pill">Daily returns exclude the baseline date</span>
            <span className="status-pill">Normal VaR uses mean and standard deviation</span>
          </div>
        </section>

        <section className="risk-metric-strip">
          <RiskMetricCard
            label="Mean daily return"
            portfolio={riskProfile?.portfolio.mean_return ?? 0}
            benchmark={riskProfile?.benchmark_stats.mean_return ?? 0}
            benchmarkLabel={benchmarkSymbol}
          />
          <RiskMetricCard
            label="Daily standard deviation"
            portfolio={riskProfile?.portfolio.std_dev ?? 0}
            benchmark={riskProfile?.benchmark_stats.std_dev ?? 0}
            benchmarkLabel={benchmarkSymbol}
            lowerIsBetter
          />
          <RiskMetricCard
            label="Normal VaR 95%"
            portfolio={riskPortfolioTail95?.normal_var ?? 0}
            benchmark={riskBenchmarkTail95?.normal_var ?? 0}
            benchmarkLabel={benchmarkSymbol}
            lowerIsBetter
          />
          <RiskMetricCard
            label="Normal TVaR 95%"
            portfolio={riskPortfolioTail95?.normal_tvar ?? 0}
            benchmark={riskBenchmarkTail95?.normal_tvar ?? 0}
            benchmarkLabel={benchmarkSymbol}
            lowerIsBetter
          />
          <RiskMetricCard
            label="Normal VaR 99%"
            portfolio={riskPortfolioTail99?.normal_var ?? 0}
            benchmark={riskBenchmarkTail99?.normal_var ?? 0}
            benchmarkLabel={benchmarkSymbol}
            lowerIsBetter
          />
          <RiskMetricCard
            label="Normal TVaR 99%"
            portfolio={riskPortfolioTail99?.normal_tvar ?? 0}
            benchmark={riskBenchmarkTail99?.normal_tvar ?? 0}
            benchmarkLabel={benchmarkSymbol}
            lowerIsBetter
          />
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Distribution</span>
              <h2>Histogram of daily returns</h2>
            </div>
            <div className="panel-badge">
              {riskProfile?.portfolio.sample_size ?? 0} portfolio days · {riskProfile?.benchmark_stats.sample_size ?? 0} benchmark days
            </div>
          </div>
          <ReturnHistogramChart
            height={420}
            data={riskProfile?.histogram ?? []}
            portfolioLabel={`${account} daily returns`}
            benchmarkLabel={`${benchmarkSymbol} daily returns`}
          />
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Tail risk</span>
              <h2>Normal fit and observed tail losses</h2>
            </div>
            <div className="panel-badge">{riskProfile?.start ?? "..."} to {riskProfile?.end ?? "..."}</div>
          </div>

          <div className="table-wrap">
            <table className="data-table">
              <thead>
                <tr>
                  <th>Series</th>
                  <th>Days</th>
                  <th>Mean</th>
                  <th>Std dev</th>
                  <th>Skewness</th>
                  <th>Normal VaR 95</th>
                  <th>Normal TVaR 95</th>
                  <th>Historical VaR 95</th>
                  <th>Historical TVaR 95</th>
                </tr>
              </thead>
              <tbody>
                {[riskProfile?.portfolio, riskProfile?.benchmark_stats].filter(Boolean).map((row) => {
                  const stats = row as RiskDistributionStats;
                  const tail95 = tailMetric(stats, 0.95);
                  return (
                    <tr key={stats.name}>
                      <td>{stats.name}</td>
                      <td>{stats.sample_size}</td>
                      <td className={deltaClass(stats.mean_return)}>{signedPct(stats.mean_return)}</td>
                      <td>{pct(stats.std_dev)}</td>
                      <td>{num(stats.skewness)}</td>
                      <td>{pct(tail95?.normal_var ?? 0)}</td>
                      <td>{pct(tail95?.normal_tvar ?? 0)}</td>
                      <td>{pct(tail95?.historical_var ?? 0)}</td>
                      <td>{pct(tail95?.historical_tvar ?? 0)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
        </>
        ) : null}

        {view === "correlation" ? (
        <>
        <section className="control-panel">
          <div className="control-grid">
            <label className="field">
              <span>Account</span>
              <select value={account} onChange={(e) => setAccount(e.target.value as Account)}>
                <option value="TOTAL">TOTAL (CTO + PEA)</option>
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

            <label className="field">
              <span>Benchmark symbol</span>
              <input value={benchmarkSymbol} onChange={(e) => setBenchmarkSymbol(e.target.value.toUpperCase())} />
            </label>

            <label className="field toggle-field">
              <span>Return mode</span>
              <button
                type="button"
                className={`toggle-chip ${correlationModeIsExcess ? "is-active" : ""}`}
                onClick={() => setCorrelationReturnMode((current) => (current === "raw" ? "excess" : "raw"))}
              >
                {correlationModeIsExcess ? `Vs ${benchmarkSymbol}` : "Raw"}
              </button>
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
            <span className={`status-pill ${(correlationLoading || boundsLoading) ? "is-loading" : ""}`}>
              {(correlationLoading || boundsLoading) ? "Refreshing" : correlationError ? "Load issue" : "Correlation loaded"}
            </span>
            {correlationError ? <span className="status-pill is-error">{correlationError}</span> : null}
            <span className="status-pill">Symbols are selected from positions present in the window</span>
            <span className="status-pill">
              {correlationModeIsExcess
                ? `Stock matrices use daily close-to-close returns minus ${benchmarkSymbol}`
                : "Stock matrices use daily close-to-close price returns"}
            </span>
          </div>
        </section>

        <section className="return-strip correlation-return-strip">
          <div className="hero-kpi">
            <span>Portfolio volatility</span>
            <strong>{pct(correlationProfile?.portfolio_volatility ?? 0)}</strong>
            <small>Annualized daily volatility on selected period</small>
          </div>
          <div className="hero-kpi">
            <span>{benchmarkSymbol} volatility</span>
            <strong>{pct(correlationProfile?.benchmark_volatility ?? 0)}</strong>
            <small>Same window, benchmark local daily returns</small>
          </div>
          <div className={`hero-kpi ${deltaClass(-correlationVolatilityGap)}`}>
            <span>Volatility gap</span>
            <strong>{signedPct(correlationVolatilityGap)}</strong>
            <small>portfolio - {benchmarkSymbol}</small>
          </div>
          <div className="hero-kpi">
            <span>Matrix universe</span>
            <strong>{correlationProfile?.symbols.length ?? 0}</strong>
            <small>{correlationProfile?.sample_size ?? 0} paired daily observations max</small>
          </div>
        </section>

        <section className="panel correlation-panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Correlation</span>
              <h2>{correlationModeIsExcess ? `Daily stock returns net of ${benchmarkSymbol}` : "Daily stock return matrices"}</h2>
            </div>
            <div className="panel-badge">
              {correlationProfile?.start ?? "..."} to {correlationProfile?.end ?? "..."} · {correlationModeIsExcess ? `vs ${benchmarkSymbol}` : "raw"}
            </div>
          </div>
          <div className="focus-impact-note">
            <span className="status-pill">Selection is based on holdings present at least once in the interval</span>
            <span className="status-pill">
              {correlationModeIsExcess
                ? `Returns are stock daily returns less ${benchmarkSymbol}, not holding-period returns`
                : "Returns are stock price returns across the selected window, not holding-period returns"}
            </span>
            <span className="status-pill">Covariance values are scaled by 10,000 for readability</span>
          </div>

          <MatrixView
            title={correlationMatrixTitle}
            subtitle={`Pairwise ${correlationReturnLabel} correlation`}
            symbols={correlationProfile?.symbols ?? []}
            cells={correlationProfile?.correlation ?? []}
            mode="correlation"
          />

          <MatrixView
            title={correlationCovarianceTitle}
            subtitle={`Pairwise ${correlationReturnLabel} covariance`}
            symbols={correlationProfile?.symbols ?? []}
            cells={correlationProfile?.covariance ?? []}
            mode="covariance"
          />

          <article className="panel panel-inner correlation-section">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Symbol volatility</span>
                <h2>{correlationStatsTitle}</h2>
              </div>
              <button type="button" className="button" onClick={() => downloadCsv(`correlation_${account}_${correlationReturnMode}.csv`, correlationProfile?.symbol_stats ?? [])}>
                Export CSV
              </button>
            </div>

            <div className="table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Symbol</th>
                    <th>Daily returns</th>
                    <th>Mean daily return</th>
                    <th>Daily volatility</th>
                    <th>Annualized volatility</th>
                  </tr>
                </thead>
                <tbody>
                  {(correlationProfile?.symbol_stats ?? []).map((row) => (
                    <tr key={`corr-stat-${row.symbol}`}>
                      <td>{row.symbol}</td>
                      <td>{row.sample_size}</td>
                      <td className={deltaClass(row.mean_return)}>{signedPct(row.mean_return)}</td>
                      <td>{pct(row.daily_volatility)}</td>
                      <td>{pct(row.annualized_volatility)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </article>
        </section>
        </>
        ) : null}

        {view === "dashboard" ? (
        <>
        <section className="control-panel">
          <div className="control-grid">
            <label className="field">
              <span>Account</span>
              <select value={account} onChange={(e) => setAccount(e.target.value as Account)}>
                <option value="TOTAL">TOTAL (CTO + PEA)</option>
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
                {benchmarkEnabled ? "On" : "Off"}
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
            {benchmarkStatusError ? <span className="status-pill is-error">Benchmark issue: {benchmarkStatusError}</span> : null}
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
          <MetricCompareCard label="Time-weighted return" portfolio={metrics?.twr ?? 0} benchmark={benchmarkMetrics?.twr ?? 0} benchmarkLabel={benchmarkSymbol} />
          <MetricCompareCard label="Annualized return" portfolio={metrics?.annualized_return ?? 0} benchmark={benchmarkMetrics?.annualized_return ?? 0} benchmarkLabel={benchmarkSymbol} />
          <MetricCompareCard label="Volatility" portfolio={metrics?.volatility ?? 0} benchmark={benchmarkMetrics?.volatility ?? 0} benchmarkLabel={benchmarkSymbol} />
          <MetricCompareCard label="Max drawdown" portfolio={metrics?.max_drawdown ?? 0} benchmark={benchmarkMetrics?.max_drawdown ?? 0} benchmarkLabel={benchmarkSymbol} />
          <MetricCompareCard label="Sharpe ratio" portfolio={metrics?.sharpe ?? 0} benchmark={benchmarkMetrics?.sharpe ?? 0} benchmarkLabel={benchmarkSymbol} format="num" />
        </section>

        <section className="panel">
            <div className="panel-head">
              <div>
                <span className="panel-kicker">Overview</span>
                <h2>Cumulative local return, daily close-to-close</h2>
              </div>
              <div className="panel-badge">{account} vs {benchmarkSymbol} · {start || "..."} to {end || "..."}</div>
            </div>
          <div className="focus-impact-note">
            <span className="status-pill">{dashboardBaselineNote}</span>
          </div>
          <MultiLineChart
            height={420}
            data={cumulativePortfolio.map((row, index) => ({
              date: row.date,
              portfolio: row.cumulative,
              benchmark: cumulativeBenchmark[index]?.cumulative ?? null,
            }))}
            xKey="date"
            lines={[
              { key: "portfolio", name: `${account} cumulative`, color: themeColor.chart1, strokeWidth: 3 },
              ...(benchmarkEnabled
                ? [{ key: "benchmark", name: `${benchmarkSymbol} cumulative`, color: themeColor.chart6, strokeWidth: 2.5 }]
                : []),
            ]}
            xTickFormatter={formatShortDate}
            yTickFormatter={(value) => `${value.toFixed(1)}%`}
            tooltipFormatter={(_, value) => `${value.toFixed(2)}%`}
          />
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
          <WaterfallChart height={360} points={dashboardWaterfall} yAxisLabel="Contribution to return" />
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Composition</span>
              <h2>Portfolio flow across change dates</h2>
            </div>
            <div className="panel-badge">
              {compositionChanges.dates.length} snapshots · focus {activeCompositionLabel} · {activeCompositionSnapshot.length} lines
            </div>
          </div>
          <CompositionChangeBarChart
            height={470}
            data={compositionChanges.rows}
            keys={compositionChanges.symbols}
            selectedDate={activeCompositionDate}
            dateFormatter={formatShortDate}
            onActiveDateChange={setActiveCompositionDate}
          />
        </section>

        <section className="panel">
          <div className="panel-head">
            <div>
              <span className="panel-kicker">Risk</span>
              <h2>Drawdown overlay</h2>
            </div>
          </div>
          <MultiLineChart
            height={320}
            data={(series?.rows ?? []).map((row, index) => ({
              date: row.date,
              portfolio: row.drawdown * 100,
              benchmark: benchmarkSeries?.rows[index]?.drawdown !== undefined ? benchmarkSeries.rows[index].drawdown * 100 : null,
            }))}
            xKey="date"
            lines={[
              { key: "portfolio", name: `${account} drawdown`, color: themeColor.chart1, strokeWidth: 2.5 },
              ...(benchmarkEnabled
                ? [{ key: "benchmark", name: `${benchmarkSymbol} drawdown`, color: themeColor.chart6, strokeWidth: 2 }]
                : []),
            ]}
            xTickFormatter={formatShortDate}
            yTickFormatter={(value) => `${value.toFixed(1)}%`}
            tooltipFormatter={(_, value) => `${value.toFixed(2)}%`}
          />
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

        </>
        ) : null}
          </div>
        </div>
      </main>
    </div>
  );
}
