import { BookOpen } from "lucide-react"
import { ButtonLink } from "@/components/Button"
import { Logo } from "@/components/Logo"
import { Reveal } from "@/components/Reveal"
import { doc } from "@/content"
import site from "virtual:site"

/** The closing call to action, with the docs' table of contents. */
export function GetStarted() {
  return (
    <section aria-labelledby="start-title" className="mx-auto max-w-6xl px-5 pb-16 sm:px-8 md:pb-24">
      <Reveal>
        <div className="relative overflow-hidden rounded-panel brand-gradient p-8 text-white sm:p-12">
          <div aria-hidden="true" className="pointer-events-none absolute -right-16 -bottom-20 opacity-20">
            <Logo className="size-80" />
          </div>
          <div className="relative grid gap-10 lg:grid-cols-[1fr_1.2fr]">
            <div>
              <h2 id="start-title" className="text-4xl leading-[1.1] tracking-[-0.03em] text-balance sm:text-5xl">
                Ready to set up your store?
              </h2>
              <p className="mt-4 max-w-md text-lg text-white/85">
                The guides take you from an empty server to an app on a real iPhone, about two hours in all.
              </p>
              <ButtonLink href={doc("overview")} size="lg" variant="outline" className="mt-8 border-white bg-white text-[#1a2f8a] hover:border-white hover:bg-white/90">
                <BookOpen aria-hidden="true" />
                Start the install guide
              </ButtonLink>
            </div>
            <nav aria-label="Documentation" className="grid gap-x-6 gap-y-6 sm:grid-cols-2">
              {site.toc.slice(0, 4).map((g) => (
                <div key={g.title}>
                  <h3 className="text-[13px] font-semibold tracking-[0.08em] text-white/75 uppercase">{g.title}</h3>
                  <ul role="list" className="mt-1.5">
                    {g.pages.slice(0, 4).map((p) => (
                      <li key={p.slug}>
                        <a
                          href={doc(p.slug)}
                          className="inline-flex min-h-10 items-center rounded-sm text-[15px] font-medium text-white underline-offset-4 outline-hidden hover:underline focus-visible:ring-2 focus-visible:ring-white"
                        >
                          {p.title}
                        </a>
                      </li>
                    ))}
                  </ul>
                </div>
              ))}
            </nav>
          </div>
        </div>
      </Reveal>
    </section>
  )
}
