import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../../api/client";
import type { TemplateInfo, TemplateSort } from "../../api/types";
import { fmtInt, fmtPct, fmtTs, sortLevels } from "../../lib/format";
import { EmptyState, ErrorState, Loading } from "../StateViews";

const PAGE = 25;

export function TemplatesTable({ datasetId }: { datasetId: string }) {
  const [draft, setDraft] = useState("");
  const [q, setQ] = useState("");
  const [sort, setSort] = useState<TemplateSort>("count");
  const [offset, setOffset] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const page = useQuery({
    queryKey: ["templates", datasetId, q, sort, offset],
    queryFn: ({ signal }) => api.templates(datasetId, { q, sort, limit: PAGE, offset }, signal),
    placeholderData: keepPreviousData,
  });

  return (
    <div className="space-y-3">
      <form
        className="flex flex-wrap items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          setQ(draft.trim());
          setOffset(0);
        }}
      >
        <label className="text-xs text-neutral-600">
          Search templates
          <input
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="text or id, e.g. spawn or T12"
            className="mt-1 block w-64 rounded-md border border-neutral-300 px-2 py-1 text-sm"
          />
        </label>
        <button type="submit" className="rounded-md bg-brand-600 px-3 py-1.5 text-sm text-white hover:bg-brand-700">
          Search
        </button>
        <label className="text-xs text-neutral-600">
          Sort
          <select
            value={sort}
            onChange={(e) => {
              setSort(e.target.value as TemplateSort);
              setOffset(0);
            }}
            className="mt-1 block rounded-md border border-neutral-300 px-2 py-1 text-sm"
          >
            <option value="count">Most frequent</option>
            <option value="rarity">Rarest</option>
            <option value="first_seen">First seen</option>
          </select>
        </label>
      </form>
      {page.isPending && <Loading label="Loading templates…" />}
      {page.isError && <ErrorState error={page.error} onRetry={() => page.refetch()} />}
      {page.data && page.data.total === 0 && <EmptyState title="No templates match this search" />}
      {page.data && page.data.total > 0 && (
        <>
          <div className="overflow-x-auto rounded-xl border border-line bg-white">
            <table className="w-full text-left text-sm" data-testid="templates-table">
              <thead className="bg-neutral-50 text-xs text-neutral-500">
                <tr>
                  <th className="px-3 py-2 font-medium">ID</th>
                  <th className="px-3 py-2 font-medium">Template</th>
                  <th className="px-3 py-2 text-right font-medium">Events</th>
                  <th className="px-3 py-2 text-right font-medium">Share</th>
                  <th className="hidden px-3 py-2 font-medium lg:table-cell">Levels</th>
                  <th className="hidden px-3 py-2 font-medium md:table-cell">First seen</th>
                </tr>
              </thead>
              <tbody>
                {page.data.items.map((t) => (
                  <Row key={t.template_id} t={t} active={selected === t.template_id} onSelect={setSelected} />
                ))}
              </tbody>
            </table>
          </div>
          <div className="flex items-center justify-between text-xs text-neutral-600">
            <span>
              {fmtInt(offset + 1)}–{fmtInt(Math.min(offset + PAGE, page.data.total))} of {fmtInt(page.data.total)}
            </span>
            <span className="flex gap-2">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE))}
                className="rounded border border-neutral-300 px-2 py-1 disabled:opacity-40"
              >
                Previous
              </button>
              <button
                type="button"
                disabled={offset + PAGE >= page.data.total}
                onClick={() => setOffset(offset + PAGE)}
                className="rounded border border-neutral-300 px-2 py-1 disabled:opacity-40"
              >
                Next
              </button>
            </span>
          </div>
        </>
      )}
      {selected && <TemplateDetailPanel datasetId={datasetId} templateId={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}

function Row({ t, active, onSelect }: { t: TemplateInfo; active: boolean; onSelect: (id: string) => void }) {
  return (
    <tr className={`border-t border-neutral-100 ${active ? "bg-neutral-100/70 shadow-[inset_2px_0_0_var(--color-brand-600)]" : "hover:bg-neutral-50"}`}>
      <td className="px-3 py-1.5 align-top">
        <button
          type="button"
          onClick={() => onSelect(t.template_id)}
          className="font-mono text-xs text-brand-700 underline-offset-2 hover:underline"
          aria-label={`Show template ${t.template_id}`}
        >
          {t.template_id}
        </button>
      </td>
      <td className="max-w-xl px-3 py-1.5 align-top font-mono text-xs break-all text-neutral-800">{t.template || "(empty message)"}</td>
      <td className="px-3 py-1.5 text-right align-top tabular-nums">{fmtInt(t.event_count)}</td>
      <td className="px-3 py-1.5 text-right align-top tabular-nums text-neutral-600">{fmtPct(t.share, 2)}</td>
      <td className="hidden px-3 py-1.5 align-top text-xs text-neutral-600 lg:table-cell">
        {sortLevels(Object.keys(t.levels))
          .map((l) => `${l} ${fmtInt(t.levels[l] ?? 0)}`)
          .join(" · ")}
      </td>
      <td className="hidden px-3 py-1.5 align-top text-xs whitespace-nowrap text-neutral-600 md:table-cell">
        {fmtTs(t.first_ts)}
      </td>
    </tr>
  );
}

function TemplateDetailPanel({ datasetId, templateId, onClose }: { datasetId: string; templateId: string; onClose: () => void }) {
  const q = useQuery({
    queryKey: ["template", datasetId, templateId],
    queryFn: ({ signal }) => api.template(datasetId, templateId, signal),
  });
  return (
    <section className="rounded-lg border border-brand-200 bg-white p-4" aria-label={`Template ${templateId}`} data-testid="template-detail">
      <div className="flex items-start justify-between gap-2">
        <h3 className="font-semibold text-ink">Template {templateId}</h3>
        <button type="button" onClick={onClose} className="text-xs text-neutral-500 hover:text-neutral-800">
          Close
        </button>
      </div>
      {q.isPending && <Loading label="Loading template…" />}
      {q.isError && <ErrorState error={q.error} onRetry={() => q.refetch()} />}
      {q.data && (
        <div className="mt-2 space-y-3 text-sm">
          <p className="rounded bg-neutral-50 p-2 font-mono text-xs break-all">{q.data.template.template}</p>
          <p className="text-xs text-neutral-600">
            {fmtInt(q.data.template.event_count)} events ({fmtPct(q.data.template.share, 2)} of mined events) · first{" "}
            {fmtTs(q.data.template.first_ts)} · last {fmtTs(q.data.template.last_ts)}
          </p>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <caption className="mb-1 text-left text-neutral-500">
                Evidence: the first {q.data.samples.length} events with this template (source file and line)
              </caption>
              <thead className="text-neutral-500">
                <tr>
                  <th className="py-1 pr-2 font-medium">event_seq</th>
                  <th className="py-1 pr-2 font-medium">Time</th>
                  <th className="py-1 pr-2 font-medium">Level</th>
                  <th className="py-1 pr-2 font-medium">Source</th>
                  <th className="py-1 font-medium">Message</th>
                </tr>
              </thead>
              <tbody>
                {q.data.samples.map((s) => (
                  <tr key={s.event_seq} className="border-t border-neutral-100 align-top">
                    <td className="py-1 pr-2 tabular-nums">{s.event_seq}</td>
                    <td className="py-1 pr-2 whitespace-nowrap">{fmtTs(s.ts)}</td>
                    <td className="py-1 pr-2">{s.level ?? "—"}</td>
                    <td className="py-1 pr-2 whitespace-nowrap">
                      {s.source_file}:{s.line_no}
                    </td>
                    <td className="py-1 font-mono break-all">{s.message}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </section>
  );
}
