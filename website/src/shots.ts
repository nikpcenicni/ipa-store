// The screenshots in docs/screenshots, used as they are (one copy, shared with the README).
import appsDark from "../../docs/screenshots/6-apps-iphone-dark.png"
import apps from "../../docs/screenshots/1-apps-iphone.png"
import install from "../../docs/screenshots/2-install-iphone.png"
import register from "../../docs/screenshots/3-register-iphone.png"
import adminDevices from "../../docs/screenshots/4-admin-devices.png"
import adminSources from "../../docs/screenshots/5-admin-sources.png"
import adminApp from "../../docs/screenshots/7-admin-app.png"

export interface Shot {
  src: string
  width: number
  height: number
  alt: string
  caption: string
}

export const phone = {
  apps: { src: apps, width: 390, height: 844, alt: "The Apps page on iPhone: app cards grouped by category, with ratings", caption: "Apps" },
  appsDark: { src: appsDark, width: 390, height: 844, alt: "The Apps page on iPhone in dark mode", caption: "Apps, dark mode" },
  install: { src: install, width: 390, height: 962, alt: "An app's page on iPhone with its Install button, version and reviews", caption: "Install" },
  register: { src: register, width: 390, height: 884, alt: "The Register page on iPhone, which installs the enrollment profile", caption: "Register a device" },
} satisfies Record<string, Shot>

export const admin: Shot[] = [
  { src: adminDevices, width: 1440, height: 1408, alt: "Admin Devices: pending and approved devices with filters and the device quota", caption: "Devices and the quota" },
  { src: adminSources, width: 1440, height: 1000, alt: "Admin Sources: AltStore and GitHub sources shown as folders of apps", caption: "Sources" },
  { src: adminApp, width: 1440, height: 1000, alt: "An app in the admin view, with every version, newest first", caption: "An app and its versions" },
]
