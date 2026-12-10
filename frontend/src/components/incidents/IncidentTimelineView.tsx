import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { api } from "../../api/client";
import type { IncidentRecovery, TimelineKind } from "../../api/types";
import { fmtTs } from "../../lib/format";
import { ErrorState, Loading } from "../StateViews";

const KIND_LABEL: Record<TimelineKind, string> = {
  incident_start: "start",
  alert: "alert",
  alerts_collapsed: "alerts",
  first_sign: "root cause",
  tier: "risk tier",
  tier_raised: "risk tier",
  expected_clear: "expected",
  incident_end: "end",
};

const KIND_TONE: Partial<Record<TimelineKind, string>> = {
  alert: "bg-red-50 text-red-700",
  alerts_collapsed: "bg-red-50 text-red-700",
  first_sign: "bg-violet-50 text-violet-700",
  tier: "bg-amber-50 text-amber-800",
  tier_raised: "bg-amber-50 text-amber-800",
  expected_clear: "bg-brand-50 text-brand-700",
};

const t = (ts: string) => Date.parse(ts);

export function RecoveryLine({ r }: { r: IncidentRecovery }) {
  if (r.median_min === null)
    return (
      <p className="text-xs text-neutral-500" data-testid="recovery">
        Expected time to clear: not enough earlier incidents ({r.earlier}) had
        ended when this one began.
      </p>
    );
  return (
    <p className="text-xs text-neutral-700" data-testid="recovery">
      <span className="font-medium">Expected time to clear:</span> earlier
      incidents ({r.basis}, {r.earlier}) lasted a median of{" "}
      <span className="tabular-nums font-medium">{r.median_min} min</span>{" "}
      (middle half {r.p25_min}–{r.p75_min} min; {r.long_earlier} of{" "}
      {r.earlier} lasted 30 min or more). This one lasted{" "}
      <span className="tabular-nums">{r.actual_min} min</span>. How long earlier
      incidents lasted, not a promise.
    </p>
  );
}

/** The incident's events in time order, with a replay that shows only what was known at each moment. */
export function IncidentTimelineView({
  datasetId,
  incidentId,
}: {
  datasetId: string;
  incidentId: string;
}) {
  const q = useQuery({
    queryKey: ["incident-timeline", datasetId, incidentId],
    queryFn: ({ signal }) =>
      api.incidentTimeline(datasetId, incidentId, signal),
  });
  // replay steps: every distinct time at which something became known
  const steps = useMemo(() => {
    if (!q.data) return [] as string[];
    const known = q.data.events
      .map((e) => e.known_at)
      .filter((k): k is string => k !== null);
    return [...new Set(known)].sort((a, b) => t(a) - t(b));
  }, [q.data]);
  const [step, setStep] = useState<number | null>(null); // null: show everything
  const [playing, setPlaying] = useState(false);
  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => {
      setStep((s) => {
        const next = (s ?? -1) + 1;
        if (next >= steps.length - 1) {
          setPlaying(false);
          return steps.length - 1;
        }
        return next;
      });
    }, 900);
    return () => clearInterval(id);
  }, [playing, steps.length]);

  if (q.isPending) return <Loading label="Loading timeline…" />;
  if (q.isError)
    return <ErrorState error={q.error} onRetry={() => q.refetch()} />;
  const tl = q.data;
  const now = step === null ? null : steps[step];
  const atEnd = step === null || step >= steps.length - 1;
  const visible = (known: string | null) =>
    now === null || (known === null ? atEnd : t(known) <= t(now));
  const shown = tl.events.filter((e) => visible(e.known_at)).length;

  return (
    <div className="space-y-2" data-testid="incident-timeline">
      <div className="flex flex-wrap items-center gap-2">
        <h4 className="text-xs font-medium text-neutral-700">
          Timeline and replay
        </h4>
        <button
          type="button"
          className="rounded border border-neutral-300 px-2 py-0.5 text-xs hover:bg-neutral-50"
          onClick={() => {
            if (playing) setPlaying(false);
            else {
              if (atEnd) setStep(0);
              setPlaying(true);
            }
          }}
        >
          {playing ? "Pause" : "Replay"}
        </button>
        {step !== null && (
          <button
            type="button"
            className="rounded px-2 py-0.5 text-xs text-neutral-500 hover:bg-neutral-50"
            onClick={() => {
              setPlaying(false);
              setStep(null);
            }}
          >
            Show all
          </button>
        )}
        <span
          className="text-xs tabular-nums text-neutral-500"
          data-testid="replay-clock"
        >
          {now === null
            ? `${tl.events.length} events`
            : `known at ${fmtTs(now)}: ${shown} of ${tl.events.length} events`}
        </span>
      </div>
      {steps.length > 1 && (
        <input
          type="range"
          aria-label="Replay time"
          className="w-full"
          min={0}
          max={steps.length - 1}
          value={step ?? steps.length - 1}
          onChange={(e) => {
            setPlaying(false);
            setStep(Number(e.target.value));
          }}
        />
      )}
      {tl.recovery && <RecoveryLine r={tl.recovery} />}
      <ol className="space-y-1 border-l border-neutral-200 pl-3 text-xs">
        {tl.events.map((e, i) => {
          const on = visible(e.known_at);
          return (
            <li
              key={`${e.kind}-${e.ts}-${i}`}
              className={on ? "" : "opacity-30"}
              data-known={on ? "yes" : "no"}
            >
              <span className="tabular-nums text-neutral-500">
                {fmtTs(e.ts)}
              </span>{" "}
              <span
                className={`rounded px-1 py-px text-[10px] font-medium ${KIND_TONE[e.kind] ?? "bg-neutral-100 text-neutral-600"}`}
              >
                {KIND_LABEL[e.kind]}
              </span>{" "}
              <span className="text-neutral-800">{e.title}</span>
              {e.known_at === null && (
                <span className="text-neutral-400"> · retrospective</span>
              )}
              {e.detail && (
                <div className="ml-1 text-neutral-500">{e.detail}</div>
              )}
            </li>
          );
        })}
      </ol>
      <p className="text-[11px] text-neutral-400">{tl.notes[1]}</p>
    </div>
  );
}
