import { fileURLToPath } from "node:url"
import { defineConfig } from "vite"
import react from "@vitejs/plugin-react"
import tailwindcss from "@tailwindcss/vite"

// The build lands in ../ui so the server always serves one known directory.
const here = fileURLToPath(new URL(".", import.meta.url))

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Assets must resolve under the /apps/{name}/ reverse proxy prefix.
  base: "./",
  resolve: {
    alias: { "@": fileURLToPath(new URL("src", import.meta.url)) },
  },
  build: {
    outDir: fileURLToPath(new URL("../ui", import.meta.url)),
    emptyOutDir: true,
    rollupOptions: {
      input: {
        main: `${here}index.html`,
        mobile: `${here}mobile.html`,
      },
    },
  },
  server: {
    // Development only: forward API and socket traffic to a locally running server.
    proxy: {
      "/api": "http://127.0.0.1:8960",
      "/ws": { target: "ws://127.0.0.1:8960", ws: true },
    },
  },
})
