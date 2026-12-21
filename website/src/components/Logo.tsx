import { useId } from "react"

/** The store's logo (frontend/public/favicon.svg) inline, so it scales and needs no request. */
export function Logo({ className }: { className?: string }) {
  const id = useId()
  return (
    <svg viewBox="0 0 64 64" aria-hidden="true" className={className}>
      <defs>
        <linearGradient id={id} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#5a86ff" />
          <stop offset="1" stopColor="#2140c4" />
        </linearGradient>
      </defs>
      <rect width="64" height="64" rx="15" fill={`url(#${id})`} />
      <g fill="#fff">
        <rect x="13" y="13" width="17" height="17" rx="5" />
        <rect x="34" y="13" width="17" height="17" rx="5" />
        <rect x="13" y="34" width="17" height="17" rx="5" />
      </g>
      <g fill="none" stroke="#fff" strokeWidth="3.4" strokeLinecap="round" strokeLinejoin="round">
        <path d="M42.5 34.5v10M38 40.5l4.5 4.5 4.5-4.5" />
        <path d="M35.5 45.5v2.5a2.5 2.5 0 0 0 2.5 2.5h9a2.5 2.5 0 0 0 2.5-2.5v-2.5" />
      </g>
    </svg>
  )
}
