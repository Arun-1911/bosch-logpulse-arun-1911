import { useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api/client";
import type { AdvisorAnswer, AdvisorMode } from "../api/types";
import { AnswerCard } from "../components/advisor/AnswerCard";
import { DatasetTabs, useIngestedDataset } from "../components/DatasetTabs";
import { EmptyState, ErrorState, Loading } from "../components/StateViews";

const SUGGESTIONS = [
  "Give me a summary",
  "What are the worst incidents?",
  "What caused them?",
  "What should we do?",
  "What is the risk right now?",
  "How long do incidents take to clear?",
  "How accurate is the root-cause analysis?",
];

export function AdvisorPage() {
  const { datasets, ingested, current, select } = useIngestedDataset();
  return (
    <section className="space-y-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="page-title">AI advisor</h1>
          <p className="page-lede">Answers from stored results only, cited and checked.</p>
        </div>
        <DatasetTabs ingested={ingested} current={current} onSelect={select} />
      </header>
      {datasets.isPending && <Loading label="Loading datasets…" />}
      {datasets.isError && (
        <ErrorState error={datasets.error} onRetry={() => datasets.refetch()} />
      )}
      {datasets.data && ingested.length === 0 && (
        <EmptyState title="No dataset ingested yet" />
      )}
      {current && <Conversation key={current} datasetId={current} />}
    </section>
  );
}

function Conversation({ datasetId }: { datasetId: string }) {
  const status = useQuery({
    queryKey: ["advisor-status"],
    queryFn: ({ signal }) => api.advisorStatus(signal),
  });
  const [question, setQuestion] = useState("");
  const [mode, setMode] = useState<AdvisorMode>("auto");
  const [answers, setAnswers] = useState<AdvisorAnswer[]>([]);
  const ask = useMutation({
    mutationFn: (q: string) => api.advisorAsk(datasetId, q, mode),
    onSuccess: (a) => {
      setAnswers((prev) => [...prev, a]);
      setQuestion("");
    },
  });
  const submit = (q: string) => {
    const text = q.trim();
    if (text.length >= 3 && !ask.isPending) ask.mutate(text);
  };

  return (
    <div className="space-y-4" data-testid={`advisor-${datasetId}`}>
      {status.data && (
        <p className="text-xs text-neutral-500" data-testid="advisor-status">
          {status.data.default_mode === "claude"
            ? `Claude advisor available (${status.data.model}); questions use it unless you pick another mode.`
            : status.data.default_mode === "groq"
              ? `Groq advisor available (${status.data.groq_model}); questions use it unless you pick another mode.`
              : "No model API configured: answers come from the deterministic offline advisor, which handles a fixed set of question types."}{" "}
          Each question is answered on its own, for this dataset only.
        </p>
      )}
      {answers.map((a, i) => (
        <AnswerCard key={`${a.generated_at}-${i}`} answer={a} />
      ))}
      {ask.isPending && <Loading label="Answering from stored results…" />}
      {ask.isError && (
        <ErrorState error={ask.error} onRetry={() => submit(question)} />
      )}
      <form
        className="space-y-3 rounded-2xl border border-line bg-white p-4 shadow-[0_8px_30px_-16px_rgba(12,12,13,0.15)] transition-shadow focus-within:border-neutral-300 focus-within:shadow-[0_12px_40px_-12px_rgba(12,12,13,0.18)]"
        onSubmit={(e) => {
          e.preventDefault();
          submit(question);
        }}
      >
        <label htmlFor="advisor-question" className="sr-only">
          Question
        </label>
        <textarea
          id="advisor-question"
          rows={2}
          maxLength={1000}
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              submit(question);
            }
          }}
          placeholder="Ask about incidents, root causes, risk or accuracy, e.g. Why did INC-0003 happen?"
          className="w-full resize-y border-0 bg-transparent p-1 text-[15px] placeholder:text-neutral-400 focus:outline-none"
        />
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex flex-wrap gap-1">
            {SUGGESTIONS.map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => submit(s)}
                disabled={ask.isPending}
                className="rounded-full border border-line px-3 py-1 text-xs text-neutral-600 transition-colors hover:border-ink hover:text-ink disabled:opacity-50"
              >
                {s}
              </button>
            ))}
          </div>
          <div className="flex items-center gap-2">
            <label className="text-xs text-neutral-500" htmlFor="advisor-mode">
              Mode
            </label>
            <select
              id="advisor-mode"
              value={mode}
              onChange={(e) => setMode(e.target.value as AdvisorMode)}
              className="rounded-full border border-line px-2 py-1 text-xs"
            >
              <option value="auto">Auto</option>
              <option value="offline">Offline</option>
              <option value="claude">Claude</option>
              <option value="groq">Groq</option>
            </select>
            <button
              type="submit"
              disabled={ask.isPending || question.trim().length < 3}
              className="rounded-full bg-brand-600 px-5 py-1.5 text-sm font-medium text-white shadow-[0_6px_16px_-6px_rgba(226,0,21,0.6)] transition-colors hover:bg-brand-700 disabled:opacity-50 disabled:shadow-none"
            >
              Ask
            </button>
          </div>
        </div>
      </form>
    </div>
  );
}
