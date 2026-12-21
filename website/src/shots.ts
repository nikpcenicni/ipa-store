// The screenshots in docs/screenshots, used as they are (one copy, shared with the README).
import appsDark from "../../docs/screenshots/6-apps-iphone-dark.png"
import apps from "../../docs/screenshots/1-apps-iphone.png"
import install from "../../docs/screenshots/2-install-iphone.png"
import register from "../../docs/screenshots/3-register-iphone.png"
import adminDevices from "../../docs/screenshots/4-admin-devices.png"
import adminSources from "../../docs/screenshots/5-admin-sources.png"
import adminApp from "../../docs/screenshots/7-admin-app.png"
import adminSource from "../../docs/screenshots/8-admin-source.png"
import adminAudit from "../../docs/screenshots/9-admin-audit.png"

export interface Shot {
  src: string
  width: number
  height: number
  alt: string
  caption: string
}

export const phone = {
  apps: { src: apps, width: 780, height: 1688, alt: "The Apps page on iPhone: app cards grouped by category, with ratings", caption: "Apps" },
  appsDark: { src: appsDark, width: 780, height: 1688, alt: "The Apps page on iPhone in dark mode", caption: "Apps, dark mode" },
  install: { src: install, width: 780, height: 1688, alt: "An app's page on iPhone with its rating, version, Install button and release notes", caption: "Install" },
  register: { src: register, width: 780, height: 1978, alt: "The My devices page on iPhone, with the steps to register and the user's own device", caption: "Register a device" },
} satisfies Record<string, Shot>

export const admin: Shot[] = [
  { src: adminDevices, width: 1440, height: 1589, alt: "Admin Devices: devices with their owner, iOS version and status, the quota, and the certificate and profile expiry dates", caption: "Devices and the quota" },
  { src: adminSources, width: 1440, height: 1000, alt: "Admin Sources: AltStore and GitHub sources shown as folders of apps", caption: "Sources" },
  { src: adminSource, width: 1440, height: 1000, alt: "A source with its automation switches, sign and publish, and its apps", caption: "Automation" },
  { src: adminApp, width: 1440, height: 1510, alt: "An app in the admin view, with its GitHub link, category and bundle ID settings", caption: "An app" },
  { src: adminAudit, width: 1440, height: 1000, alt: "The audit log with its filters and the CSV download", caption: "Audit log" },
]
