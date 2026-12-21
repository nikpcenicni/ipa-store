import { useEffect, useRef, useState } from "react"
import { ButtonLink } from "@/components/Button"
import { GitHubIcon } from "@/components/GitHubIcon"
import { Logo } from "@/components/Logo"
import { cn, focus } from "@/cn"
import { doc, navLinks, URLS } from "@/content"

/**
 * `home` is "./" on the docs page, so the section links point back to the home page. `docs` marks the Docs link as
 * the current page.
 */
export function SiteHeader({ home = "", docs = false }: { home?: string; docs?: boolean }) {
  // Below lg the nav row scrolls sideways; fade its right edge while there is more to the right.
  const nav = useRef<HTMLElement>(null)
  const [more, setMore] = useState(false)
  useEffect(() => {
    const el = nav.current
    if (!el) return
    const update = () => setMore(el.scrollWidth - el.clientWidth - el.scrollLeft > 4)
    update()
    el.addEventListener("scroll", update, { passive: true })
    const ro = new ResizeObserver(update)
    ro.observe(el)
    return () => {
      el.removeEventListener("scroll", update)
      ro.disconnect()
    }
  }, [])

  const item = cn(
    focus,
    "flex min-h-11 items-center rounded-control px-3 text-[15px] text-muted-foreground transition-colors hover:text-foreground",
  )

  return (
    <header className="sticky top-0 z-40 border-b border-border bg-background/85 backdrop-blur-md [@media(max-height:500px)]:relative">
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-x-3 px-5 sm:px-8 lg:flex-nowrap">
        <a href={home || "#top"} className={cn(focus, "flex min-h-14 items-center gap-2.5 rounded-control text-lg font-bold tracking-[-0.02em]")}>
          <Logo className="size-7" />
          IPA Store
        </a>
        <div className="flex items-center gap-1 lg:order-3">
          <a href={URLS.github} rel="noopener" className={cn(focus, "grid size-11 place-items-center rounded-control text-muted-foreground hover:text-foreground")}>
            <GitHubIcon className="size-5" />
            <span className="sr-only">Source on GitHub</span>
          </a>
          <ButtonLink href={doc("overview")} size="sm">
            Get started
          </ButtonLink>
        </div>
        <nav
          ref={nav}
          aria-label="Main"
          className={cn(
            more && "[mask-image:linear-gradient(to_right,#000_calc(100%-3rem),transparent)] lg:[mask-image:none]",
            "order-last -mx-5 w-[calc(100%+2.5rem)] overflow-x-auto px-5 sm:-mx-8 sm:w-[calc(100%+4rem)] sm:px-8 lg:order-2 lg:mx-0 lg:ml-auto lg:w-auto lg:overflow-visible lg:px-0",
          )}
        >
          <ul role="list" className="flex gap-0.5 pb-1 whitespace-nowrap lg:pb-0">
            {navLinks.map((l) => (
              <li key={l.href}>
                <a href={`${home}${l.href}`} className={item}>
                  {l.label}
                </a>
              </li>
            ))}
            <li>
              <a
                href="docs.html"
                aria-current={docs ? "page" : undefined}
                className={cn(item, "aria-[current=page]:font-semibold aria-[current=page]:text-foreground")}
              >
                Docs
              </a>
            </li>
          </ul>
        </nav>
      </div>
      {/* Reading progress, where scroll-driven animations are supported. */}
      <div
        aria-hidden="true"
        className="scroll-progress brand-gradient absolute inset-x-0 -bottom-px h-0.5 supports-[not(animation-timeline:scroll())]:hidden motion-reduce:hidden"
      />
    </header>
  )
}
