import type { ReactNode } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  LabelList,
  Legend,
  Line,
  LineChart,
  Pie,
  PieChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { chartPalette, compositionPalette, themeColor } from "../theme";

const FALLBACK_COLORS = [...chartPalette];
const COMPOSITION_COLORS = [...compositionPalette];

function defaultNumber(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function renderTooltipCard(label: string | undefined, rows: ReactNode[]): ReactNode {
  return (
    <div
      style={{
        borderRadius: 4,
        border: `1px solid ${themeColor.border}`,
        background: themeColor.panel,
        color: themeColor.textPrimary,
        padding: 12,
        boxShadow: "none",
      }}
    >
      {label ? <div style={{ fontWeight: 700, marginBottom: 8, fontFamily: "\"IBM Plex Mono\", monospace" }}>{label}</div> : null}
      <div style={{ display: "grid", gap: 6 }}>{rows}</div>
    </div>
  );
}

export function EmptyChart(props: { height: number; message: string }) {
  const { height, message } = props;
  return (
    <div className="chart-placeholder" style={{ minHeight: height }}>
      <strong>Chart unavailable</strong>
      <p>{message}</p>
    </div>
  );
}

export function MultiLineChart(props: {
  height: number;
  data: Array<Record<string, string | number | null>>;
  xKey: string;
  lines: Array<{ key: string; name: string; color: string; strokeWidth?: number }>;
  yTickFormatter?: (value: number) => string;
  xTickFormatter?: (value: string) => string;
  tooltipFormatter?: (key: string, value: number) => string;
  referenceLines?: Array<{ x: string; label: string; color: string; dash?: string }>;
}) {
  const { data, height, lines, xKey, yTickFormatter, xTickFormatter, tooltipFormatter, referenceLines } = props;
  if (data.length === 0) {
    return <EmptyChart height={height} message="No data available for this range." />;
  }

  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <LineChart data={data} margin={{ top: 20, right: 20, bottom: 20, left: 8 }}>
          <CartesianGrid stroke={themeColor.chartGrid} strokeDasharray="2 6" />
          <XAxis
            dataKey={xKey}
            minTickGap={32}
            tick={{ fill: themeColor.chartAxis, fontSize: 12, fontFamily: "\"IBM Plex Mono\", monospace" }}
            tickFormatter={xTickFormatter}
            axisLine={{ stroke: themeColor.border }}
            tickLine={{ stroke: themeColor.border }}
          />
          <YAxis
            tick={{ fill: themeColor.chartAxis, fontSize: 12, fontFamily: "\"IBM Plex Mono\", monospace" }}
            tickFormatter={yTickFormatter}
            width={56}
            axisLine={{ stroke: themeColor.border }}
            tickLine={{ stroke: themeColor.border }}
          />
          <Tooltip
            content={({ active, payload, label }) => {
              if (!active || !payload?.length) return null;
              return renderTooltipCard(
                String(label ?? ""),
                payload.map((entry) => (
                  <div key={String(entry.dataKey)}>
                    <span style={{ color: entry.color ?? "#93c5fd", fontWeight: 700 }}>{entry.name}:</span>{" "}
                    {tooltipFormatter
                      ? tooltipFormatter(String(entry.dataKey), defaultNumber(entry.value))
                      : defaultNumber(entry.value).toFixed(2)}
                  </div>
                ))
              );
            }}
          />
          <Legend wrapperStyle={{ paddingTop: 12 }} />
          {referenceLines?.map((line) => (
            <ReferenceLine
              key={`${line.x}-${line.label}`}
              x={line.x}
              stroke={line.color}
              strokeDasharray={line.dash ?? "4 4"}
              label={{
                value: line.label,
                fill: line.color,
                fontSize: 11,
                position: "insideTopRight",
              }}
            />
          ))}
          {lines.map((line) => (
            <Line
              key={line.key}
              type="monotone"
              dataKey={line.key}
              name={line.name}
              stroke={line.color}
              strokeWidth={line.strokeWidth ?? 2.5}
              dot={false}
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function ReturnHistogramChart(props: {
  height: number;
  data: Array<{
    bin_low: number;
    bin_high: number;
    bin_mid: number;
    portfolio_count: number;
    benchmark_count: number;
  }>;
  portfolioLabel: string;
  benchmarkLabel: string;
}) {
  const { benchmarkLabel, data, height, portfolioLabel } = props;
  if (data.length === 0) {
    return <EmptyChart height={height} message="No daily returns available for this range." />;
  }

  const chartData = data.map((row) => ({
    ...row,
    bin: `${(row.bin_low * 100).toFixed(1)}% to ${(row.bin_high * 100).toFixed(1)}%`,
  }));

  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <BarChart data={chartData} margin={{ top: 24, right: 20, bottom: 36, left: 8 }}>
          <CartesianGrid stroke={themeColor.chartGrid} strokeDasharray="2 6" />
          <XAxis
            dataKey="bin_mid"
            tick={{ fill: themeColor.chartAxis, fontSize: 12, fontFamily: "\"IBM Plex Mono\", monospace" }}
            tickFormatter={(value) => `${(defaultNumber(value) * 100).toFixed(1)}%`}
            axisLine={{ stroke: themeColor.border }}
            tickLine={{ stroke: themeColor.border }}
          />
          <YAxis
            allowDecimals={false}
            tick={{ fill: themeColor.chartAxis, fontSize: 12, fontFamily: "\"IBM Plex Mono\", monospace" }}
            width={56}
            axisLine={{ stroke: themeColor.border }}
            tickLine={{ stroke: themeColor.border }}
          />
          <Tooltip
            content={({ active, payload }) => {
              const row = payload?.[0]?.payload;
              if (!active || !row) return null;
              return renderTooltipCard(String(row.bin ?? ""), [
                <div key="portfolio">
                  <span style={{ color: themeColor.chart1, fontWeight: 700 }}>{portfolioLabel}:</span>{" "}
                  {defaultNumber(row.portfolio_count)} days
                </div>,
                <div key="benchmark">
                  <span style={{ color: themeColor.chart6, fontWeight: 700 }}>{benchmarkLabel}:</span>{" "}
                  {defaultNumber(row.benchmark_count)} days
                </div>,
              ]);
            }}
          />
          <Legend wrapperStyle={{ paddingTop: 12 }} />
          <Bar dataKey="portfolio_count" name={portfolioLabel} fill={themeColor.chart1} radius={[0, 0, 0, 0]} isAnimationActive={false} />
          <Bar dataKey="benchmark_count" name={benchmarkLabel} fill={themeColor.chart6} radius={[0, 0, 0, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function StackedAreaWeightsChart(props: {
  height: number;
  data: Array<Record<string, string | number>>;
  keys: string[];
  xKey: string;
  xTickFormatter?: (value: string) => string;
}) {
  const { data, height, keys, xKey, xTickFormatter } = props;
  if (data.length === 0 || keys.length === 0) {
    return <EmptyChart height={height} message="No composition history available for this range." />;
  }

  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <AreaChart data={data} margin={{ top: 20, right: 20, bottom: 20, left: 8 }}>
          <CartesianGrid stroke={themeColor.chartGrid} strokeDasharray="2 6" />
          <XAxis
            dataKey={xKey}
            minTickGap={28}
            tick={{ fill: themeColor.chartAxis, fontSize: 12, fontFamily: "\"IBM Plex Mono\", monospace" }}
            tickFormatter={xTickFormatter}
            axisLine={{ stroke: themeColor.border }}
            tickLine={{ stroke: themeColor.border }}
          />
          <YAxis
            tick={{ fill: themeColor.chartAxis, fontSize: 12, fontFamily: "\"IBM Plex Mono\", monospace" }}
            tickFormatter={(value) => `${value.toFixed(0)}%`}
            width={56}
            axisLine={{ stroke: themeColor.border }}
            tickLine={{ stroke: themeColor.border }}
          />
          <Tooltip
            content={({ active, payload, label }) => {
              if (!active || !payload?.length) return null;
              return renderTooltipCard(
                String(label ?? ""),
                payload
                  .filter((entry) => defaultNumber(entry.value) !== 0)
                  .map((entry) => (
                    <div key={String(entry.dataKey)}>
                      <span style={{ color: entry.color ?? "#93c5fd", fontWeight: 700 }}>{entry.name}:</span>{" "}
                      {defaultNumber(entry.value).toFixed(2)}%
                    </div>
                  ))
              );
            }}
          />
          <Legend wrapperStyle={{ paddingTop: 12 }} />
          {keys.map((key, index) => (
            <Area
              key={key}
              type="monotone"
              dataKey={key}
              name={key}
              stackId="weights"
              stroke={FALLBACK_COLORS[index % FALLBACK_COLORS.length]}
              fill={FALLBACK_COLORS[index % FALLBACK_COLORS.length]}
              fillOpacity={0.92}
              isAnimationActive={false}
            />
          ))}
        </AreaChart>
      </ResponsiveContainer>
    </div>
  );
}

type CompositionMatrixRow = {
  symbol: string;
  startWeight: number;
  endWeight: number;
  deltaWeight: number;
  cells: Array<{ date: string; weight: number }>;
};

export function CompositionMatrixChart(props: {
  dates: string[];
  rows: CompositionMatrixRow[];
  maxWeight: number;
  dateFormatter?: (value: string) => string;
}) {
  const { dates, rows, maxWeight, dateFormatter } = props;
  if (rows.length === 0 || dates.length === 0) {
    return <EmptyChart height={320} message="No composition history available for this range." />;
  }

  return (
    <div className="composition-matrix-wrap">
      <table className="composition-matrix">
        <thead>
          <tr>
            <th className="composition-sticky composition-sticky-symbol">Symbol</th>
            <th className="composition-sticky composition-sticky-metric composition-sticky-start">Start</th>
            <th className="composition-sticky composition-sticky-metric composition-sticky-end">End</th>
            <th className="composition-sticky composition-sticky-metric composition-sticky-delta">Delta</th>
            {dates.map((date) => (
              <th key={date} className="composition-date">
                {dateFormatter ? dateFormatter(date) : date}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.symbol}>
              <th scope="row" className="composition-sticky composition-sticky-symbol composition-symbol">
                {row.symbol}
              </th>
              <td className="composition-sticky composition-sticky-metric composition-sticky-start composition-metric">
                {row.startWeight.toFixed(1)}%
              </td>
              <td className="composition-sticky composition-sticky-metric composition-sticky-end composition-metric composition-metric-strong">
                {row.endWeight.toFixed(1)}%
              </td>
              <td
                className={`composition-sticky composition-sticky-metric composition-sticky-delta composition-metric ${
                  row.deltaWeight > 0 ? "is-positive" : row.deltaWeight < 0 ? "is-negative" : "is-neutral"
                }`}
              >
                {row.deltaWeight > 0 ? "+" : ""}
                {row.deltaWeight.toFixed(1)}%
              </td>
              {row.cells.map((cell) => {
                const ratio = maxWeight > 0 ? cell.weight / maxWeight : 0;
                const width = cell.weight > 0 ? Math.max(ratio * 100, 10) : 0;
                return (
                  <td key={`${row.symbol}-${cell.date}`} className="composition-day-cell" title={`${row.symbol} · ${cell.date} · ${cell.weight.toFixed(2)}%`}>
                    <div className="composition-day-track">
                      <div
                        className="composition-day-fill"
                        style={{
                          width: `${Math.min(width, 100)}%`,
                          background: cell.weight > 0 ? themeColor.chart1 : "transparent",
                          opacity: 0.2 + ratio * 0.75,
                        }}
                      />
                    </div>
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function CompositionChangeBarChart(props: {
  height: number;
  data: Array<Record<string, string | number>>;
  keys: string[];
  selectedDate?: string | null;
  dateFormatter?: (value: string) => string;
  onActiveDateChange?: (date: string) => void;
}) {
  const { data, height, keys, selectedDate, dateFormatter, onActiveDateChange } = props;
  if (data.length === 0 || keys.length === 0) {
    return <EmptyChart height={height} message="No composition change dates available for this range." />;
  }

  const viewWidth = 1080;
  const viewHeight = 520;
  const chartLeft = 78;
  const chartRight = 32;
  const chartTop = 24;
  const chartBottom = 58;
  const chartWidth = viewWidth - chartLeft - chartRight;
  const chartHeight = viewHeight - chartTop - chartBottom;
  const columnGap = data.length > 1 ? chartWidth / (data.length - 1) : 0;
  const barWidth = Math.min(148, Math.max(96, chartWidth / Math.max(data.length * 2.65, 1)));
  const labelColor = "#F8FAFC";

  const pctToY = (pct: number) => chartTop + chartHeight * (1 - pct / 100);
  const formatWeightLabel = (value: number) => `${value >= 10 ? value.toFixed(0) : value.toFixed(1)}%`;
  const xPositions = data.map((_, index) =>
    data.length === 1 ? chartLeft + chartWidth / 2 : chartLeft + columnGap * index
  );

  const segmentsByDate = data.map((row) => {
    let running = 0;
    return keys.map((key, index) => {
      const value = defaultNumber(row[key]);
      const start = running;
      running += value;
      return {
        date: String(row.date ?? ""),
        key,
        value,
        start,
        end: running,
        color: COMPOSITION_COLORS[index % COMPOSITION_COLORS.length],
      };
    });
  });

  const gridTicks = [0, 25, 50, 75, 100];
  const flowPaths = segmentsByDate.flatMap((segments, index) => {
    if (index === segmentsByDate.length - 1) return [];
    const nextSegments = segmentsByDate[index + 1];
    const currentCenter = xPositions[index];
    const nextCenter = xPositions[index + 1];
    const currentRight = currentCenter + barWidth / 2;
    const nextLeft = nextCenter - barWidth / 2;
    const controlOffset = (nextLeft - currentRight) * 0.42;

    return segments
      .map((segment, segmentIndex) => {
        const nextSegment = nextSegments[segmentIndex];
        if (!nextSegment || (segment.value <= 0.01 && nextSegment.value <= 0.01)) {
          return null;
        }

        const leftTop = pctToY(segment.end);
        const leftBottom = pctToY(segment.start);
        const rightTop = pctToY(nextSegment.end);
        const rightBottom = pctToY(nextSegment.start);

        const d = [
          `M ${currentRight} ${leftTop}`,
          `C ${currentRight + controlOffset} ${leftTop}, ${nextLeft - controlOffset} ${rightTop}, ${nextLeft} ${rightTop}`,
          `L ${nextLeft} ${rightBottom}`,
          `C ${nextLeft - controlOffset} ${rightBottom}, ${currentRight + controlOffset} ${leftBottom}, ${currentRight} ${leftBottom}`,
          "Z",
        ].join(" ");

        return {
          key: `${segment.date}-${nextSegment.date}-${segment.key}`,
          d,
          color: segment.color,
          emphasis:
            selectedDate && segment.date !== selectedDate && nextSegment.date !== selectedDate ? 0.12 : 0.22,
        };
      })
      .filter(Boolean) as Array<{ key: string; d: string; color: string; emphasis: number }>;
  });

  return (
    <div style={{ width: "100%", height }}>
      <svg
        viewBox={`0 0 ${viewWidth} ${viewHeight}`}
        style={{ width: "100%", height: "100%", display: "block" }}
        role="img"
        aria-label="Portfolio composition flow chart"
      >
        {gridTicks.map((tick) => {
          const y = pctToY(tick);
          return (
            <g key={tick}>
              <line x1={chartLeft} x2={viewWidth - chartRight} y1={y} y2={y} stroke={themeColor.chartGrid} strokeDasharray="2 6" />
              <text
                x={chartLeft - 10}
                y={y + 4}
                textAnchor="end"
                fill={themeColor.chartAxis}
                fontSize={12}
                fontFamily="IBM Plex Mono, monospace"
              >
                {tick}%
              </text>
            </g>
          );
        })}

        {flowPaths.map((path) => (
          <path key={path.key} d={path.d} fill={path.color} opacity={path.emphasis} />
        ))}

        {segmentsByDate.map((segments, dateIndex) => {
          const centerX = xPositions[dateIndex];
          const left = centerX - barWidth / 2;
          const date = String(data[dateIndex]?.date ?? "");
          const isSelected = selectedDate === date;

          return (
            <g key={date}>
              {segments
                .filter((segment) => segment.value > 0.01)
                .map((segment) => {
                  const top = pctToY(segment.end);
                  const bottom = pctToY(segment.start);
                  const segmentHeight = bottom - top;
                  const showSelectedFull = isSelected && segmentHeight >= 18;
                  const showSelectedCompact = !showSelectedFull && isSelected && segmentHeight >= 12;
                  const showUnselectedPct = !isSelected && segmentHeight >= 26 && segment.value >= 7;
                  const fullLabel = `${segment.key} ${formatWeightLabel(segment.value)}`;
                  return (
                    <g key={`${date}-${segment.key}`}>
                      <rect
                        x={left}
                        y={top}
                        width={barWidth}
                        height={Math.max(segmentHeight, 0)}
                        fill={segment.color}
                        stroke={themeColor.panel}
                        strokeWidth={1}
                        rx={0}
                      />
                      {showSelectedFull ? (
                        <text
                          x={centerX}
                          y={top + segmentHeight / 2 + 4}
                          textAnchor="middle"
                          fill={labelColor}
                          fontSize={segmentHeight >= 26 ? 10.5 : 9.25}
                          fontWeight={700}
                          fontFamily="IBM Plex Mono, monospace"
                          letterSpacing={segmentHeight >= 26 ? 0 : -0.1}
                        >
                          {fullLabel}
                        </text>
                      ) : null}
                      {showSelectedCompact ? (
                        <text
                          x={centerX}
                          y={top + segmentHeight / 2 + 4}
                          textAnchor="middle"
                          fill={labelColor}
                          fontSize={9}
                          fontWeight={700}
                          fontFamily="IBM Plex Mono, monospace"
                        >
                          {formatWeightLabel(segment.value)}
                        </text>
                      ) : null}
                      {showUnselectedPct ? (
                        <text
                          x={centerX}
                          y={top + segmentHeight / 2 + 4}
                          textAnchor="middle"
                          fill={labelColor}
                          fontSize={9}
                          fontWeight={700}
                          fontFamily="IBM Plex Mono, monospace"
                        >
                          {formatWeightLabel(segment.value)}
                        </text>
                      ) : null}
                    </g>
                  );
                })}

              {isSelected ? (
                <rect
                  x={left - 5}
                  y={chartTop}
                  width={barWidth + 10}
                  height={chartHeight}
                  fill="none"
                  stroke={themeColor.textPrimary}
                  strokeDasharray="4 4"
                  strokeWidth={1.2}
                />
              ) : null}

              <text
                x={centerX}
                y={viewHeight - 20}
                textAnchor="middle"
                fill={themeColor.chartAxis}
                fontSize={12}
                fontFamily="IBM Plex Mono, monospace"
              >
                {dateFormatter ? dateFormatter(date) : date}
              </text>

              <rect
                x={dateIndex === 0 ? chartLeft : centerX - columnGap / 2}
                y={chartTop}
                width={dateIndex === 0 || dateIndex === data.length - 1 ? columnGap / 2 + barWidth / 2 : columnGap}
                height={chartHeight + 32}
                fill="transparent"
                style={{ cursor: "pointer" }}
                onMouseEnter={() => onActiveDateChange?.(date)}
                onClick={() => onActiveDateChange?.(date)}
              />
            </g>
          );
        })}
      </svg>
    </div>
  );
}

type WaterfallPoint = {
  label: string;
  delta: number;
  displayValue: string;
  localReturnLabel?: string;
  pnlLabel?: string;
  isTotal?: boolean;
};

export function WaterfallChart(props: {
  height: number;
  points: WaterfallPoint[];
  yAxisLabel?: string;
}) {
  const { height, points, yAxisLabel } = props;
  if (points.length === 0) {
    return <EmptyChart height={height} message="No contribution data available for this range." />;
  }

  let running = 0;
  const data = points.map((point) => {
    const next = point.isTotal ? point.delta : running + point.delta;
    const base = point.isTotal ? Math.min(0, point.delta) : Math.min(running, next);
    const size = Math.abs(point.delta);
    const resolved = {
      ...point,
      base,
      size,
      color: point.delta >= 0 ? themeColor.success : themeColor.error,
      next,
    };
    running = next;
    return resolved;
  });

  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <BarChart data={data} margin={{ top: 48, right: 20, bottom: 28, left: 8 }}>
          <CartesianGrid stroke={themeColor.chartGrid} strokeDasharray="2 6" />
          <XAxis
            dataKey="label"
            tick={{ fill: themeColor.chartAxis, fontSize: 12, fontFamily: "\"IBM Plex Mono\", monospace" }}
            interval={0}
            angle={-16}
            textAnchor="end"
            height={60}
            axisLine={{ stroke: themeColor.border }}
            tickLine={{ stroke: themeColor.border }}
          />
          <YAxis
            tick={{ fill: themeColor.chartAxis, fontSize: 12, fontFamily: "\"IBM Plex Mono\", monospace" }}
            tickFormatter={(value) => `${value.toFixed(1)}%`}
            width={64}
            axisLine={{ stroke: themeColor.border }}
            tickLine={{ stroke: themeColor.border }}
            label={yAxisLabel ? { value: yAxisLabel, angle: -90, position: "insideLeft", fill: themeColor.chartAxis } : undefined}
          />
          <ReferenceLine y={0} stroke={themeColor.chartReference} />
          <Tooltip
            content={({ active, payload, label }) => {
              const row = payload?.[1]?.payload ?? payload?.[0]?.payload;
              if (!active || !row) return null;
              return renderTooltipCard(String(label ?? ""), [
                <div key="impact">Contribution {row.displayValue}</div>,
                row.localReturnLabel ? <div key="local">Local return {row.localReturnLabel}</div> : null,
                row.pnlLabel ? <div key="pnl">P&amp;L {row.pnlLabel}</div> : null,
              ].filter(Boolean) as ReactNode[]);
            }}
          />
          <Bar dataKey="base" stackId="waterfall" fill="transparent" isAnimationActive={false} />
          <Bar dataKey="size" stackId="waterfall" radius={[0, 0, 0, 0]} isAnimationActive={false}>
            {data.map((entry) => (
              <Cell key={entry.label} fill={entry.color} />
            ))}
            <LabelList
              dataKey="size"
              position="top"
              offset={10}
              content={(props) => {
                const { x, y, width, height: barHeight, value, index } = props;
                if (
                  typeof x !== "number" ||
                  typeof y !== "number" ||
                  typeof width !== "number" ||
                  typeof barHeight !== "number" ||
                  typeof index !== "number"
                ) {
                  return null;
                }
                const row = data[index];
                if (!row || typeof value !== "number" || value < 0.02) {
                  return null;
                }
                const isNegative = row.delta < 0;
                const primaryY = isNegative ? y + barHeight + 16 : y - 18;
                const secondaryY = isNegative ? y + barHeight + 30 : y - 4;
                return (
                  <g>
                    <text
                      x={x + width / 2}
                      y={primaryY}
                      textAnchor="middle"
                      fill={themeColor.textPrimary}
                      fontSize={12}
                      fontWeight={700}
                      fontFamily="IBM Plex Mono, monospace"
                    >
                      {row.displayValue}
                    </text>
                    {row.localReturnLabel ? (
                      <text
                        x={x + width / 2}
                        y={secondaryY}
                        textAnchor="middle"
                        fill={themeColor.textSecondary}
                        fontSize={11}
                        fontFamily="IBM Plex Mono, monospace"
                      >
                        {row.localReturnLabel}
                      </text>
                    ) : null}
                  </g>
                );
              }}
            />
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function DonutChart(props: {
  height: number;
  rows: Array<{ label: string; value: number }>;
  centerLabel: string;
  showSliceLabels?: boolean;
  palette?: readonly string[];
}) {
  const { centerLabel, height, rows, showSliceLabels = true, palette = FALLBACK_COLORS } = props;
  const filtered = rows.filter((row) => row.value > 0);
  if (filtered.length === 0) {
    return <EmptyChart height={height} message="No allocation snapshot available for this range." />;
  }

  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <PieChart>
          <Tooltip
            content={({ active, payload }) => {
              const row = payload?.[0]?.payload;
              if (!active || !row) return null;
              return renderTooltipCard(String(row.name ?? ""), [<div key="value">{row.value.toFixed(2)}%</div>]);
            }}
          />
          <Legend />
          <Pie
            data={filtered.map((row) => ({ name: row.label, value: row.value }))}
            dataKey="value"
            nameKey="name"
            innerRadius="58%"
            outerRadius="82%"
            paddingAngle={2}
            label={showSliceLabels ? ({ name, percent }) => `${name} ${(defaultNumber(percent) * 100).toFixed(0)}%` : false}
            isAnimationActive={false}
          >
            {filtered.map((row, index) => (
              <Cell key={row.label} fill={palette[index % palette.length]} />
            ))}
          </Pie>
          <text x="50%" y="50%" textAnchor="middle" dominantBaseline="middle" fill={themeColor.textPrimary} fontSize={16} fontWeight={700} fontFamily="IBM Plex Mono, monospace">
            {centerLabel}
          </text>
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}
