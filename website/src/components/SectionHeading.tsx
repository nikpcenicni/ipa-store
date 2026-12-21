import { cn } from "@/cn"

export function SectionHeading({
  id,
  overline,
  children,
  intro,
  className,
}: {
  id: string
  overline: string
  children: React.ReactNode
  intro?: string
  className?: string
}) {
  return (
    <div className={cn("mb-10 max-w-3xl", className)}>
      <p className="eyebrow mb-3" aria-hidden="true">
        {overline}
      </p>
      <h2 id={id} className="text-4xl leading-[1.1] tracking-[-0.03em] text-balance sm:text-5xl">
        {children}
      </h2>
      {intro && <p className="mt-4 text-lg text-pretty text-muted-foreground">{intro}</p>}
    </div>
  )
}
