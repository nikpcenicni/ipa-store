import { ArrowRight, AppWindow, Boxes, CircleCheck, Cpu, History, LayoutGrid, PenTool, Server, Smartphone } from "lucide-react"
import { Reveal } from "@/components/Reveal"
import { SectionHeading } from "@/components/SectionHeading"
import { cn, focus } from "@/cn"
import { features, type FeatureIcon } from "@/content"

const icons: Record<FeatureIcon, typeof Boxes> = {
  sources: Boxes,
  signing: PenTool,
  devices: Smartphone,
  automation: Cpu,
  catalog: LayoutGrid,
  operations: Server,
  app: AppWindow,
  installed: CircleCheck,
  versions: History,
}

export function Features() {
  return (
    <section id="features" aria-labelledby="features-title" className="mx-auto max-w-6xl px-5 py-16 sm:px-8 md:py-24">
      <Reveal>
        <SectionHeading id="features-title" overline="Features" intro="Everything a small group needs to share apps that aren't on the App Store, and nothing it doesn't.">
          A complete store, on your own server
        </SectionHeading>
      </Reveal>
      <ul role="list" className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {features.map((f, i) => {
          const Icon = icons[f.icon]
          return (
            <Reveal as="li" key={f.title} delay={(i % 3) * 90}>
              <article className="group flex h-full flex-col rounded-card border border-border bg-card p-6 transition-[transform,box-shadow,border-color] duration-300 hover:border-outline hover:shadow-xl hover:shadow-black/5 motion-safe:hover:-translate-y-1">
                <span aria-hidden="true" className="brand-gradient grid size-12 place-items-center rounded-control text-white shadow-md shadow-brand-2/20">
                  <Icon className="size-6" />
                </span>
                <h3 className="mt-5 text-xl tracking-[-0.015em]">{f.title}</h3>
                <p className="mt-2 text-muted-foreground">{f.text}</p>
                <ul role="list" className="mt-4 flex-1 space-y-2 text-[15px] text-foreground-2">
                  {f.points.map((p) => (
                    <li key={p} className="flex gap-2.5">
                      <span aria-hidden="true" className="mt-2 size-1.5 shrink-0 rounded-full bg-accent" />
                      {p}
                    </li>
                  ))}
                </ul>
                <a href={f.link} className={cn(focus, "mt-4 inline-flex min-h-11 items-center gap-1.5 self-start rounded-sm text-[15px] font-semibold text-accent hover:underline")}>
                  Read the docs<span className="sr-only"> about {f.title.toLowerCase()}</span>
                  <ArrowRight aria-hidden="true" className="size-4" />
                </a>
              </article>
            </Reveal>
          )
        })}
      </ul>
    </section>
  )
}
