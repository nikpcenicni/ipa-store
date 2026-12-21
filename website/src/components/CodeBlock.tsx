import { Check, Copy } from "lucide-react"
import { useState } from "react"
import { cn, focus } from "@/cn"

/** A shell snippet with a copy button. */
export function CodeBlock({ code, label }: { code: string; label: string }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(code)
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    } catch {
      /* clipboard blocked: the text is still selectable */
    }
  }
  return (
    <div className="relative rounded-card border border-border bg-[#0f1116] text-[#e6e8ee]">
      <div className="flex items-center justify-between border-b border-white/10 py-1 pr-1 pl-4">
        <span className="text-[12px] font-semibold tracking-[0.06em] text-white/60 uppercase">{label}</span>
        <button
          type="button"
          onClick={copy}
          className={cn(focus, "inline-flex min-h-11 items-center gap-2 rounded-control px-3 text-[14px] text-white/75 hover:bg-white/10 hover:text-white")}
        >
          {copied ? <Check aria-hidden="true" className="size-4" /> : <Copy aria-hidden="true" className="size-4" />}
          <span aria-live="polite">{copied ? "Copied" : "Copy"}</span>
        </button>
      </div>
      <pre className="overflow-x-auto p-4 font-mono text-[13.5px] leading-relaxed">
        <code>{code}</code>
      </pre>
    </div>
  )
}
