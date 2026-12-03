// Screenshot loop (CLAUDE.md): `npm run shots` writes screenshots/{390,768,1440}-{feed,redline,empty}.png.
// Local only (ADR-0007): not run in CI. Point SHOTS_BASE_URL at a running app (dev server
// proxying to a backend in replay mode, or the deployed URL); default is the Vite dev server.
import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "tests/visual",
  outputDir: "test-results",
  fullyParallel: false,
  retries: 0,
  reporter: "list",
  use: {
    baseURL: process.env["SHOTS_BASE_URL"] ?? "http://localhost:5173",
    browserName: "chromium",
    deviceScaleFactor: 1,
    colorScheme: "light",
  },
});
