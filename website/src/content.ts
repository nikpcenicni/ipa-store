// The home page's words and links, as plain data. Every claim here must stay true for the current release: check
// it against README.md, ROADMAP.md, CHANGELOG.md and the docs it links to. The version, release, highlights and
// milestones are not written here; plugins/docs.ts reads them from VERSION, CHANGELOG.md and ROADMAP.md.

import site from "virtual:site"

export const GITHUB = site.github

export const URLS = {
  github: GITHUB,
  releases: `${GITHUB}/releases`,
  issues: `${GITHUB}/issues`,
  newIssue: `${GITHUB}/issues/new`,
  developer: "https://pcenicni.dev",
}

/** A link to a docs page, optionally to a heading on it. */
export const doc = (slug: string, hash?: string) => `docs.html?p=${slug}${hash ? `#${hash}` : ""}`

export const navLinks = [
  { label: "How it works", href: "#how" },
  { label: "Features", href: "#features" },
  { label: "Screenshots", href: "#screenshots" },
  { label: "Deploy", href: "#deploy" },
  { label: "Roadmap", href: "#roadmap" },
]

export const tagline = "Your own iOS app store, for the people you choose."
export const intro =
  "A self-hosted Ad Hoc app store for a small private group. Friends and family sign in, register their iPhone or iPad once, and install apps you sign with your own Apple Developer account."

export type StepTone = "accent" | "warn" | "ok"

export const steps: { title: string; who: string; text: string; tone: StepTone; link: string }[] = [
  {
    title: "Sign in",
    who: "User",
    text: "Users log in with your identity provider over OIDC: Authentik, Keycloak or any provider that sends a groups claim.",
    tone: "accent",
    link: doc("authentik"),
  },
  {
    title: "Register the device",
    who: "User",
    text: "Safari installs a one-time enrollment profile that reports the iPhone's UDID with a single-use token. The device waits as pending.",
    tone: "warn",
    link: doc("first-run"),
  },
  {
    title: "Approve",
    who: "Admin",
    text: "An admin approves it. Approval stops at Apple's 100-device limit, with a warning at 80; disabled devices still count.",
    tone: "accent",
    link: doc("operations", "device-quota"),
  },
  {
    title: "Update the profile",
    who: "Admin or automatic",
    text: "Import the exported device list and regenerate the Ad Hoc profile in the Apple Developer Portal, or let the store do it through the App Store Connect API.",
    tone: "accent",
    link: doc("apple-portal"),
  },
  {
    title: "Re-sign and install",
    who: "Automatic",
    text: "Every published app is re-signed for the new device list, and users install over the air, in Safari or from the iPhone and iPad app.",
    tone: "ok",
    link: doc("troubleshooting", "installing"),
  },
]

export type FeatureIcon = "sources" | "signing" | "devices" | "automation" | "catalog" | "operations" | "app" | "installed" | "versions"

export const features: { icon: FeatureIcon; title: string; text: string; points: string[]; link: string }[] = [
  {
    icon: "sources",
    title: "Apps from anywhere you trust",
    text: "Add AltStore-format sources, GitHub releases or upload an IPA yourself.",
    points: [
      "Syncs on a schedule; each source can sign and publish new versions by itself",
      "Downloads only from allowlisted hosts, over https, checked on every redirect",
      "An app you uploaded moves to its source once one feeds it, with every version kept",
    ],
    link: doc("first-run"),
  },
  {
    icon: "signing",
    title: "Signed with your certificate",
    text: "zsign signs each app with your Apple Distribution certificate and Ad Hoc profile.",
    points: [
      "Approving a device re-signs every published app",
      "App extensions get their own entitlements; an app can be signed under its own bundle ID",
      "Warnings before the certificate or profile expires",
    ],
    link: doc("apple-signing"),
  },
  {
    icon: "app",
    title: "A native app for iPhone and iPad",
    text: "Optional. The whole store as an app, signed and updated by your own store like any other.",
    points: [
      "Browse, install, update, review and report, with Liquid Glass on iOS 26",
      "The admin too: approve devices, sign, publish, and see jobs and reports",
      "Several accounts, such as a personal and an admin one",
    ],
    link: doc("ios-app"),
  },
  {
    icon: "installed",
    title: "Knows what is installed",
    text: "Each device sees what it has, what needs an update and what is left to get.",
    points: [
      "Tracks what the store delivered to every registered device",
      "Optional app sync reads it from the device, with one permission and only for your store's apps",
      "Admins see on how many devices an app is, and which synced ones",
    ],
    link: doc("app-sync"),
  },
  {
    icon: "devices",
    title: "Devices and people",
    text: "See who owns which device, what is pending and how much of the quota is left.",
    points: [
      "Hard limit at 100 devices, warning at 80",
      "Import devices already registered with Apple, and assign owners from a file",
      "Names people can change, and the iOS version each device registered with",
    ],
    link: doc("operations", "device-ownership"),
  },
  {
    icon: "automation",
    title: "Apple automation, if you want it",
    text: "Off by default. Turn it on and the store talks to Apple for you, through the official App Store Connect API.",
    points: [
      "Registers approved devices and regenerates the profile",
      "Creates a Distribution certificate on demand",
      "Never browser automation; the manual path keeps working",
    ],
    link: doc("apple-signing", "27-optional-automate-with-the-app-store-connect-api"),
  },
  {
    icon: "catalog",
    title: "A store people like using",
    text: "A mobile-first catalog with light and dark mode, made for the iPhone it installs on.",
    points: [
      "Apps grouped by category, with search and sorting",
      "Ratings, reviews and Report a problem, with admin replies",
      "Install links that expire, only for people with an approved device",
    ],
    link: doc("api", "user-api"),
  },
  {
    icon: "versions",
    title: "Versions under control",
    text: "Every version of an app stays in its history, with its release notes and where it came from.",
    points: [
      "Publish the newest, or go back to an older one",
      "Unpublish a bad version; its install links stop at once",
      "Users are told when a re-signed app has to be deleted first",
    ],
    link: doc("first-run"),
  },
  {
    icon: "operations",
    title: "Easy to run",
    text: "One small Linux host with Docker Compose, or a Helm chart for your cluster.",
    points: [
      "Caddy with automatic Let's Encrypt certificates",
      "Audit log with CSV export, Prometheus metrics, Gotify and email notifications",
      "Rate-limited login and enrollment; Ingress or Gateway API on Kubernetes",
    ],
    link: doc("operations"),
  },
]

export const requirements: { title: string; text: string; link: string }[] = [
  {
    title: "Apple Developer Program membership",
    text: "Paid, individual or organization. Free accounts can't make Ad Hoc profiles. The quota is 100 devices per device type per membership year.",
    link: doc("prerequisites"),
  },
  {
    title: "A domain with HTTPS",
    text: "iOS only installs over-the-air apps from a host with a publicly trusted certificate. Caddy gets one from Let's Encrypt for you.",
    link: doc("https"),
  },
  {
    title: "An OIDC identity provider",
    text: "Authentik or Keycloak, with guides for both, or any provider that can put a group list in a claim.",
    link: doc("authentik"),
  },
  {
    title: "A small server",
    text: "1 vCPU and 1 GB of RAM is enough for Docker Compose; 2 GB is comfortable. Or an existing Kubernetes cluster.",
    link: doc("prerequisites", "host"),
  },
]

export const principles: { title: string; text: string }[] = [
  {
    title: "Ad Hoc only",
    text: "No Enterprise certificates, and no shared or leaked ones. Every install is signed for a device you registered with Apple.",
  },
  {
    title: "Your certificates stay yours",
    text: "Signing files live outside the repo, are mounted read-only and are only ever referenced by path.",
  },
  {
    title: "Login and enrollment are separate",
    text: "Signing in issues a single-use registration token; the iPhone reports its UDID with that token, never with a session.",
  },
  {
    title: "For a small private group",
    text: "Built for fewer than 20 people. Not for public or multi-tenant hosting, and never for getting around App Store DRM.",
  },
]
