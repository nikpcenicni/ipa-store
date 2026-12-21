import { ArrowRight, Container, Ship } from "lucide-react"
import { useState } from "react"
import { CodeBlock } from "@/components/CodeBlock"
import { Reveal } from "@/components/Reveal"
import { SectionHeading } from "@/components/SectionHeading"
import { cn, focus } from "@/cn"
import { doc, requirements } from "@/content"
import site from "virtual:site"

const v = site.version

const options = [
  {
    id: "compose",
    label: "Docker Compose",
    icon: Container,
    blurb: "One Linux host. Caddy gets the certificate from Let's Encrypt; data lives in Docker volumes. The recommended path.",
    code: [
      "git clone https://github.com/nikpcenicni/ipa-store.git && cd ipa-store",
      `git checkout v${v} && cd docker`,
      `cp .env.example .env && $EDITOR .env   # set IPA_STORE_VERSION=${v}`,
      "docker compose pull backend frontend && docker compose up -d",
    ].join("\n"),
    guide: doc("docker-compose"),
    guideLabel: "Docker Compose guide",
  },
  {
    id: "helm",
    label: "Kubernetes (Helm)",
    icon: Ship,
    blurb: "An existing cluster with Ingress or Gateway API. The chart adds a ServiceMonitor, a NetworkPolicy and a helm test.",
    code: [
      "helm upgrade --install ipa-store oci://ghcr.io/nikpcenicni/charts/ipa-store \\",
      `  --version ${v} -n ipa-store -f my-values.yaml`,
      "helm test ipa-store -n ipa-store",
    ].join("\n"),
    guide: doc("kubernetes"),
    guideLabel: "Kubernetes guide",
  },
]

export function Deploy() {
  const [tab, setTab] = useState(0)
  const o = options[tab]
  return (
    <section id="deploy" aria-labelledby="deploy-title" className="mx-auto max-w-6xl px-5 py-16 sm:px-8 md:py-24">
      <Reveal>
        <SectionHeading id="deploy-title" overline="Deploy" intro={`Each release publishes the backend and frontend images and the Helm chart to GHCR at the same version, ${v} today.`}>
          Up and running in an afternoon
        </SectionHeading>
      </Reveal>

      <div className="grid gap-10 lg:grid-cols-[1.15fr_0.85fr]">
        <Reveal className="min-w-0">
          <div role="tablist" aria-label="Deployment" className="flex flex-wrap gap-2">
            {options.map((x, i) => (
              <button
                key={x.id}
                type="button"
                role="tab"
                id={`deploy-tab-${x.id}`}
                aria-selected={tab === i}
                aria-controls="deploy-panel"
                tabIndex={tab === i ? 0 : -1}
                onClick={() => setTab(i)}
                onKeyDown={(e) => {
                  if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
                    e.preventDefault()
                    const n = (i + 1) % options.length
                    setTab(n)
                    document.getElementById(`deploy-tab-${options[n].id}`)?.focus()
                  }
                }}
                className={cn(
                  focus,
                  "inline-flex min-h-11 items-center gap-2 rounded-full border px-4 text-[15px] font-semibold transition-colors",
                  tab === i ? "border-transparent bg-foreground text-background" : "border-border bg-card text-muted-foreground hover:text-foreground",
                )}
              >
                <x.icon aria-hidden="true" className="size-4" />
                {x.label}
              </button>
            ))}
          </div>
          <div id="deploy-panel" role="tabpanel" aria-labelledby={`deploy-tab-${o.id}`} className="mt-5">
            <p className="mb-4 text-muted-foreground">{o.blurb}</p>
            <CodeBlock code={o.code} label="Shell" />
            <p className="mt-4 text-[15px] text-muted-foreground">
              First set up your{" "}
              <a href={doc("apple-signing")} className={cn(focus, "rounded-sm text-accent underline underline-offset-4")}>
                Apple signing files
              </a>{" "}
              and{" "}
              <a href={doc("authentik")} className={cn(focus, "rounded-sm text-accent underline underline-offset-4")}>
                identity provider
              </a>
              , then follow the{" "}
              <a href={o.guide} className={cn(focus, "rounded-sm font-semibold text-accent underline underline-offset-4")}>
                {o.guideLabel}
              </a>
              .
            </p>
          </div>
        </Reveal>

        <Reveal delay={120}>
          <h3 className="text-2xl tracking-[-0.02em]">What you need</h3>
          <ul role="list" className="mt-5 space-y-3">
            {requirements.map((r) => (
              <li key={r.title}>
                <a href={r.link} className={cn(focus, "group block rounded-card border border-border bg-card p-4 transition-colors hover:border-outline")}>
                  <span className="flex items-center justify-between gap-3 font-semibold">
                    {r.title}
                    <ArrowRight aria-hidden="true" className="size-4 shrink-0 text-muted-foreground transition-transform group-hover:translate-x-0.5 group-hover:text-foreground" />
                  </span>
                  <span className="mt-1 block text-[15px] text-muted-foreground">{r.text}</span>
                </a>
              </li>
            ))}
          </ul>
        </Reveal>
      </div>
    </section>
  )
}
