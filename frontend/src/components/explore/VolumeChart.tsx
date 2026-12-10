import { BarChart } from "echarts/charts";
import { DataZoomComponent, GridComponent, TooltipComponent } from "echarts/components";
import * as echarts from "echarts/core";
import { CanvasRenderer } from "echarts/renderers";
import { useEffect, useMemo, useRef } from "react";
import type { VolumeSeries } from "../../api/types";
import { CHART, chartTooltip, fmtInt, LEVEL_COLORS, sortLevels } from "../../lib/format";

echarts.use([BarChart, GridComponent, TooltipComponent, DataZoomComponent, CanvasRenderer]);

const PANEL = 58;
const GAP = 18;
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
    const axisLabel = { color: CHART.muted, fontSize: 10.5, fontFamily: CHART.font };
    const n = levels.length;
    chart.setOption({
      animation: false,
      textStyle: { fontFamily: CHART.font },
      grid: levels.map((_, i) => ({ left: 104, right: 16, top: TOP + i * (PANEL + GAP), height: PANEL })),
      xAxis: levels.map((_, i) => ({
        type: "time",
        gridIndex: i,
        axisLabel: { ...axisLabel, show: i === n - 1 },
        axisTick: { show: i === n - 1 },
        axisLine: { lineStyle: { color: CHART.axis } },
        splitLine: { show: false },
      })),
      yAxis: levels.map((level, i) => ({
        type: "value",
        gridIndex: i,
        name: level === "NONE" ? "No level" : level,
        nameLocation: "middle",
        nameGap: 64,
        nameRotate: 0,
        nameTextStyle: { color: CHART.text, fontSize: 10.5, fontWeight: 600, align: "right", padding: [0, 0, 0, 0] },
        splitNumber: 2,
        axisLabel: { ...axisLabel, formatter: (v: number) => (v >= 1000 ? `${v / 1000}k` : String(v)) },
        splitLine: { lineStyle: { color: CHART.grid, type: "dashed" } },
      })),
      dataZoom: [
        { type: "inside", xAxisIndex: levels.map((_, i) => i) },
        {
          type: "slider",
          xAxisIndex: levels.map((_, i) => i),
          height: 16,
          bottom: 6,
          borderColor: "transparent",
          backgroundColor: CHART.grid,
          fillerColor: "rgba(12,12,13,0.06)",
          handleStyle: { color: "#fff", borderColor: CHART.brand },
          moveHandleStyle: { color: CHART.brand },
          dataBackground: { lineStyle: { color: CHART.muted }, areaStyle: { color: CHART.axis } },
          textStyle: { color: CHART.muted, fontSize: 10 },
        },
      ],
      axisPointer: { link: [{ xAxisIndex: "all" }] },
      tooltip: {
        ...chartTooltip,
        trigger: "axis",
        axisPointer: { type: "line", lineStyle: { color: CHART.ink, width: 1 } },
        formatter: (params: { value: [string, number]; seriesName: string }[]) => {
          const p = params[0];
          if (!p) return "";
          const ts = p.value[0].replace("T", " ");
          const point = series.points.find((x) => x.ts === p.value[0]);
          const rows = levels
            .map((l) => `<tr><td style="padding-right:16px;color:#a1a1aa"><span style="display:inline-block;width:6px;height:6px;border-radius:2px;margin-right:6px;background:${LEVEL_COLORS[l] ?? CHART.muted}"></span>${l}</td><td style="text-align:right">${fmtInt(point?.counts[l] ?? 0)}</td></tr>`)
            .join("");
          return `<div style="font-size:12px"><b>${ts}</b> <span style="color:#a1a1aa">+${series.bin_seconds}s bin</span><table style="margin-top:4px">${rows}</table></div>`;
        },
      },
      series: levels.map((level, i) => ({
        name: level,
        type: "bar",
        xAxisIndex: i,
        yAxisIndex: i,
        large: series.points.length > 2000,
        barMaxWidth: 3,
        itemStyle: { color: LEVEL_COLORS[level] ?? CHART.muted },
        emphasis: { itemStyle: { color: CHART.ink } },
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
