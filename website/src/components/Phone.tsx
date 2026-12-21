import type { Shot } from "@/shots"
import { cn } from "@/cn"

/** A screenshot in a simple phone frame, cropped to the iPhone's 390×844 screen. */
export function Phone({ shot, className, decorative = false }: { shot: Shot; className?: string; decorative?: boolean }) {
  return (
    <div className={cn("rounded-[2.4rem] border-[7px] border-[#1d1f24] bg-black shadow-2xl shadow-black/30", className)}>
      <img
        src={shot.src}
        width={shot.width}
        height={shot.height}
        alt={decorative ? "" : shot.alt}
        decoding="async"
        className="block aspect-[390/844] h-auto w-full rounded-[1.9rem] object-cover object-top"
      />
    </div>
  )
}
