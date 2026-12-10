import type { ReactNode } from "react";
import { InfoTip } from "./InfoTip";

/** A titled surface. The subtitle (method detail) sits behind an info tip instead of under the title. */
export function Panel({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="surface p-5">
      <header className="mb-4 flex items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <h2 className="text-[15px] font-semibold tracking-[-0.01em] text-ink">{title}</h2>
          {subtitle && <InfoTip label={`About ${title}`}>{subtitle}</InfoTip>}
        </div>
        {actions}
      </header>
      {children}
    </section>
  );
}
