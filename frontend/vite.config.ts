// Dev server proxies /api to the Flask API on :5001 (CLAUDE.md commands), so the browser
// talks to one origin in development exactly as it does in production, where Flask serves
// the built files from dist/ (DESIGN.md §10.1). The proxy streams responses unbuffered, so
// the SSE stream passes through as-is. One dev-only quirk: when the API process dies, the
// proxy keeps the browser's open stream dangling instead of closing it, so `RECONNECTING…`
// only shows in dev after the next frame fails. In production Flask serves page and stream
// from one process and the drop is immediate.
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://localhost:5001",
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
  },
});
