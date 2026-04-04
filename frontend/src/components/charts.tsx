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
import { chartPalette, themeColor } from "../theme";

const FALLBACK_COLORS = [...chartPalette];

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

  return (
    <div style={{ width: "100%", height }}>
      <ResponsiveContainer>
        <BarChart
          data={data}
          margin={{ top: 20, right: 20, bottom: 20, left: 8 }}
          onMouseMove={(state: { activeLabel?: string }) => {
            if (state?.activeLabel && onActiveDateChange) {
              onActiveDateChange(state.activeLabel);
            }
          }}
          onClick={(state: { activeLabel?: string }) => {
            if (state?.activeLabel && onActiveDateChange) {
              onActiveDateChange(state.activeLabel);
            }
          }}
        >
          <CartesianGrid stroke={themeColor.chartGrid} strokeDasharray="2 6" />
          <XAxis
            dataKey="date"
            minTickGap={24}
            tick={{ fill: themeColor.chartAxis, fontSize: 12, fontFamily: "\"IBM Plex Mono\", monospace" }}
            tickFormatter={dateFormatter}
            axisLine={{ stroke: themeColor.border }}
            tickLine={{ stroke: themeColor.border }}
          />
          <YAxis
            tick={{ fill: themeColor.chartAxis, fontSize: 12, fontFamily: "\"IBM Plex Mono\", monospace" }}
            tickFormatter={(value) => `${value.toFixed(0)}%`}
            width={56}
            domain={[0, 100]}
            axisLine={{ stroke: themeColor.border }}
            tickLine={{ stroke: themeColor.border }}
          />
          <Tooltip
            content={({ active, payload, label }) => {
              if (!active || !payload?.length) return null;
              const rows = [...payload]
                .map((entry) => ({
                  label: String(entry.name ?? entry.dataKey ?? ""),
                  value: defaultNumber(entry.value),
                  color: entry.color ?? themeColor.chart1,
                }))
                .filter((entry) => entry.value > 0.01)
                .sort((a, b) => b.value - a.value);
              return renderTooltipCard(
                typeof label === "string" && dateFormatter ? dateFormatter(label) : String(label ?? ""),
                rows.map((row) => (
                  <div key={row.label}>
                    <span style={{ color: row.color, fontWeight: 700 }}>{row.label}:</span> {row.value.toFixed(2)}%
                  </div>
                ))
              );
            }}
          />
          <Legend wrapperStyle={{ paddingTop: 12 }} />
          {keys.map((key, index) => (
            <Bar
              key={key}
              dataKey={key}
              name={key}
              stackId="composition"
              fill={key === "Other" ? themeColor.textSecondary : FALLBACK_COLORS[index % FALLBACK_COLORS.length]}
              isAnimationActive={false}
              stroke={
                selectedDate
                  ? "transparent"
                  : undefined
              }
            />
          ))}
          {selectedDate ? (
            <ReferenceLine
              x={selectedDate}
              stroke={themeColor.textPrimary}
              strokeDasharray="4 4"
              ifOverflow="extendDomain"
            />
          ) : null}
        </BarChart>
      </ResponsiveContainer>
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
      color: point.delta >= 0 ? "#22c55e" : "#f43f5e",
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
}) {
  const { centerLabel, height, rows, showSliceLabels = true } = props;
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
              return renderTooltipCard(String(row.name ?? ""), [<div key="value">{row.value.toFixed(2)}</div>]);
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
              <Cell key={row.label} fill={FALLBACK_COLORS[index % FALLBACK_COLORS.length]} />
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
