import { ArrowRight, RefreshCw } from "lucide-react"
import { Reveal, useInView } from "@/components/Reveal"
import { SectionHeading } from "@/components/SectionHeading"
import { cn, focus } from "@/cn"
import { steps, type StepTone } from "@/content"

const tone: Record<StepTone, string> = {
  accent: "bg-accent-soft text-accent-text",
  warn: "bg-warn-soft text-warn",
  ok: "bg-ok-soft text-ok",
}

export function HowItWorks() {
  const [line, inView] = useInView<HTMLDivElement>()
  return (
    <section id="how" aria-labelledby="how-title" className="border-y border-border bg-card/60">
      <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8 md:py-24">
        <Reveal>
          <SectionHeading
            id="how-title"
            overline="How it works"
            intro="Ad Hoc apps only install on devices listed in your provisioning profile. The store runs that loop for you, from a new iPhone to an installed app."
          >
            From sign-in to installed in five steps
          </SectionHeading>
        </Reveal>

        {/* The line the steps sit on (wide screens), with a dot that runs along it once. */}
        <div ref={line} aria-hidden="true" className="relative mx-[10%] mb-6 hidden h-0.5 rounded-full bg-border lg:block">
          {inView && <span className="flow-dot brand-gradient absolute -top-[5px] size-3 -translate-x-1/2 rounded-full shadow-[0_0_0_4px_var(--accent-soft)]" />}
        </div>

        <ol role="list" className="grid gap-4 lg:grid-cols-5">
          {steps.map((s, i) => (
            <Reveal as="li" key={s.title} delay={i * 90} className="min-w-0">
              <div className="flex h-full flex-col rounded-card border border-border bg-background p-5">
                <div className="flex items-center justify-between gap-2">
                  <span aria-hidden="true" className="brand-gradient grid size-9 place-items-center rounded-full text-[15px] font-bold text-white">
                    {i + 1}
                  </span>
                  <span className={cn("rounded-full px-2.5 py-1 text-[12px] font-semibold", tone[s.tone])}>{s.who}</span>
                </div>
                <h3 className="mt-4 text-lg tracking-[-0.01em]">
                  <span className="sr-only">Step {i + 1}: </span>
                  {s.title}
                </h3>
                <p className="mt-2 flex-1 text-[15px] leading-relaxed text-muted-foreground">{s.text}</p>
                <a
                  href={s.link}
                  className={cn(focus, "mt-3 inline-flex min-h-11 items-center gap-1.5 self-start rounded-sm text-[15px] font-semibold text-accent hover:underline")}
                >
                  Learn more<span className="sr-only"> about {s.title.toLowerCase()}</span>
                  <ArrowRight aria-hidden="true" className="size-4" />
                </a>
              </div>
            </Reveal>
          ))}
        </ol>

        <Reveal className="mt-8">
          <p className="flex gap-3 rounded-card border border-accent/30 bg-accent-soft p-5 text-[15px] leading-relaxed text-foreground">
            <RefreshCw aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-accent-text" />
            <span>
              <strong>Why everything is re-signed.</strong> The provisioning profile embeds the device list, so an app
              signed with an older profile won't install on a newly added iPhone. Approving a device always re-signs every
              published app, and <strong>Re-sign all apps</strong> is there whenever you replace the profile by hand.
            </span>
          </p>
        </Reveal>
      </div>
    </section>
  )
}
