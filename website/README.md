# Website

The project's GitHub Pages site, https://pcenicni.dev/ipa-store/: a home page (`index.html`) and the docs
(`docs.html?p=<page>`). Vite, React, TypeScript, Tailwind CSS v4 and lucide icons. Published by
[`.github/workflows/pages.yml`](../.github/workflows/pages.yml) on every push to `main` that touches the site or the docs.

```bash
cd website && npm ci
npm run dev       # http://localhost:5173, reloads when a doc changes
npm run build     # dist/; fails on a broken link
```

## Where things come from
- **The docs are the repo's own Markdown**, never copied. [`docs.config.ts`](docs.config.ts) lists each page (slug,
  file, title, summary) in reading order; [`plugins/docs.ts`](plugins/docs.ts) renders them at build time. To add a page,
  add the Markdown file and an entry there. Keep slugs stable: they are the page addresses.
- Links between listed files become links between pages; links to other repo files go to GitHub. A link to a missing
  file or heading **fails the build**, and so does a `doc("slug", "heading")` in `src/` that points nowhere. Headings use
  GitHub's ids, so anchors work the same here and on GitHub.
- The version, the latest release and its highlights (the first words of each *Added* entry), and the roadmap
  milestones are read from `VERSION`, `CHANGELOG.md` and `ROADMAP.md` at build time.
- The home page's words are in [`src/content.ts`](src/content.ts). Every claim must stay true for the current release.
- Screenshots are imported from `docs/screenshots/`, and the icons are the app's (`frontend/public/` is the public dir).
- Colours are the app's tokens (`frontend/src/styles.css`), light and dark following the system, in `src/index.css`.

## Rules
- Semantic HTML, a visible focus ring on every link and button, touch targets at least 44px, no horizontal page
  scroll from 320px up, and motion only under `prefers-reduced-motion: no-preference`.
- The site's `package.json` version is the site's own and is not part of `scripts/version.py`.
