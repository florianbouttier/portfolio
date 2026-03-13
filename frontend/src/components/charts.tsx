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

const FALLBACK_COLORS = [
  "#2563eb",
  "#0f766e",
  "#16a34a",
  "#d97706",
  "#7c3aed",
  "#e11d48",
  "#0891b2",
  "#84cc16",
  "#f97316",
  "#475569",
];

function defaultNumber(value: unknown): number {
  return typeof value === "number" && Number.isFinite(value) ? value : 0;
}

function renderTooltipCard(label: string | undefined, rows: ReactNode[]): ReactNode {
  return (
    <div
      style={{
        borderRadius: 16,
        border: "1px solid #cbd5e1",
        background: "rgba(15, 23, 42, 0.96)",
        color: "#f8fafc",
        padding: 12,
        boxShadow: "0 16px 40px rgba(15, 23, 42, 0.22)",
      }}
    >
      {label ? <div style={{ fontWeight: 700, marginBottom: 8 }}>{label}</div> : null}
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
          <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
          <XAxis
            dataKey={xKey}
            minTickGap={32}
            tick={{ fill: "#334155", fontSize: 12 }}
            tickFormatter={xTickFormatter}
          />
          <YAxis tick={{ fill: "#334155", fontSize: 12 }} tickFormatter={yTickFormatter} width={56} />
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
          <Legend />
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
          <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
          <XAxis dataKey={xKey} minTickGap={28} tick={{ fill: "#334155", fontSize: 12 }} tickFormatter={xTickFormatter} />
          <YAxis tick={{ fill: "#334155", fontSize: 12 }} tickFormatter={(value) => `${value.toFixed(0)}%`} width={56} />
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
          <Legend />
          {keys.map((key, index) => (
            <Area
              key={key}
              type="monotone"
              dataKey={key}
              name={key}
              stackId="weights"
              stroke={FALLBACK_COLORS[index % FALLBACK_COLORS.length]}
              fill={FALLBACK_COLORS[index % FALLBACK_COLORS.length]}
              fillOpacity={0.85}
              isAnimationActive={false}
            />
          ))}
        </AreaChart>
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
          <CartesianGrid stroke="#e2e8f0" strokeDasharray="3 3" />
          <XAxis dataKey="label" tick={{ fill: "#334155", fontSize: 12 }} interval={0} angle={-16} textAnchor="end" height={60} />
          <YAxis tick={{ fill: "#334155", fontSize: 12 }} tickFormatter={(value) => `${value.toFixed(1)}%`} width={64} label={yAxisLabel ? { value: yAxisLabel, angle: -90, position: "insideLeft", fill: "#334155" } : undefined} />
          <ReferenceLine y={0} stroke="#94a3b8" />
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
          <Bar dataKey="size" stackId="waterfall" radius={[6, 6, 0, 0]} isAnimationActive={false}>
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
                      fill="#0f172a"
                      fontSize={12}
                      fontWeight={700}
                    >
                      {row.displayValue}
                    </text>
                    {row.localReturnLabel ? (
                      <text
                        x={x + width / 2}
                        y={secondaryY}
                        textAnchor="middle"
                        fill="#64748b"
                        fontSize={11}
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
}) {
  const { centerLabel, height, rows } = props;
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
            label={({ name, percent }) => `${name} ${(defaultNumber(percent) * 100).toFixed(0)}%`}
            isAnimationActive={false}
          >
            {filtered.map((row, index) => (
              <Cell key={row.label} fill={FALLBACK_COLORS[index % FALLBACK_COLORS.length]} />
            ))}
          </Pie>
          <text x="50%" y="50%" textAnchor="middle" dominantBaseline="middle" fill="#0f172a" fontSize={16} fontWeight={700}>
            {centerLabel}
          </text>
        </PieChart>
      </ResponsiveContainer>
    </div>
  );
}
