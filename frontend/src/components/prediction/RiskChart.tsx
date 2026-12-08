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
import { CHART, chartTooltip } from "../../lib/format";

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
const LINE = CHART.ink; // the one series
const WARN = CHART.brand; // warnings (legend-labelled, never colour alone)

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
    const axisLabel = { color: CHART.muted, fontSize: 10.5, fontFamily: CHART.font };
    const last = series.points.at(-1);
    const initialStart = last
      ? Date.parse(last.issued_at) - // local, as ECharts parses the axis values
        INITIAL_DAYS * 24 * HOUR_MS
      : undefined;
    chart.setOption({
      animation: false,
      textStyle: { fontFamily: CHART.font },
      grid: { left: 44, right: 16, top: 36, bottom: 56 },
      legend: {
        top: 0,
        left: 0,
        textStyle: { color: CHART.text, fontSize: 11 },
        itemWidth: 14,
        itemHeight: 8,
        icon: "roundRect",
      },
      xAxis: {
        type: "time",
        axisLabel,
        axisLine: { lineStyle: { color: CHART.axis } },
        splitLine: { show: false },
      },
      yAxis: {
        type: "value",
        min: 0,
        max: 100,
        interval: 25,
        axisLabel,
        splitLine: { lineStyle: { color: CHART.grid, type: "dashed" } },
      },
      dataZoom: [
        { type: "inside", startValue: initialStart },
        {
          type: "slider",
          height: 16,
          bottom: 6,
          startValue: initialStart,
          borderColor: "transparent",
          backgroundColor: CHART.grid,
          fillerColor: "rgba(12,12,13,0.06)",
          handleStyle: { color: "#fff", borderColor: CHART.brand },
          moveHandleStyle: { color: CHART.brand },
          dataBackground: { lineStyle: { color: CHART.muted }, areaStyle: { color: CHART.axis } },
          textStyle: { color: CHART.muted, fontSize: 10 },
        },
      ],
      tooltip: {
        ...chartTooltip,
        trigger: "axis",
        axisPointer: { type: "line", lineStyle: { color: CHART.ink, width: 1 } },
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
          lineStyle: { width: 1.5, color: LINE },
          itemStyle: { color: LINE },
          areaStyle: {
            color: new echarts.graphic.LinearGradient(0, 0, 0, 1, [
              { offset: 0, color: "rgba(12,12,13,0.10)" },
              { offset: 1, color: "rgba(12,12,13,0)" },
            ]),
          },
          data: line,
          markLine: {
            silent: true,
            symbol: "none",
            lineStyle: { color: CHART.brand, type: [4, 4], width: 1 },
            label: {
              formatter: `warning at ≥ ${series.warning_threshold}`,
              position: "insideEndTop",
              color: CHART.brand,
              fontSize: 10.5,
              fontWeight: 600,
            },
            data: [{ yAxis: series.warning_threshold }],
          },
        },
        {
          name: `Warning (risk index ≥ ${series.warning_threshold})`,
          type: "scatter",
          symbolSize: 8,
          itemStyle: { color: WARN, borderColor: "#ffffff", borderWidth: 2, shadowBlur: 6, shadowColor: "rgba(226,0,21,0.35)" },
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
