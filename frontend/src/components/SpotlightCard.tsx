import type { ReactNode } from "react";
import { useRef } from "react";

/** A surface with a soft red spotlight that follows the pointer (in the spirit of React Bits' Spotlight Card). */
export function SpotlightCard({
  children,
  className = "",
  ...rest
}: { children: ReactNode; className?: string } & React.HTMLAttributes<HTMLElement>) {
  const ref = useRef<HTMLElement>(null);
  return (
    <article
      ref={ref}
      onPointerMove={(e) => {
        const r = ref.current?.getBoundingClientRect();
        if (!r) return;
        ref.current?.style.setProperty("--x", `${e.clientX - r.left}px`);
        ref.current?.style.setProperty("--y", `${e.clientY - r.top}px`);
      }}
      className={`group/spot relative overflow-hidden rounded-2xl border border-line bg-white transition-[border-color,box-shadow] duration-300 hover:border-neutral-300 hover:shadow-[0_12px_40px_-12px_rgba(12,12,13,0.12)] ${className}`}
      {...rest}
    >
      <div
        aria-hidden
        className="pointer-events-none absolute inset-0 opacity-0 transition-opacity duration-300 group-hover/spot:opacity-100"
        style={{
          background:
            "radial-gradient(420px circle at var(--x, 50%) var(--y, 0%), rgba(226, 0, 21, 0.06), transparent 60%)",
        }}
      />
      <div className="relative">{children}</div>
    </article>
  );
}
