import { BarChart } from "echarts/charts";
import { DataZoomComponent, GridComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useMemo, useRef } from "react";
import type { VolumeSeries } from "../../api/types";
import { fmtInt, LEVEL_COLORS, sortLevels } from "../../lib/format";

echarts.use([BarChart, GridComponent, TooltipComponent, DataZoomComponent, CanvasRenderer]);

const PANEL = 64;
const GAP = 22;
const TOP = 18;

/**
 * Event volume per time bin as small multiples: one panel per level, each with its own y scale,
 * all sharing one time axis. Bins with no events are absent, so collection gaps stay visible.
 */
export function VolumeChart({ series }: { series: VolumeSeries }) {
  const ref = useRef<HTMLDivElement>(null);
  const levels = useMemo(() => sortLevels(series.levels), [series.levels]);
  const height = TOP + levels.length * (PANEL + GAP) + 50;

  useEffect(() => {
    if (!ref.current) return;
    const chart = echarts.init(ref.current, undefined, { renderer: "canvas" });
    const axisLabel = { color: "#64748b", fontSize: 11 };
    const n = levels.length;
    chart.setOption({
      animation: false,
      grid: levels.map((_, i) => ({ left: 92, right: 16, top: TOP + i * (PANEL + GAP), height: PANEL })),
      xAxis: levels.map((_, i) => ({
        type: "time",
        gridIndex: i,
        axisLabel: { ...axisLabel, show: i === n - 1 },
        axisTick: { show: i === n - 1 },
        axisLine: { lineStyle: { color: "#cbd5e1" } },
        splitLine: { show: false },
      })),
      yAxis: levels.map((level, i) => ({
        type: "value",
        gridIndex: i,
        name: level === "NONE" ? "No level" : level,
        nameLocation: "middle",
        nameGap: 52,
        nameRotate: 0,
        nameTextStyle: { color: "#334155", fontSize: 11, fontWeight: 600, align: "right", padding: [0, 0, 0, 0] },
        splitNumber: 2,
        axisLabel: { ...axisLabel, formatter: (v: number) => (v >= 1000 ? `${v / 1000}k` : String(v)) },
        splitLine: { lineStyle: { color: "#f1f5f9" } },
      })),
      dataZoom: [
        { type: "inside", xAxisIndex: levels.map((_, i) => i) },
        { type: "slider", xAxisIndex: levels.map((_, i) => i), height: 18, bottom: 6 },
      ],
      axisPointer: { link: [{ xAxisIndex: "all" }] },
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "line", lineStyle: { color: "#94a3b8" } },
        formatter: (params: { value: [string, number]; seriesName: string }[]) => {
          const p = params[0];
          if (!p) return "";
          const ts = p.value[0].replace("T", " ");
          const point = series.points.find((x) => x.ts === p.value[0]);
          const rows = levels
            .map((l) => `<tr><td style="padding-right:12px">${l}</td><td style="text-align:right">${fmtInt(point?.counts[l] ?? 0)}</td></tr>`)
            .join("");
          return `<div style="font-size:12px"><b>${ts}</b> (+${series.bin_seconds}s bin)<table>${rows}</table></div>`;
        },
      },
      series: levels.map((level, i) => ({
        name: level,
        type: "bar",
        xAxisIndex: i,
        yAxisIndex: i,
        large: series.points.length > 2000,
        barMaxWidth: 6,
        itemStyle: { color: LEVEL_COLORS[level] ?? "#94a3b8", borderRadius: [2, 2, 0, 0] },
        data: series.points.map((p) => [p.ts, p.counts[level] ?? 0]),
      })),
    });
    const ro = new ResizeObserver(() => chart.resize());
    ro.observe(ref.current);
    return () => {
      ro.disconnect();
      chart.dispose();
    };
  }, [series, levels]);

  return (
    <div
      ref={ref}
      style={{ height }}
      role="img"
      aria-label={`Event volume per ${series.bin_seconds}-second bin for levels ${levels.join(", ")}`}
    />
  );
}
