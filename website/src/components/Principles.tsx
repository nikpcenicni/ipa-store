import { ShieldCheck } from "lucide-react"
import { Reveal } from "@/components/Reveal"
import { SectionHeading } from "@/components/SectionHeading"
import { cn, focus } from "@/cn"
import { doc, principles } from "@/content"

export function Principles() {
  return (
    <section id="principles" aria-labelledby="principles-title" className="border-y border-border bg-card/60">
      <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8 md:py-24">
        <Reveal>
          <SectionHeading id="principles-title" overline="Principles" intro="A few rules the project never bends, so the store stays inside what Apple's Ad Hoc distribution allows.">
            Built the honest way
          </SectionHeading>
        </Reveal>
        <ul role="list" className="grid gap-4 sm:grid-cols-2">
          {principles.map((p, i) => (
            <Reveal as="li" key={p.title} delay={(i % 2) * 90}>
              <div className="flex h-full gap-4 rounded-card border border-border bg-background p-6">
                <ShieldCheck aria-hidden="true" className="mt-0.5 size-6 shrink-0 text-accent" />
                <div>
                  <h3 className="text-lg tracking-[-0.01em]">{p.title}</h3>
                  <p className="mt-1.5 text-muted-foreground">{p.text}</p>
                </div>
              </div>
            </Reveal>
          ))}
        </ul>
        <p className="mt-6 text-[15px] text-muted-foreground">
          You are responsible for what you sign and share. Read{" "}
          <a href={doc("ip-responsibility")} className={cn(focus, "rounded-sm text-accent underline underline-offset-4")}>
            what you may distribute
          </a>{" "}
          before adding a source.
        </p>
      </div>
    </section>
  )
}
