// The documentation's pages, in reading order. Each page is a Markdown file already in the repo (paths relative to
// the repo root), rendered at build time by plugins/docs.ts, so the site never holds a second copy of the docs.
// A link in any of these files to another listed file becomes a link to its page; a link to any other file in the
// repo goes to GitHub. A link to a file or heading that doesn't exist fails the build.

export interface DocPageConfig {
  /** The page's address: docs.html?p=<slug>. Keep slugs stable; other sites may link to them. */
  slug: string
  file: string
  /** Shown in the sidebar and as the page's heading (the file's own # heading is dropped). */
  title: string
  summary: string
}

export interface DocGroupConfig {
  title: string
  pages: DocPageConfig[]
}

export const docGroups: DocGroupConfig[] = [
  {
    title: "Get started",
    pages: [
      {
        slug: "overview",
        file: "docs/install/README.md",
        title: "Installation overview",
        summary: "The deployment paths, what each step needs and how long it takes.",
      },
      {
        slug: "prerequisites",
        file: "docs/install/01-prerequisites.md",
        title: "Prerequisites",
        summary: "Accounts, a domain, a server and sizing.",
      },
      {
        slug: "apple-signing",
        file: "docs/install/02-apple-signing.md",
        title: "Apple signing material",
        summary: "The Distribution certificate, the App ID and the Ad Hoc profile, and optional App Store Connect automation.",
      },
      {
        slug: "authentik",
        file: "docs/install/03-oidc-authentik.md",
        title: "Identity provider: Authentik",
        summary: "Set up Authentik as the store's OIDC login, with an admin group.",
      },
      {
        slug: "keycloak",
        file: "docs/install/03-oidc-keycloak.md",
        title: "Identity provider: Keycloak",
        summary: "Set up a Keycloak realm and client for the store's login.",
      },
    ],
  },
  {
    title: "Install",
    pages: [
      {
        slug: "docker-compose",
        file: "docs/install/04-docker-compose.md",
        title: "Docker Compose",
        summary: "One Linux host with Caddy and automatic Let's Encrypt certificates. The recommended path.",
      },
      {
        slug: "kubernetes",
        file: "docs/install/05-kubernetes.md",
        title: "Kubernetes (Helm)",
        summary: "Install the Helm chart on an existing cluster, with Ingress or Gateway API.",
      },
      {
        slug: "first-run",
        file: "docs/install/06-first-run.md",
        title: "First run",
        summary: "The first admin, the first device and the first app.",
      },
    ],
  },
  {
    title: "Run the store",
    pages: [
      {
        slug: "operations",
        file: "docs/install/07-operations.md",
        title: "Operations",
        summary: "Backups, upgrades, yearly renewals, the device quota and monitoring.",
      },
      {
        slug: "manual-steps",
        file: "docs/manual-steps.md",
        title: "Manual steps",
        summary: "What a person has to do: OIDC, certificates, the Apple Portal loop and a device test.",
      },
      {
        slug: "apple-portal",
        file: "docs/apple-portal-steps.md",
        title: "Apple Developer Portal steps",
        summary: "The exact click-path for registering devices and regenerating the profile.",
      },
      {
        slug: "ios-app",
        file: "docs/install/10-ios-app.md",
        title: "iPhone and iPad app",
        summary: "Publish the store's native app, and how its sign-in works.",
      },
      {
        slug: "app-sync",
        file: "docs/install/11-app-sync.md",
        title: "App sync",
        summary: "An optional profile that lets the store read which versions of its apps a device has.",
      },
      {
        slug: "troubleshooting",
        file: "docs/install/08-troubleshooting.md",
        title: "Troubleshooting",
        summary: "Enrollment, login, signing, installing, sources and devices.",
      },
      {
        slug: "https",
        file: "docs/https.md",
        title: "HTTPS",
        summary: "Why iOS needs a trusted certificate, and how Caddy gets one.",
      },
      {
        slug: "ip-responsibility",
        file: "docs/ip-responsibility.md",
        title: "What you may distribute",
        summary: "The operator's responsibility for the apps they sign and share.",
      },
    ],
  },
  {
    title: "Reference",
    pages: [
      {
        slug: "api",
        file: "docs/api-contract.md",
        title: "API contract",
        summary: "Every endpoint, environment variable, shape and job.",
      },
      {
        slug: "roadmap",
        file: "ROADMAP.md",
        title: "Roadmap",
        summary: "Principles, status, known gaps and what's planned.",
      },
      {
        slug: "changelog",
        file: "CHANGELOG.md",
        title: "Changelog",
        summary: "Changes in each release, with upgrade notes.",
      },
    ],
  },
  {
    title: "Contribute",
    pages: [
      {
        slug: "contributing",
        file: "CONTRIBUTING.md",
        title: "Contributing",
        summary: "Ground rules, the workflow, changelog entries and versioning.",
      },
      {
        slug: "ios-app-development",
        file: "ios/README.md",
        title: "Developing the iOS app",
        summary: "Build, run and test the iPhone and iPad app.",
      },
      {
        slug: "local-development",
        file: "docs/install/09-local-development.md",
        title: "Local development",
        summary: "Run the store without certificates or an identity provider.",
      },
      {
        slug: "checklist",
        file: "tests/checklist.md",
        title: "Pre-launch checklist",
        summary: "The definition of done, with automatic and manual checks.",
      },
      {
        slug: "releasing",
        file: "docs/releasing.md",
        title: "Releasing",
        summary: "For maintainers: version bumps, tags, images and the Helm chart.",
      },
    ],
  },
]

export const GITHUB = "https://github.com/nikpcenicni/ipa-store"
