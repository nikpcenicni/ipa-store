import { ArrowLeft, ArrowRight, ChevronDown, FileText, Pencil, Search, X } from "lucide-react"
import { useCallback, useEffect, useMemo, useRef, useState } from "react"
import { SiteFooter } from "@/components/SiteFooter"
import { SiteHeader } from "@/components/SiteHeader"
import { SkipLink } from "@/components/SkipLink"
import { cn, focus } from "@/cn"
import { doc, GITHUB } from "@/content"
import pages from "virtual:docs"
import site from "virtual:site"

const DEFAULT = "overview"
const bySlug = new Map(pages.map((p) => [p.slug, p]))
const slugFromUrl = () => new URLSearchParams(window.location.search).get("p") || DEFAULT

const COPY_ICON =
  '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect width="14" height="14" x="8" y="8" rx="2"/><path d="M4 16c-1.1 0-2-.9-2-2V4c0-1.1.9-2 2-2h10c1.1 0 2 .9 2 2"/></svg>'
const CHECK_ICON =
  '<svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M20 6 9 17l-5-5"/></svg>'

interface Hit {
  slug: string
  page: string
  id: string
  title: string
  snippet: string
  score: number
}

/** Every word must appear in the section; title matches rank first. */
function search(query: string): Hit[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  if (!words.length) return []
  const hits: Hit[] = []
  for (const p of pages)
    for (const s of p.sections) {
      const title = s.title.toLowerCase()
      const text = s.text.toLowerCase()
      if (!words.every((w) => title.includes(w) || text.includes(w) || p.title.toLowerCase().includes(w))) continue
      const score = words.reduce((n, w) => n + (title.includes(w) ? 10 : 0) + (p.title.toLowerCase().includes(w) ? 3 : 0) + (text.includes(w) ? 1 : 0), 0)
      const at = Math.max(0, ...words.map((w) => text.indexOf(w)).filter((i) => i >= 0).slice(0, 1))
      const start = Math.max(0, at - 60)
      const snippet = (start > 0 ? "…" : "") + s.text.slice(start, start + 180).trim() + (start + 180 < s.text.length ? "…" : "")
      hits.push({ slug: p.slug, page: p.title, id: s.id, title: s.title, snippet, score })
    }
  return hits.sort((a, b) => b.score - a.score).slice(0, 30)
}

function Highlight({ text, query }: { text: string; query: string }) {
  const words = query.split(/\s+/).filter(Boolean).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
  if (!words.length) return <>{text}</>
  const parts = text.split(new RegExp(`(${words.join("|")})`, "gi"))
  return (
    <>
      {parts.map((part, i) =>
        i % 2 ? (
          <mark key={i} className="rounded-sm bg-accent-soft px-0.5 text-accent-text">
            {part}
          </mark>
        ) : (
          part
        ),
      )}
    </>
  )
}

/** The id of the heading nearest the top of the viewport, for "On this page". */
function useCurrentHeading(ids: string[], key: string) {
  const [current, setCurrent] = useState<string | undefined>(ids[0])
  useEffect(() => {
    setCurrent(ids[0])
    if (!("IntersectionObserver" in window) || !ids.length) return
    const io = new IntersectionObserver(
      (entries) => {
        const hit = entries.filter((e) => e.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top)[0]
        if (hit) setCurrent(hit.target.id)
      },
      { rootMargin: "-80px 0px -70% 0px" },
    )
    ids.forEach((id) => {
      const el = document.getElementById(id)
      if (el) io.observe(el)
    })
    return () => io.disconnect()
  }, [ids, key])
  return current
}

export default function DocsPage() {
  const [slug, setSlug] = useState(slugFromUrl)
  const slugFromUrlRef = useRef(slug)
  const [query, setQuery] = useState("")
  const [navOpen, setNavOpen] = useState(false)
  const searchBox = useRef<HTMLInputElement>(null)
  const article = useRef<HTMLDivElement>(null)
  const page = bySlug.get(slug)
  const flat = useMemo(() => site.toc.flatMap((g) => g.pages), [])
  const index = flat.findIndex((p) => p.slug === slug)
  const prev = index > 0 ? flat[index - 1] : null
  const next = index >= 0 && index < flat.length - 1 ? flat[index + 1] : null
  const hits = useMemo(() => search(query.trim()), [query])
  const searching = query.trim().length > 0
  const ids = useMemo(() => page?.headings.map((h) => h.id) ?? [], [page])
  const current = useCurrentHeading(searching ? [] : ids, slug)

  // Moving between pages without a reload: links to docs.html?p=… change the page in place.
  const go = useCallback((href: string, push = true) => {
    const url = new URL(href, window.location.href)
    if (push) window.history.pushState(null, "", url)
    const nextSlug = url.searchParams.get("p") || DEFAULT
    // Same page, another heading: nothing re-renders, so scroll there now.
    if (nextSlug === slugFromUrlRef.current) {
      const id = decodeURIComponent(url.hash.slice(1))
      const el = id && document.getElementById(id)
      if (el) el.scrollIntoView()
      else window.scrollTo(0, 0)
    }
    slugFromUrlRef.current = nextSlug
    setSlug(nextSlug)
    setQuery("")
    setNavOpen(false)
  }, [])

  useEffect(() => {
    const onClick = (e: MouseEvent) => {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
      const a = (e.target as Element).closest?.("a")
      const href = a?.getAttribute("href")
      if (!a || !href || a.target) return
      if (!/^docs\.html(\?|$)/.test(href)) return
      e.preventDefault()
      go(href)
    }
    const onPop = () => go(window.location.href, false)
    const onKey = (e: KeyboardEvent) => {
      const typing = (e.target as Element)?.closest?.("input, textarea, select, [contenteditable]")
      if (e.key === "/" && !typing) {
        e.preventDefault()
        searchBox.current?.focus()
      }
    }
    document.addEventListener("click", onClick)
    window.addEventListener("popstate", onPop)
    document.addEventListener("keydown", onKey)
    return () => {
      document.removeEventListener("click", onClick)
      window.removeEventListener("popstate", onPop)
      document.removeEventListener("keydown", onKey)
    }
  }, [go])

  // After a page renders: its title, copy buttons on code blocks, and the scroll position (the #heading, or the top).
  useEffect(() => {
    document.title = page ? `${page.title} · IPA Store docs` : "Page not found · IPA Store docs"
    const root = article.current
    if (root) {
      root.querySelectorAll("pre").forEach((pre) => {
        if (pre.querySelector(".copy")) return
        const b = document.createElement("button")
        b.type = "button"
        b.className = "copy"
        b.setAttribute("aria-label", "Copy code")
        b.innerHTML = COPY_ICON
        b.addEventListener("click", async () => {
          try {
            await navigator.clipboard.writeText(pre.querySelector("code")?.textContent ?? "")
            b.innerHTML = CHECK_ICON
            b.setAttribute("aria-label", "Copied")
            setTimeout(() => {
              b.innerHTML = COPY_ICON
              b.setAttribute("aria-label", "Copy code")
            }, 1800)
          } catch {
            /* clipboard blocked: the text is still selectable */
          }
        })
        pre.appendChild(b)
      })
    }
    const id = decodeURIComponent(window.location.hash.slice(1))
    const target = id && document.getElementById(id)
    if (target) target.scrollIntoView()
    else window.scrollTo(0, 0)
  }, [page])

  const sidebar = (
    <ul role="list" className="space-y-6">
      {site.toc.map((g) => (
        <li key={g.title}>
          <p className="eyebrow mb-1.5 px-3">{g.title}</p>
          <ul role="list">
            {g.pages.map((p) => (
              <li key={p.slug}>
                <a
                  href={doc(p.slug)}
                  aria-current={p.slug === slug ? "page" : undefined}
                  className={cn(
                    focus,
                    "relative flex min-h-10 items-center rounded-control px-3 py-1.5 text-[15px] text-muted-foreground transition-colors hover:bg-border-soft hover:text-foreground aria-[current=page]:bg-accent-soft aria-[current=page]:font-semibold aria-[current=page]:text-accent-text",
                  )}
                >
                  {p.title}
                </a>
              </li>
            ))}
          </ul>
        </li>
      ))}
    </ul>
  )

  return (
    <>
      <SkipLink />
      <SiteHeader home="./" docs />
      <div className="mx-auto max-w-7xl px-5 sm:px-8 lg:grid lg:grid-cols-[16rem_minmax(0,1fr)] lg:gap-10 xl:grid-cols-[16rem_minmax(0,1fr)_13rem]">
        <aside className="pt-6 lg:sticky lg:top-[4.25rem] lg:max-h-[calc(100vh-4.25rem)] lg:overflow-y-auto lg:pt-8 lg:pb-10">
          <div role="search" className="relative">
            <label htmlFor="docs-search" className="sr-only">
              Search the docs
            </label>
            <Search aria-hidden="true" className="pointer-events-none absolute top-1/2 left-3.5 size-[18px] -translate-y-1/2 text-muted-foreground" />
            <input
              ref={searchBox}
              id="docs-search"
              type="search"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Escape" && setQuery("")}
              placeholder="Search the docs"
              aria-describedby="docs-search-hint"
              autoComplete="off"
              className={cn(
                focus,
                "min-h-12 w-full rounded-control border border-outline bg-card pr-11 pl-10 text-base placeholder:text-muted-foreground [&::-webkit-search-cancel-button]:hidden",
              )}
            />
            {query ? (
              <button
                type="button"
                onClick={() => {
                  setQuery("")
                  searchBox.current?.focus()
                }}
                className={cn(focus, "absolute top-1/2 right-0.5 grid size-11 -translate-y-1/2 place-items-center rounded-control text-muted-foreground hover:text-foreground")}
              >
                <X aria-hidden="true" className="size-5" />
                <span className="sr-only">Clear the search</span>
              </button>
            ) : (
              <kbd aria-hidden="true" className="absolute top-1/2 right-3 hidden -translate-y-1/2 rounded-md border border-border px-1.5 text-[12px] text-muted-foreground lg:block">
                /
              </kbd>
            )}
            <p id="docs-search-hint" className="sr-only">
              Results replace the page as you type. Press Escape to clear.
            </p>
          </div>

          {/* Narrow screens: the contents fold away above the page. */}
          <div className="mt-3 lg:hidden">
            <button
              type="button"
              aria-expanded={navOpen}
              aria-controls="docs-nav"
              onClick={() => setNavOpen((o) => !o)}
              className={cn(focus, "flex min-h-12 w-full items-center justify-between rounded-control border border-border bg-card px-4 text-left font-semibold")}
            >
              <span className="min-w-0 truncate">
                <span className="text-muted-foreground">{page?.group ?? "Docs"} · </span>
                {page?.title ?? "Contents"}
              </span>
              <ChevronDown aria-hidden="true" className={cn("size-5 shrink-0 transition-transform", navOpen && "rotate-180")} />
            </button>
          </div>
          <nav id="docs-nav" aria-label="Docs" className={cn("mt-3 pb-2 lg:mt-6 lg:block", navOpen ? "block rounded-card border border-border bg-card p-2" : "hidden")}>
            {sidebar}
          </nav>
        </aside>

        <main id="main" tabIndex={-1} className="min-w-0 pt-8 pb-16 outline-none lg:pt-10">
          {searching ? (
            <section aria-labelledby="results-title">
              <h1 id="results-title" className="text-3xl tracking-[-0.03em]">
                Search results
              </h1>
              <p aria-live="polite" className="mt-2 text-muted-foreground">
                {hits.length === 0
                  ? `Nothing matches “${query.trim()}”. Try a shorter word, or browse the contents.`
                  : `${hits.length === 30 ? "30+" : hits.length} ${hits.length === 1 ? "section matches" : "sections match"} “${query.trim()}”.`}
              </p>
              <ul role="list" className="mt-6 space-y-3">
                {hits.map((h) => (
                  <li key={`${h.slug}#${h.id}`}>
                    <a
                      href={doc(h.slug, h.id || undefined)}
                      className={cn(focus, "block rounded-card border border-border bg-card p-4 transition-colors hover:border-outline")}
                    >
                      <span className="flex items-center gap-2 text-[13px] text-muted-foreground">
                        <FileText aria-hidden="true" className="size-4" />
                        {h.page}
                      </span>
                      <span className="mt-1 block font-semibold text-foreground">
                        <Highlight text={h.title} query={query.trim()} />
                      </span>
                      {h.snippet && (
                        <span className="mt-1 block text-[15px] text-muted-foreground [overflow-wrap:anywhere]">
                          <Highlight text={h.snippet} query={query.trim()} />
                        </span>
                      )}
                    </a>
                  </li>
                ))}
              </ul>
            </section>
          ) : page ? (
            <article aria-labelledby="page-title">
              <p className="eyebrow">{page.group}</p>
              <h1 id="page-title" className="mt-2 text-4xl leading-[1.1] tracking-[-0.035em] text-balance sm:text-5xl">
                {page.title}
              </h1>
              <p className="mt-3 text-lg text-muted-foreground">{page.summary}</p>
              <div ref={article} key={page.slug} className="doc mt-10" dangerouslySetInnerHTML={{ __html: page.html }} />

              <div className="mt-14 flex flex-wrap items-center justify-between gap-3 border-t border-border pt-6 text-[15px]">
                <a
                  href={`${GITHUB}/edit/main/${page.file}`}
                  rel="noopener"
                  className={cn(focus, "inline-flex min-h-11 items-center gap-2 rounded-sm text-muted-foreground hover:text-foreground hover:underline")}
                >
                  <Pencil aria-hidden="true" className="size-4" />
                  Edit this page on GitHub
                </a>
                <span className="font-mono text-[13px] text-muted-foreground">{page.file}</span>
              </div>

              <nav aria-label="Previous and next pages" className="mt-6 grid gap-3 sm:grid-cols-2">
                {prev ? (
                  <a href={doc(prev.slug)} className={cn(focus, "group rounded-card border border-border bg-card p-4 transition-colors hover:border-outline")}>
                    <span className="flex items-center gap-1.5 text-[13px] text-muted-foreground">
                      <ArrowLeft aria-hidden="true" className="size-4" />
                      Previous
                    </span>
                    <span className="mt-1 block font-semibold">{prev.title}</span>
                  </a>
                ) : (
                  <span />
                )}
                {next && (
                  <a href={doc(next.slug)} className={cn(focus, "group rounded-card border border-border bg-card p-4 text-right transition-colors hover:border-outline")}>
                    <span className="flex items-center justify-end gap-1.5 text-[13px] text-muted-foreground">
                      Next
                      <ArrowRight aria-hidden="true" className="size-4" />
                    </span>
                    <span className="mt-1 block font-semibold">{next.title}</span>
                  </a>
                )}
              </nav>
            </article>
          ) : (
            <section aria-labelledby="missing-title" className="rounded-card border border-border bg-card p-8">
              <h1 id="missing-title" className="text-3xl tracking-[-0.03em]">
                There's no page called “{slug}”
              </h1>
              <p className="mt-3 text-muted-foreground">
                It may have moved. Pick a page from the contents, search the docs, or start at the{" "}
                <a href={doc(DEFAULT)} className={cn(focus, "rounded-sm text-accent underline underline-offset-4")}>
                  installation overview
                </a>
                .
              </p>
            </section>
          )}
        </main>

        {page && !searching && page.headings.length > 1 && (
          <nav aria-label="On this page" className="hidden xl:block">
            <div className="sticky top-[4.25rem] max-h-[calc(100vh-4.25rem)] overflow-y-auto pt-10 pb-10">
              <p className="eyebrow mb-3">On this page</p>
              <ul role="list" className="border-l border-border">
                {page.headings.map((h) => (
                  <li key={h.id}>
                    <a
                      href={`#${h.id}`}
                      aria-current={current === h.id ? "location" : undefined}
                      className={cn(
                        focus,
                        "-ml-px block border-l-2 border-transparent py-1.5 text-[14px] leading-snug text-muted-foreground transition-colors hover:text-foreground aria-[current=location]:border-accent aria-[current=location]:text-foreground",
                        h.depth === 3 ? "pl-6" : "pl-3",
                      )}
                    >
                      {h.text}
                    </a>
                  </li>
                ))}
              </ul>
            </div>
          </nav>
        )}
      </div>
      <SiteFooter />
    </>
  )
}
