import { ArrowRight, CheckCircle2, Sparkles } from "lucide-react"
import { Reveal } from "@/components/Reveal"
import { SectionHeading } from "@/components/SectionHeading"
import { cn, focus } from "@/cn"
import { doc } from "@/content"
import site from "virtual:site"

const status = (note: string, done: number, total: number) =>
  total > 0 && done === total ? "Done" : note ? note[0].toUpperCase() + note.slice(1) : done > 0 ? "In progress" : "Planned"

export function Roadmap() {
  return (
    <section id="roadmap" aria-labelledby="roadmap-title" className="mx-auto max-w-6xl px-5 py-16 sm:px-8 md:py-24">
      <Reveal>
        <SectionHeading id="roadmap-title" overline="Roadmap" intro="Read straight from ROADMAP.md and CHANGELOG.md when the site is built, so it's never out of date.">
          Where it's going
        </SectionHeading>
      </Reveal>
      <div className="grid gap-8 lg:grid-cols-[1.3fr_0.7fr]">
        <ol role="list" className="space-y-3">
          {site.milestones.map((m, i) => {
            const pct = m.total ? Math.round((m.done / m.total) * 100) : 0
            const label = status(m.note, m.done, m.total)
            return (
              <Reveal as="li" key={m.title} delay={i * 60}>
                <div className="rounded-card border border-border bg-card p-5">
                  <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
                    <h3 className="text-lg tracking-[-0.01em]">{m.title[0].toUpperCase() + m.title.slice(1)}</h3>
                    <span
                      className={cn(
                        "rounded-full px-2.5 py-1 text-[12px] font-semibold",
                        label === "Done" ? "bg-ok-soft text-ok" : label === "Next" || label === "In progress" ? "bg-accent-soft text-accent-text" : "bg-border-soft text-muted-foreground",
                      )}
                    >
                      {label}
                    </span>
                  </div>
                  <div
                    role="progressbar"
                    aria-label={`${m.title}: ${m.done} of ${m.total} done`}
                    aria-valuemin={0}
                    aria-valuemax={m.total}
                    aria-valuenow={m.done}
                    className="mt-3 h-2 overflow-hidden rounded-full bg-border-soft"
                  >
                    <div className={cn("h-full rounded-full", pct === 100 ? "bg-ok" : "brand-gradient")} style={{ width: `${Math.max(pct, 2)}%` }} />
                  </div>
                  <p className="mt-2 text-[14px] text-muted-foreground">
                    {m.done} of {m.total} done
                  </p>
                </div>
              </Reveal>
            )
          })}
          <li>
            <a href={doc("roadmap")} className={cn(focus, "inline-flex min-h-11 items-center gap-1.5 rounded-sm font-semibold text-accent hover:underline")}>
              The full roadmap, with known gaps
              <ArrowRight aria-hidden="true" className="size-4" />
            </a>
          </li>
        </ol>

        {site.release && (
          <Reveal delay={120}>
            <div className="rounded-card border border-border bg-card p-6 lg:sticky lg:top-24">
              <p className="eyebrow flex items-center gap-2">
                <Sparkles aria-hidden="true" className="size-4" />
                New in {site.release.version}
              </p>
              <ul role="list" className="mt-4 space-y-3">
                {site.highlights.map((h) => (
                  <li key={h} className="flex gap-2.5">
                    <CheckCircle2 aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-ok" />
                    {h}
                  </li>
                ))}
              </ul>
              <a href={doc("changelog")} className={cn(focus, "mt-5 inline-flex min-h-11 items-center gap-1.5 rounded-sm font-semibold text-accent hover:underline")}>
                Read the changelog
                <ArrowRight aria-hidden="true" className="size-4" />
              </a>
            </div>
          </Reveal>
        )}
      </div>
    </section>
  )
}
