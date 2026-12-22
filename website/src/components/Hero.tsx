import { ArrowRight, BookOpen } from "lucide-react"
import { ButtonLink } from "@/components/Button"
import { GitHubIcon } from "@/components/GitHubIcon"
import { Phone } from "@/components/Phone"
import { doc, intro, URLS } from "@/content"
import { native, phone } from "@/shots"
import site from "virtual:site"
import { cn, focus } from "@/cn"

const released = site.release
  ? new Date(`${site.release.date}T12:00:00Z`).toLocaleDateString("en", { day: "numeric", month: "long", year: "numeric" })
  : null

export function Hero() {
  return (
    <section aria-labelledby="title" id="top" className="relative overflow-hidden">
      <div aria-hidden="true" className="pointer-events-none absolute inset-0 -z-10">
        <div className="absolute -top-32 right-[-10%] size-[34rem] rounded-full bg-brand-1/25 blur-3xl" />
        <div className="absolute top-40 left-[-15%] size-[26rem] rounded-full bg-brand-2/15 blur-3xl" />
      </div>
      <div className="mx-auto grid max-w-6xl items-center gap-14 px-5 pt-12 pb-16 sm:px-8 md:pt-16 lg:grid-cols-[1.1fr_0.9fr] lg:gap-8 lg:pb-24">
        <div className="min-w-0">
          <a
            href={doc("changelog")}
            className={cn(
              focus,
              "mb-6 inline-flex min-h-11 items-center gap-2 rounded-full border border-border bg-card/80 py-1 pr-3 pl-1.5 text-[14px] text-muted-foreground shadow-sm hover:text-foreground",
            )}
          >
            <span className="rounded-full bg-accent-soft px-2.5 py-1 font-semibold text-accent-text">v{site.version}</span>
            {released ? `Released ${released}` : "Latest release"}
            <ArrowRight aria-hidden="true" className="size-4" />
          </a>
          <p className="eyebrow mb-4">IPA Store · self-hosted iOS Ad Hoc distribution</p>
          <h1 id="title" className="text-5xl leading-[1.02] tracking-[-0.045em] text-balance sm:text-6xl lg:text-7xl">
            Your own iOS app store, <span className="brand-text">for the people you choose.</span>
          </h1>
          <p className="mt-6 max-w-xl text-xl leading-snug text-pretty text-foreground-2">{intro}</p>
          <div className="mt-9 flex flex-col gap-3 sm:flex-row">
            <ButtonLink href={doc("overview")} size="lg">
              <BookOpen aria-hidden="true" />
              Read the install guide
            </ButtonLink>
            <ButtonLink href={URLS.github} size="lg" variant="outline">
              <GitHubIcon />
              View on GitHub
              <span className="sr-only"> (opens GitHub)</span>
            </ButtonLink>
          </div>
          <p className="mt-5 text-[15px] text-muted-foreground">
            Open source · Docker Compose or Helm · FastAPI, SQLite, React and zsign
          </p>
        </div>

        <div className="relative mx-auto w-full max-w-md lg:max-w-none">
          <div aria-hidden="true" className="parallax absolute top-[6%] right-[4%] w-[46%] max-w-[220px] [--parallax:-70px]">
            <Phone shot={native.apps} decorative className="float-slow [--tilt:6deg] rotate-6" />
          </div>
          <div className="relative mr-auto ml-[4%] w-[58%] max-w-[270px] lg:ml-[8%]">
            <Phone shot={phone.apps} className="-rotate-2" />
          </div>
        </div>
      </div>
    </section>
  )
}
