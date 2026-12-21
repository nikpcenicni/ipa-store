import path from "node:path"
import tailwindcss from "@tailwindcss/vite"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"
import { docs } from "./plugins/docs.ts"

const repo = path.resolve(import.meta.dirname, "..")

export default defineConfig({
  // Relative, so the build works at https://pcenicni.dev/ipa-store/ or any other path.
  base: "./",
  // The app's own icons (favicon.svg, favicon-32.png, apple-touch-icon.png), so there is one copy of the logo.
  publicDir: path.join(repo, "frontend/public"),
  build: {
    rollupOptions: {
      input: {
        main: path.resolve(import.meta.dirname, "index.html"),
        docs: path.resolve(import.meta.dirname, "docs.html"),
      },
    },
  },
  // Screenshots come straight from docs/screenshots and the Markdown from docs/, outside this folder.
  server: { fs: { allow: [repo] } },
  plugins: [react(), tailwindcss(), docs({ repo })],
  resolve: {
    alias: { "@": path.resolve(import.meta.dirname, "./src") },
  },
})
