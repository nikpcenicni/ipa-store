import { useRef, useState } from "react"
import { Phone } from "@/components/Phone"
import { Reveal } from "@/components/Reveal"
import { SectionHeading } from "@/components/SectionHeading"
import { cn, focus } from "@/cn"
import { admin, native, phone } from "@/shots"

const nativePhones = [native.apps, native.app, native.admin]
const phones = [phone.apps, phone.install, phone.register, phone.appsDark]

export function Screenshots() {
  const [tab, setTab] = useState(0)
  const tabs = useRef<(HTMLButtonElement | null)[]>([])
  const onKey = (e: React.KeyboardEvent) => {
    const next = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0
    if (!next) return
    e.preventDefault()
    const i = (tab + next + admin.length) % admin.length
    setTab(i)
    tabs.current[i]?.focus()
  }

  return (
    <section id="screenshots" aria-labelledby="shots-title" className="border-y border-border bg-card/60">
      <div className="mx-auto max-w-6xl px-5 py-16 sm:px-8 md:py-24">
        <Reveal>
          <SectionHeading id="shots-title" overline="Screenshots" intro="A store your users open in Safari on their iPhone, and an admin that works on a phone too.">
            Made for the iPhone it installs on
          </SectionHeading>
        </Reveal>

        <ul role="list" className="-mx-5 flex snap-x snap-mandatory gap-5 overflow-x-auto px-5 pb-4 sm:-mx-8 sm:px-8 lg:mx-0 lg:grid lg:grid-cols-4 lg:overflow-visible lg:px-0">
          {phones.map((s, i) => (
            <Reveal as="li" key={s.caption} delay={i * 90} className="w-[62%] max-w-[250px] shrink-0 snap-center sm:w-[40%] lg:w-auto lg:max-w-none">
              <figure>
                <Phone shot={s} />
                <figcaption className="mt-3 text-center text-[15px] text-muted-foreground">{s.caption}</figcaption>
              </figure>
            </Reveal>
          ))}
        </ul>

        <Reveal className="mt-14">
          <h3 className="text-2xl tracking-[-0.02em]">The iPhone and iPad app</h3>
          <p className="mt-2 max-w-2xl text-muted-foreground">Optional, and signed by your store like any other app. Admins get their pages in it too.</p>
        </Reveal>
        <ul role="list" className="-mx-5 mt-5 flex snap-x snap-mandatory items-center gap-5 overflow-x-auto px-5 pb-4 sm:-mx-8 sm:px-8 lg:mx-0 lg:grid lg:grid-cols-[1fr_1fr_1fr_1.65fr] lg:overflow-visible lg:px-0">
          {nativePhones.map((s, i) => (
            <Reveal as="li" key={s.caption} delay={i * 90} className="w-[62%] max-w-[250px] shrink-0 snap-center sm:w-[40%] lg:w-auto lg:max-w-none">
              <figure>
                <Phone shot={s} />
                <figcaption className="mt-3 text-center text-[15px] text-muted-foreground">{s.caption}</figcaption>
              </figure>
            </Reveal>
          ))}
          <Reveal as="li" delay={270} className="w-[86%] max-w-[420px] shrink-0 snap-center sm:w-[60%] lg:w-auto lg:max-w-none">
            <figure>
              <div className="rounded-[1.6rem] border-[8px] border-[#1d1f24] bg-black shadow-2xl shadow-black/30">
                <img src={native.ipad.src} width={native.ipad.width} height={native.ipad.height} alt={native.ipad.alt} decoding="async" className="block h-auto w-full rounded-[1.1rem]" />
              </div>
              <figcaption className="mt-3 text-center text-[15px] text-muted-foreground">{native.ipad.caption}</figcaption>
            </figure>
          </Reveal>
        </ul>

        <Reveal className="mt-14">
          <h3 className="text-2xl tracking-[-0.02em]">The admin</h3>
          <div role="tablist" aria-label="Admin screenshots" className="mt-4 flex flex-wrap gap-2" onKeyDown={onKey}>
            {admin.map((s, i) => (
              <button
                key={s.caption}
                ref={(el) => {
                  tabs.current[i] = el
                }}
                type="button"
                role="tab"
                id={`admin-tab-${i}`}
                aria-selected={tab === i}
                aria-controls="admin-panel"
                tabIndex={tab === i ? 0 : -1}
                onClick={() => setTab(i)}
                className={cn(
                  focus,
                  "min-h-11 rounded-full border px-4 text-[15px] font-semibold transition-colors",
                  tab === i ? "border-transparent bg-foreground text-background" : "border-border bg-card text-muted-foreground hover:text-foreground",
                )}
              >
                {s.caption}
              </button>
            ))}
          </div>
          <div id="admin-panel" role="tabpanel" aria-labelledby={`admin-tab-${tab}`} className="mt-5 overflow-hidden rounded-card border border-border bg-card shadow-2xl shadow-black/10">
            <div aria-hidden="true" className="flex items-center gap-1.5 border-b border-border px-4 py-3">
              <span className="size-3 rounded-full bg-[#ff5f57]" />
              <span className="size-3 rounded-full bg-[#febc2e]" />
              <span className="size-3 rounded-full bg-[#28c840]" />
              <span className="ml-3 truncate rounded-md bg-border-soft px-3 py-1 text-[12px] text-muted-foreground">ipa.example.com/admin</span>
            </div>
            <img
              key={admin[tab].src}
              src={admin[tab].src}
              width={admin[tab].width}
              height={admin[tab].height}
              alt={admin[tab].alt}
              decoding="async"
              className="block h-auto w-full"
            />
          </div>
        </Reveal>
      </div>
    </section>
  )
}
