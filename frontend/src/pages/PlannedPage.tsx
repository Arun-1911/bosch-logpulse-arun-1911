import { EmptyState } from "../components/StateViews";

/** Placeholder for views whose backend does not exist yet. Shows no data, by design. */
export function PlannedPage({ title, phase, description }: { title: string; phase: string; description: string }) {
  return (
    <section className="space-y-6">
      <h1 className="text-2xl font-semibold text-slate-900">{title}</h1>
      <EmptyState title={`Not implemented yet (${phase})`}>
        <p>{description}</p>
        <p className="mt-2">This view will only show results computed by the backend.</p>
      </EmptyState>
    </section>
  );
}
