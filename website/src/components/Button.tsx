import { cn, focus } from "@/cn"

const variants = {
  primary: "brand-gradient text-white shadow-lg shadow-brand-2/25 hover:brightness-110",
  outline: "border border-outline bg-card text-foreground hover:border-foreground/60",
  ghost: "text-foreground hover:bg-border-soft",
}

/** A link styled as a button. Every one is at least 44px tall. */
export function ButtonLink({
  href,
  children,
  variant = "primary",
  size = "md",
  className,
  ...rest
}: React.AnchorHTMLAttributes<HTMLAnchorElement> & {
  variant?: keyof typeof variants
  size?: "sm" | "md" | "lg"
}) {
  return (
    <a
      href={href}
      {...(href?.startsWith("http") ? { rel: "noopener" } : {})}
      className={cn(
        focus,
        "inline-flex items-center justify-center gap-2 rounded-control font-semibold transition-[filter,border-color,background-color] [&_svg]:size-[1.1em] [&_svg]:shrink-0",
        size === "sm" && "min-h-11 px-4 text-[15px]",
        size === "md" && "min-h-12 px-5",
        size === "lg" && "min-h-14 px-6 text-[17px]",
        variants[variant],
        className,
      )}
      {...rest}
    >
      {children}
    </a>
  )
}
