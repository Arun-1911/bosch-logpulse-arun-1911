import { LineChart, ScatterChart } from "echarts/charts";
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkLineComponent,
  TooltipComponent,
} from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useMemo, useRef } from "react";
import type { RiskSeries } from "../../api/types";

echarts.use([
  LineChart,
  ScatterChart,
  GridComponent,
  TooltipComponent,
  DataZoomComponent,
  LegendComponent,
  MarkLineComponent,
  CanvasRenderer,
]);

const HOUR_MS = 3_600_000;
const INITIAL_DAYS = 14; // a year of hourly points is unreadable at once; the slider pans
const LINE = "#257de0"; // categorical slot 1
const WARN = "#dc3c3d"; // status: critical (legend-labelled, never colour alone)

/** Risk index per forecast hour; a null is inserted across collection gaps so the line breaks there. */
export function riskLine(series: RiskSeries): [string, number | null][] {
  const out: [string, number | null][] = [];
  let prev: number | null = null;
  for (const p of series.points) {
    const t = Date.parse(`${p.issued_at}Z`);
    if (prev !== null && t - prev > HOUR_MS) out.push([p.issued_at, null]);
    out.push([p.issued_at, p.risk_index]);
    prev = t;
  }
  return out;
}

export function RiskChart({ series }: { series: RiskSeries }) {
  const ref = useRef<HTMLDivElement>(null);
  const line = useMemo(() => riskLine(series), [series]);
  const warnings = useMemo(
    () =>
      series.points
        .filter((p) => p.warning && p.risk_index !== null)
        .map((p) => [p.issued_at, p.risk_index]),
    [series],
  );

  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "canvas" });
    const axisLabel = { color: "#64748b", fontSize: 11 };
    const last = series.points.at(-1);
    const initialStart = last
      ? Date.parse(last.issued_at) - // local, as ECharts parses the axis values
        INITIAL_DAYS * 24 * HOUR_MS
      : undefined;
    chart.setOption({
      animation: false,
      grid: { left: 44, right: 16, top: 36, bottom: 56 },
      legend: {
        top: 0,
        left: 0,
        textStyle: { color: "#334155", fontSize: 11 },
        itemWidth: 14,
        itemHeight: 8,
      },
      xAxis: {
        type: "time",
        axisLabel,
        axisLine: { lineStyle: { color: "#cbd5e1" } },
        splitLine: { show: false },
      },
      yAxis: {
        type: "value",
        min: 0,
        max: 100,
        interval: 25,
        axisLabel,
        splitLine: { lineStyle: { color: "#f1f5f9" } },
      },
      dataZoom: [
        { type: "inside", startValue: initialStart },
        { type: "slider", height: 18, bottom: 6, startValue: initialStart },
      ],
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "line", lineStyle: { color: "#94a3b8" } },
        formatter: (
          params: { value: [string, number | null]; seriesName: string }[],
        ) => {
          const p =
            params.find((x) => x.seriesName === "Risk index") ?? params[0];
          if (!p) return "";
          const v = p.value[1];
          const warned = params.some((x) => x.seriesName.startsWith("Warning"));
          return (
            `<div style="font-size:12px"><b>${p.value[0].replace("T", " ")}</b> (end of hour)<br/>` +
            `Risk index ${v === null ? "— (score history too short)" : v.toFixed(1)}` +
            (warned ? "<br/><b>Warning issued</b>" : "") +
            "</div>"
          );
        },
      },
      series: [
        {
          name: "Risk index",
          type: "line",
          showSymbol: false,
          sampling: "lttb",
          connectNulls: false,
          lineStyle: { width: 2, color: LINE },
          itemStyle: { color: LINE },
          data: line,
          markLine: {
            silent: true,
            symbol: "none",
            lineStyle: { color: "#475569", type: "dashed", width: 1 },
            label: {
              formatter: `warning at ≥ ${series.warning_threshold}`,
              position: "insideEndTop",
              color: "#334155",
              fontSize: 11,
            },
            data: [{ yAxis: series.warning_threshold }],
          },
        },
        {
          name: `Warning (risk index ≥ ${series.warning_threshold})`,
          type: "scatter",
          symbolSize: 8,
          itemStyle: { color: WARN, borderColor: "#ffffff", borderWidth: 2 },
          data: warnings,
        },
      ],
    });
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(ref.current);
    return () => {
      ro.disconnect();
      chart.dispose();
    };
  }, [series, line, warnings]);

  return (
    <div
      ref={ref}
      className="h-72 w-full"
      role="img"
      aria-label={`Risk index per hour (0 to 100, relative, not a probability) with ${warnings.length} warnings at or above ${series.warning_threshold}; the warnings table lists them as text`}
    />
  );
}
