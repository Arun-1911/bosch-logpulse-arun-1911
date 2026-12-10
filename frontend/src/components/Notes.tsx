import type { ReactNode } from "react";

/** Method notes and caveats: kept on the page (they qualify the numbers) but collapsed by default. */
export function Notes({ title = "Method notes", children }: { title?: string; children: ReactNode }) {
  return (
    <details className="notes">
      <summary>{title}</summary>
      <ul>{children}</ul>
    </details>
  );
}
