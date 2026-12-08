import type { ReactNode } from "react";

/** A quiet "i" that reveals an explanation on hover or keyboard focus; the text stays in the document. */
export function InfoTip({ children, label = "About this" }: { children: ReactNode; label?: string }) {
  return (
    <span className="group/tip relative inline-flex align-middle">
      <button
        type="button"
        aria-label={label}
        className="grid size-4 place-items-center rounded-full border border-neutral-300 text-[9px] leading-none font-semibold text-neutral-400 transition-colors group-hover/tip:border-ink group-hover/tip:text-ink"
      >
        i
      </button>
      <span
        role="tooltip"
        className="pointer-events-none absolute hidden top-6 left-1/2 z-30 w-72 -translate-x-1/2 rounded-lg bg-ink px-3 py-2 text-left text-xs leading-relaxed font-normal tracking-normal text-neutral-200 normal-case shadow-xl group-focus-within/tip:block group-hover/tip:block"
      >
        {children}
      </span>
    </span>
  );
}
