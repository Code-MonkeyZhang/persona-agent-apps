/** Mobile entry, served at /apps/{name}/mobile. */

import { StrictMode } from "react"
import { createRoot } from "react-dom/client"
import { App } from "@/App"
import "./index.css"

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App platform="mobile" />
  </StrictMode>,
)
