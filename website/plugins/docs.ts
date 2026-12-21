// Renders the repo's Markdown (docs.config.ts) into two virtual modules at build time:
//   virtual:site  small facts for the home page: the version, the latest release and its highlights, the roadmap's
//                 milestones and the docs' table of contents
//   virtual:docs  every page's HTML, headings and search text, for docs.html
// Like `mkdocs build --strict`, a link to a missing file, page or heading stops the build, so a broken link is never
// published. Headings get GitHub's ids (github-slugger), so the anchors the Markdown already uses keep working.

import fs from "node:fs"
import path from "node:path"
import GithubSlugger from "github-slugger"
import { Marked, type Token, type Tokens } from "marked"
import type { Plugin } from "vite"
import { docGroups, GITHUB } from "../docs.config.ts"

const SITE = "virtual:site"
const DOCS = "virtual:docs"

export interface Heading {
  id: string
  text: string
  depth: number
}

export interface SearchSection {
  id: string
  title: string
  text: string
}

export interface RenderedPage {
  slug: string
  title: string
  summary: string
  group: string
  file: string
  html: string
  headings: Heading[]
  sections: SearchSection[]
}

export interface Milestone {
  title: string
  /** The words in brackets after the title, such as "done" or "next". */
  note: string
  done: number
  total: number
}

const entities: Record<string, string> = { "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'" }
const decode = (s: string) => s.replace(/&(amp|lt|gt|quot|#39);/g, (e) => entities[e])
const plain = (html: string) => decode(html.replace(/<[^>]+>/g, " ")).replace(/\s+/g, " ").trim()
const escape = (s: string) =>
  s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;")
/** Inline Markdown to text: drops emphasis, code ticks and link targets. */
const unmark = (s: string) =>
  s
    .replace(/\[([^\]]+)\]\([^)]*\)/g, "$1")
    .replace(/[*_`]/g, "")
    .trim()

interface LinkRef {
  from: string
  slug: string
  hash: string
}

function renderAll(repo: string) {
  const bySlug = new Map<string, { file: string }>()
  const byFile = new Map<string, string>()
  for (const g of docGroups)
    for (const p of g.pages) {
      if (bySlug.has(p.slug)) throw new Error(`docs.config.ts: duplicate slug ${p.slug}`)
      if (!fs.existsSync(path.join(repo, p.file))) throw new Error(`docs.config.ts: ${p.file} does not exist`)
      bySlug.set(p.slug, p)
      byFile.set(p.file, p.slug)
    }

  const errors: string[] = []
  const refs: LinkRef[] = []
  const ids = new Map<string, Set<string>>()
  const pages: RenderedPage[] = []

  for (const g of docGroups)
    for (const p of g.pages) {
      const src = fs.readFileSync(path.join(repo, p.file), "utf8")
      const slugger = new GithubSlugger()
      const pageIds = new Set<string>()
      ids.set(p.slug, pageIds)
      const headings: Heading[] = []
      let last: Heading | null = null

      const rewrite = (href: string): string => {
        if (/^(https?:|mailto:)/.test(href)) return href
        if (href.startsWith("#")) {
          refs.push({ from: p.file, slug: p.slug, hash: href.slice(1) })
          return href
        }
        const [target, hash = ""] = href.split("#")
        const resolved = path.posix.normalize(path.posix.join(path.posix.dirname(p.file), target)).replace(/\/$/, "")
        if (resolved.startsWith("..")) {
          errors.push(`${p.file}: link ${href} points outside the repo`)
          return href
        }
        const asPage = byFile.get(resolved) ?? byFile.get(`${resolved}/README.md`)
        if (asPage) {
          if (hash) refs.push({ from: p.file, slug: asPage, hash })
          return `docs.html?p=${asPage}${hash ? `#${hash}` : ""}`
        }
        const abs = path.join(repo, resolved)
        if (!fs.existsSync(abs)) {
          errors.push(`${p.file}: link ${href} points at ${resolved}, which does not exist`)
          return href
        }
        const kind = fs.statSync(abs).isDirectory() ? "tree" : "blob"
        return `${GITHUB}/${kind}/main/${resolved}${hash ? `#${hash}` : ""}`
      }

      const md = new Marked({
        gfm: true,
        renderer: {
          heading({ tokens, depth }) {
            const inner = this.parser.parseInline(tokens)
            const text = plain(inner)
            const id = slugger.slug(text)
            pageIds.add(id)
            last = { id, text, depth }
            if (depth === 2 || depth === 3) headings.push(last)
            return `<h${depth} id="${id}"><a class="anchor" href="#${id}" aria-hidden="true" tabindex="-1">#</a>${inner}</h${depth}>\n`
          },
          link({ href, title, tokens }) {
            const inner = this.parser.parseInline(tokens)
            const to = rewrite(href)
            const external = /^https?:/.test(to)
            return `<a href="${escape(to)}"${title ? ` title="${escape(title)}"` : ""}${external ? ' rel="noopener"' : ""}>${inner}</a>`
          },
          code({ text, lang }) {
            const l = (lang ?? "").trim().split(/\s+/)[0]
            return `<pre${l ? ` data-lang="${escape(l)}"` : ""}><code>${escape(text)}</code></pre>\n`
          },
        },
      })

      const tokens = md.lexer(src)
      // The file's own # heading is replaced by the page title from docs.config.ts.
      const h1 = tokens.findIndex((t) => t.type === "heading" && (t as Tokens.Heading).depth === 1)
      if (h1 !== -1) tokens.splice(h1, 1)

      let html = ""
      const sections: SearchSection[] = [{ id: "", title: p.title, text: "" }]
      for (const t of tokens) {
        const one = Object.assign([t], { links: tokens.links }) as Token[] & { links: typeof tokens.links }
        const out = md.parser(one)
        html += out
        if (t.type === "heading" && last && ((last as Heading).depth === 2 || (last as Heading).depth === 3)) {
          sections.push({ id: (last as Heading).id, title: (last as Heading).text, text: "" })
        } else {
          const s = sections[sections.length - 1]
          s.text = `${s.text} ${plain(out)}`.trim()
        }
      }
      // Wide tables scroll inside their own box, never the page.
      html = html.replace(/<table>/g, '<div class="table-wrap"><table>').replace(/<\/table>/g, "</table></div>")

      pages.push({ slug: p.slug, title: p.title, summary: p.summary, group: g.title, file: p.file, html, headings, sections })
    }

  for (const r of refs) {
    if (!ids.get(r.slug)?.has(r.hash)) errors.push(`${r.from}: link to #${r.hash} on page ${r.slug}, which has no such heading`)
  }
  if (errors.length) throw new Error(`The docs have broken links:\n  ${errors.join("\n  ")}`)
  return pages
}

function siteFacts(repo: string) {
  const read = (f: string) => fs.readFileSync(path.join(repo, f), "utf8")
  const version = read("VERSION").trim()
  const lexer = new Marked({ gfm: true })

  // The latest release in CHANGELOG.md and the first words of each "Added" entry.
  const changelog = lexer.lexer(read("CHANGELOG.md"))
  let release: { version: string; date: string } | null = null
  const highlights: string[] = []
  let inRelease = false
  let inAdded = false
  for (const t of changelog) {
    if (t.type === "heading" && (t as Tokens.Heading).depth === 2) {
      if (release) break
      const m = /^\[(\d+\.\d+\.\d+)\]\s*-\s*(\d{4}-\d{2}-\d{2})/.exec((t as Tokens.Heading).text)
      if (m) {
        release = { version: m[1], date: m[2] }
        inRelease = true
      }
    } else if (inRelease && t.type === "heading" && (t as Tokens.Heading).depth === 3) {
      inAdded = (t as Tokens.Heading).text.trim() === "Added"
    } else if (inAdded && t.type === "list") {
      for (const item of (t as Tokens.List).items) {
        const words = unmark(item.text).split(/:|\s\(|,|\.\s/)[0].trim()
        if (words) highlights.push(words)
      }
    }
  }

  // Milestones in ROADMAP.md: checked items in task lists, and rows of "how to close it" tables (done when the first cell is [x]).
  const roadmap = lexer.lexer(read("ROADMAP.md"))
  const milestones: Milestone[] = []
  let cur: Milestone | null = null
  for (const t of roadmap) {
    if (t.type === "heading") {
      const h = t as Tokens.Heading
      if (h.depth <= 3) {
        cur = null
        const m = /^Milestone\s+[\w.]+:\s*(.+?)\s*(?:\(([^)]+)\))?$/.exec(unmark(h.text))
        if (h.depth === 3 && m) {
          cur = { title: m[1], note: m[2] ?? "", done: 0, total: 0 }
          milestones.push(cur)
        }
      }
    } else if (cur && t.type === "list") {
      // Task lists count their checked items; a plain list (ideas for later) counts as all to do.
      const items = (t as Tokens.List).items
      cur.total += items.length
      cur.done += items.filter((i) => i.task && i.checked).length
    } else if (cur && t.type === "table") {
      const rows = (t as Tokens.Table).rows
      cur.total += rows.length
      cur.done += rows.filter((r) => r[0]?.text.trim().toLowerCase() === "[x]").length
    }
  }

  const toc = docGroups.map((g) => ({
    title: g.title,
    pages: g.pages.map((p) => ({ slug: p.slug, title: p.title, summary: p.summary })),
  }))

  return { version, release, highlights, milestones, toc, github: GITHUB }
}

/** The site's own links, doc("slug") and doc("slug", "heading") in src/, must point at real pages and headings too. */
function checkSiteLinks(src: string, pages: RenderedPage[]) {
  const ids = new Map(pages.map((p) => [p.slug, new Set(p.headings.map((h) => h.id).concat(p.html.match(/ id="[^"]+"/g)?.map((m) => m.slice(5, -1)) ?? []))]))
  const errors: string[] = []
  const walk = (dir: string): string[] =>
    fs.readdirSync(dir, { withFileTypes: true }).flatMap((e) => (e.isDirectory() ? walk(path.join(dir, e.name)) : /\.tsx?$/.test(e.name) ? [path.join(dir, e.name)] : []))
  for (const file of walk(src)) {
    for (const m of fs.readFileSync(file, "utf8").matchAll(/\bdoc\(\s*"([^"]+)"(?:\s*,\s*"([^"]+)")?\s*\)/g)) {
      const [, slug, hash] = m
      const where = path.relative(path.dirname(src), file)
      if (!ids.has(slug)) errors.push(`${where}: doc("${slug}") is not a page in docs.config.ts`)
      else if (hash && !ids.get(slug)!.has(hash)) errors.push(`${where}: doc("${slug}", "${hash}") is not a heading on that page`)
    }
  }
  if (errors.length) throw new Error(`The site has broken docs links:\n  ${errors.join("\n  ")}`)
}

export function docs({ repo }: { repo: string }): Plugin {
  const watched = () => [...docGroups.flatMap((g) => g.pages.map((p) => p.file)), "VERSION"].map((f) => path.join(repo, f))
  return {
    name: "ipa-store-docs",
    buildStart() {
      checkSiteLinks(path.join(repo, "website/src"), renderAll(repo))
    },
    resolveId(id) {
      if (id === SITE || id === DOCS) return `\0${id}`
    },
    load(id) {
      if (id === `\0${SITE}`) {
        watched().forEach((f) => this.addWatchFile(f))
        return `export default ${JSON.stringify(siteFacts(repo))}`
      }
      if (id === `\0${DOCS}`) {
        watched().forEach((f) => this.addWatchFile(f))
        return `export default ${JSON.stringify(renderAll(repo))}`
      }
    },
    handleHotUpdate({ file, server }) {
      if (watched().includes(file)) {
        for (const id of [`\0${SITE}`, `\0${DOCS}`]) {
          const mod = server.moduleGraph.getModuleById(id)
          if (mod) server.moduleGraph.invalidateModule(mod)
        }
        server.ws.send({ type: "full-reload" })
        return []
      }
    },
  }
}
