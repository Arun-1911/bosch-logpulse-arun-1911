import { Link } from "react-router";
import type { AdvisorAnswer, Citation } from "../../api/types";

const CITE_RE = /\[([a-z_]+):([^\]\s]+)\]/g;

/** Where a cited item can be inspected in the dashboard (undefined: no page shows it on its own). */
export function citationHref(
  c: Pick<Citation, "kind" | "ref">,
  ds: string,
): string | undefined {
  const q = `?ds=${encodeURIComponent(ds)}`;
  const incident = c.ref.match(/^INC-\d+/)?.[0];
  switch (c.kind) {
    case "incident":
    case "hypothesis":
    case "recommendation":
      return incident
        ? `/root-cause${q}&incident=${incident}`
        : `/root-cause${q}`;
    case "anomaly":
    case "event":
    case "session":
    case "metric":
      return `/anomalies${q}`;
    case "template":
      return `/explore${q}`;
    case "forecast":
    case "precursor":
      return `/risk${q}`;
    case "artifact":
      if (c.ref.startsWith("prediction")) return `/risk${q}`;
      if (c.ref.startsWith("rca")) return `/root-cause${q}`;
      if (c.ref.startsWith("correlation")) return `/incidents${q}`;
      if (c.ref.startsWith("detection")) return `/anomalies${q}`;
      return `/explore${q}`;
  }
}

function shortRef(ref: string): string {
  return ref.length > 22 ? `${ref.slice(0, 20)}…` : ref;
}

function Chip({
  id,
  citation,
  ds,
}: {
  id: string;
  citation?: Citation;
  ds: string;
}) {
  if (!citation) {
    return (
      <span
        className="mx-0.5 inline-block rounded bg-red-50 px-1 text-[11px] text-red-700 line-through ring-1 ring-red-200"
        title="Not returned by any tool for this answer"
        data-testid="invalid-citation"
      >
        {id}
      </span>
    );
  }
  const href = citationHref(citation, ds);
  const cls =
    "mx-0.5 inline-block rounded bg-neutral-100 px-1 font-mono text-[10.5px] text-neutral-700 ring-1 ring-neutral-200 hover:ring-brand-600";
  const text = `${citation.kind} ${shortRef(citation.ref)}`;
  return href ? (
    <Link
      to={href}
      className={`${cls} hover:bg-brand-100`}
      title={citation.label}
      data-testid="citation"
    >
      {text}
    </Link>
  ) : (
    <span className={cls} title={citation.label} data-testid="citation">
      {text}
    </span>
  );
}

function Line({
  text,
  cites,
  ds,
}: {
  text: string;
  cites: Map<string, Citation>;
  ds: string;
}) {
  const parts: React.ReactNode[] = [];
  let last = 0;
  for (const m of text.matchAll(CITE_RE)) {
    const idx = m.index ?? 0;
    if (idx > last) parts.push(...bold(text.slice(last, idx), idx));
    const id = `${m[1]}:${m[2]}`;
    parts.push(
      <Chip key={`${id}-${idx}`} id={id} citation={cites.get(id)} ds={ds} />,
    );
    last = idx + m[0].length;
  }
  if (last < text.length) parts.push(...bold(text.slice(last), last));
  return <>{parts}</>;
}

/** Plain text with **bold** spans (some models emphasise despite the prompt). */
function bold(text: string, key: number): React.ReactNode[] {
  return text
    .split(/\*\*(.+?)\*\*/g)
    .map((t, i) =>
      i % 2 ? <strong key={`b-${key}-${i}`}>{t}</strong> : t,
    );
}

/** Answer text: lines starting with "- ", "• " or "* " become list items; citation markers become chips. */
export function AnswerText({ answer }: { answer: AdvisorAnswer }) {
  const cites = new Map(answer.citations.map((c) => [c.id, c]));
  const blocks: React.ReactNode[] = [];
  let items: string[] = [];
  const flush = () => {
    if (items.length) {
      blocks.push(
        <ul key={`ul-${blocks.length}`} className="list-disc space-y-1 pl-5">
          {items.map((t, i) => (
            <li key={i}>
              <Line text={t} cites={cites} ds={answer.dataset_id} />
            </li>
          ))}
        </ul>,
      );
      items = [];
    }
  };
  for (const raw of answer.answer.split("\n")) {
    const line = raw.trim();
    if (!line) continue;
    const bullet = /^(?:- |• |\* )/.exec(line);
    if (bullet) {
      items.push(line.slice(bullet[0].length));
      continue;
    }
    flush();
    blocks.push(
      <p key={`p-${blocks.length}`}>
        <Line text={line} cites={cites} ds={answer.dataset_id} />
      </p>,
    );
  }
  flush();
  return (
    <div className="space-y-2 text-sm leading-relaxed text-neutral-800">
      {blocks}
    </div>
  );
}

function GroundingBadge({ answer }: { answer: AdvisorAnswer }) {
  const g = answer.grounding;
  if (g.passed && answer.refused) {
    return (
      <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-800 ring-1 ring-emerald-200">
        ✓ makes no claims
      </span>
    );
  }
  if (g.passed) {
    return (
      <span className="rounded bg-emerald-50 px-1.5 py-0.5 text-[11px] font-medium text-emerald-800 ring-1 ring-emerald-200">
        ✓ grounded · {g.cited} citation{g.cited === 1 ? "" : "s"}
      </span>
    );
  }
  return (
    <span className="rounded bg-red-50 px-1.5 py-0.5 text-[11px] font-medium text-red-800 ring-1 ring-red-200">
      ⚠ not verified
    </span>
  );
}

export function AnswerCard({ answer }: { answer: AdvisorAnswer }) {
  const g = answer.grounding;
  return (
    <article
      className="rounded-xl border border-line bg-white p-4"
      data-testid="answer"
    >
      <p className="text-sm font-medium text-ink">{answer.question}</p>
      <div className="mt-1 mb-3 flex flex-wrap items-center gap-2 text-[11px] text-neutral-500">
        <span>
          {answer.mode === "offline"
            ? "Offline advisor"
            : `${answer.mode === "claude" ? "Claude" : "Groq"} (${answer.model})`}
        </span>
        <GroundingBadge answer={answer} />
        {answer.revisions > 0 && (
          <span data-testid="revisions">
            rewritten{" "}
            {answer.revisions === 1 ? "once" : `${answer.revisions} times`}{" "}
            after failing the check
          </span>
        )}
        {answer.refused && (
          <span className="rounded bg-neutral-100 px-1.5 py-0.5 font-medium text-neutral-700 ring-1 ring-neutral-200">
            declined: not in the stored results
          </span>
        )}
        <span>{answer.duration_s.toFixed(1)} s</span>
      </div>
      {answer.fallback_reason && (
        <p className="mb-2 text-xs text-amber-800">{answer.fallback_reason}.</p>
      )}
      <AnswerText answer={answer} />
      {!g.passed && (
        <ul
          className="mt-3 space-y-0.5 rounded bg-red-50 p-2 text-xs text-red-800"
          data-testid="grounding-issues"
        >
          {g.invalid_citations.length > 0 && (
            <li>
              Cited items no tool returned: {g.invalid_citations.join(", ")}
            </li>
          )}
          {g.unsupported_numbers.length > 0 && (
            <li>
              Numbers not found in any tool result:{" "}
              {g.unsupported_numbers.join(", ")}
            </li>
          )}
          {g.uncited && <li>The answer cites nothing.</li>}
        </ul>
      )}
      <details className="mt-3 text-xs text-neutral-600">
        <summary className="cursor-pointer font-medium text-ink hover:text-brand-700">
          Sources ({answer.citations.length}) and tools (
          {answer.tool_calls.length})
        </summary>
        <ul className="mt-1 space-y-0.5">
          {answer.citations.map((c) => (
            <li key={c.id} className="break-all">
              <span className="text-neutral-400">{c.id}</span> {c.label}{" "}
              <span className="text-neutral-400">(from {c.tool})</span>
            </li>
          ))}
        </ul>
        <ul className="mt-2 space-y-0.5 border-t border-neutral-100 pt-2">
          {answer.tool_calls.map((t, i) => (
            <li key={i} className="break-all">
              <code>
                {t.tool}(
                {Object.keys(t.input).length ? JSON.stringify(t.input) : ""})
              </code>{" "}
              {t.ok ? "" : "error: "}
              {t.summary}
            </li>
          ))}
        </ul>
      </details>
    </article>
  );
}
