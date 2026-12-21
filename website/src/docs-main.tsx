import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import "./index.css"
import DocsPage from "@/components/DocsPage"

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <DocsPage />
  </StrictMode>,
)
