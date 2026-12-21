import { useEffect, useRef, useState } from "react"

/** True once the element first scrolls into view. */
export function useInView<T extends Element>(rootMargin = "0px 0px -12% 0px") {
  const ref = useRef<T>(null)
  const [inView, setInView] = useState(false)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (!("IntersectionObserver" in window)) {
      setInView(true)
      return
    }
    const io = new IntersectionObserver(
      ([entry]) => {
        // Blocks taller than the viewport (high zoom) never reach 15% visible, so half a viewport also counts.
        const tall = entry.intersectionRect.height >= 0.5 * (entry.rootBounds?.height ?? window.innerHeight)
        if (entry.isIntersecting && (tall || entry.intersectionRatio >= 0.15)) {
          setInView(true)
          io.disconnect()
        }
      },
      { rootMargin, threshold: [0, 0.15] },
    )
    io.observe(el)
    return () => io.disconnect()
  }, [rootMargin])
  return [ref, inView] as const
}

/**
 * Fades its content in when it scrolls into view. The styles (index.css, [data-reveal]) apply only under
 * prefers-reduced-motion: no-preference, so with reduced motion the content is simply there.
 */
export function Reveal({
  children,
  className,
  delay = 0,
  as: Comp = "div",
}: {
  children: React.ReactNode
  className?: string
  delay?: number
  as?: "div" | "li" | "section"
}) {
  const [ref, inView] = useInView<HTMLDivElement>()
  const [focused, setFocused] = useState(false)
  return (
    <Comp
      ref={ref as React.Ref<never>}
      data-reveal=""
      data-shown={inView || focused ? "" : undefined}
      style={{ "--reveal-delay": `${delay}ms` } as React.CSSProperties}
      className={className}
      onFocus={() => setFocused(true)}
    >
      {children}
    </Comp>
  )
}
