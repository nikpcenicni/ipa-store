/** Joins class names, skipping empty ones. */
export const cn = (...c: (string | false | null | undefined)[]) => c.filter(Boolean).join(" ")

/** The focus ring every link and button carries. */
export const focus =
  "outline-hidden focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-background"
