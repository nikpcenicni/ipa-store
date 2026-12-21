declare module "virtual:site" {
  const site: {
    version: string
    release: { version: string; date: string } | null
    highlights: string[]
    milestones: { title: string; note: string; done: number; total: number }[]
    toc: { title: string; pages: { slug: string; title: string; summary: string }[] }[]
    github: string
  }
  export default site
}

declare module "virtual:docs" {
  const pages: {
    slug: string
    title: string
    summary: string
    group: string
    file: string
    html: string
    headings: { id: string; text: string; depth: number }[]
    sections: { id: string; title: string; text: string }[]
  }[]
  export default pages
}
