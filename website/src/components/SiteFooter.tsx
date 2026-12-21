import { Logo } from "@/components/Logo"
import { cn, focus } from "@/cn"
import { doc, tagline, URLS } from "@/content"
import site from "virtual:site"

const link = cn(
  focus,
  "inline-flex min-h-11 items-center rounded-sm text-[15px] text-muted-foreground underline-offset-4 hover:text-foreground hover:underline",
)

const columns: { title: string; links: { label: string; href: string; ctx?: string }[] }[] = [
  {
    title: "Docs",
    links: [
      { label: "Install", href: doc("overview") },
      { label: "First run", href: doc("first-run") },
      { label: "Troubleshooting", href: doc("troubleshooting") },
      { label: "API contract", href: doc("api") },
    ],
  },
  {
    title: "Project",
    links: [
      { label: "Source code", href: URLS.github, ctx: "opens GitHub" },
      { label: "Releases", href: URLS.releases, ctx: "opens GitHub" },
      { label: "Changelog", href: doc("changelog") },
      { label: "Report a bug", href: URLS.newIssue, ctx: "opens GitHub" },
    ],
  },
  {
    title: "Made by",
    links: [{ label: "pcenicni.dev", href: URLS.developer, ctx: "opens pcenicni.dev" }],
  },
]

export function SiteFooter() {
  return (
    <footer className="mt-8 border-t border-border bg-card/50">
      <div className="mx-auto max-w-6xl px-5 pt-12 pb-10 sm:px-8">
        <div className="grid gap-10 md:grid-cols-[1.4fr_2fr]">
          <div>
            <p className="flex items-center gap-2.5 text-2xl font-bold tracking-[-0.03em]">
              <Logo className="size-8" />
              IPA Store
            </p>
            <p className="mt-3 max-w-xs text-[15px] text-muted-foreground">{tagline}</p>
          </div>
          <nav aria-label="Footer" className="grid grid-cols-2 gap-x-6 gap-y-8 sm:grid-cols-3">
            {columns.map((c) => (
              <div key={c.title}>
                <h2 className="eyebrow mb-2">{c.title}</h2>
                <ul role="list">
                  {c.links.map((l) => (
                    <li key={l.label}>
                      <a href={l.href} className={link} {...(l.href.startsWith("http") ? { rel: "noopener" } : {})}>
                        {l.label}
                        {l.ctx && <span className="sr-only"> ({l.ctx})</span>}
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            ))}
          </nav>
        </div>
        <div aria-hidden="true" className="brand-gradient mt-12 h-1 rounded-full opacity-80" />
        <div className="mt-6 flex flex-col gap-2 text-[15px] text-muted-foreground sm:flex-row sm:justify-between">
          <p>
            © 2026{" "}
            <a href={URLS.developer} rel="noopener" className={cn(focus, "rounded-sm underline underline-offset-4 hover:text-foreground")}>
              pcenicni.dev
            </a>{" "}
            · Version {site.version}
          </p>
          <p>Not affiliated with or endorsed by Apple. iPhone and iOS are trademarks of Apple Inc.</p>
        </div>
      </div>
    </footer>
  )
}
