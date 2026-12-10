"use client";
import {
  Area, AreaChart, Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from "recharts";

export const C = { signal: "#5B8CFF", agent: "#8B7CF6", good: "#3FB68B", warn: "#E0A84F", bad: "#E5636B",
  grid: "#27304A", axis: "#6B7590", ink: "#E6EAF2" };

const tooltipStyle = {
  contentStyle: { background: "#1C2438", border: "1px solid #36405E", borderRadius: 8, fontSize: 12, color: C.ink },
  labelStyle: { color: "#98A2B8", marginBottom: 4 },
  itemStyle: { padding: 0 },
};
const axis = { stroke: C.axis, fontSize: 11, tickLine: false, axisLine: false } as const;

type Series = { key: string; name: string; color: string; axis?: "left" | "right"; format?: (v: number) => string };

export function TrendChart({ data, xKey, series, height = 240, area = false, xFormat }: {
  data: Record<string, unknown>[]; xKey: string; series: Series[]; height?: number; area?: boolean;
  xFormat?: (v: string) => string;
}) {
  const hasRight = series.some((s) => s.axis === "right");
  const fmt = (name: string, v: number) => {
    const s = series.find((x) => x.name === name);
    return s?.format ? s.format(v) : String(v);
  };
  const Chart = area ? AreaChart : LineChart;
  return (
    <div style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <Chart data={data} margin={{ top: 8, right: hasRight ? 0 : 8, left: 0, bottom: 0 }}>
          <CartesianGrid stroke={C.grid} vertical={false} />
          <XAxis dataKey={xKey} {...axis} tickFormatter={xFormat} minTickGap={24} />
          <YAxis yAxisId="left" {...axis} width={56} tickFormatter={series[0]?.format} />
          {hasRight && <YAxis yAxisId="right" orientation="right" {...axis} width={48}
            tickFormatter={series.find((s) => s.axis === "right")?.format} />}
          <Tooltip {...tooltipStyle} labelFormatter={(l) => (xFormat ? xFormat(String(l)) : String(l))}
            formatter={(v, name) => [fmt(String(name), Number(v)), name]} />
          <Legend wrapperStyle={{ fontSize: 12, color: "#98A2B8" }} iconType="plainline" />
          {series.map((s) =>
            area ? (
              <Area key={s.key} yAxisId={s.axis ?? "left"} type="monotone" dataKey={s.key} name={s.name}
                stroke={s.color} fill={s.color} fillOpacity={0.12} strokeWidth={2} dot={false} />
            ) : (
              <Line key={s.key} yAxisId={s.axis ?? "left"} type="monotone" dataKey={s.key} name={s.name}
                stroke={s.color} strokeWidth={2} dot={false} connectNulls />
            ),
          )}
        </Chart>
      </ResponsiveContainer>
    </div>
  );
}

export function BarCompare({ data, xKey, series, height = 240, layout = "horizontal" }: {
  data: Record<string, unknown>[]; xKey: string; series: Series[]; height?: number; layout?: "horizontal" | "vertical";
}) {
  const vertical = layout === "vertical";
  const fmt = (name: string, v: number) => {
    const s = series.find((x) => x.name === name);
    return s?.format ? s.format(v) : String(v);
  };
  return (
    <div style={{ height }} className="w-full">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} layout={vertical ? "vertical" : "horizontal"} margin={{ top: 8, right: 8, left: 0, bottom: 0 }}>
          <CartesianGrid stroke={C.grid} horizontal={!vertical} vertical={vertical} />
          {vertical ? (
            <>
              <XAxis type="number" {...axis} tickFormatter={series[0]?.format} />
              <YAxis type="category" dataKey={xKey} {...axis} width={150} />
            </>
          ) : (
            <>
              <XAxis dataKey={xKey} {...axis} />
              <YAxis {...axis} width={56} tickFormatter={series[0]?.format} />
            </>
          )}
          <Tooltip {...tooltipStyle} cursor={{ fill: "#ffffff08" }}
            formatter={(v, name) => [fmt(String(name), Number(v)), name]} />
          {series.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} />}
          {series.map((s) => <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} radius={[3, 3, 3, 3]}
            maxBarSize={28} />)}
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}
