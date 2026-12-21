import { useId } from "react";

/** The mark of this all-in-one version: the hexagon with a pulse line that the desktop window and its taskbar icon use too. */
export function BrandMark({ size = 32, className }: { size?: number; className?: string }) {
  const id = `tt-mark-${useId().replace(/[^\w-]/g, "")}`;   // a gradient id unique on the page, safe inside url()
  return (
    <svg viewBox="0 0 40 44" width={size} height={size * 1.1} aria-hidden className={className}>
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#00f0ff" />
          <stop offset=".5" stopColor="#6e5aff" />
          <stop offset="1" stopColor="#ff32be" />
        </linearGradient>
      </defs>
      <path d="M20 3 37 12.5v19L20 41 3 31.5v-19z" fill="#0c0c22" stroke={`url(#${id})`} strokeWidth="5" strokeLinejoin="round" />
      <path d="M10 23h5l4-10 4 17 3-7h4" fill="none" stroke="#f0ffff" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}
