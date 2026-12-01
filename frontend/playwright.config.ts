import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end checks against the real backend.
 *  - Default: the Vite dev server on :5173 (same-origin proxy to the API on :8000).
 *  - E2E_BASE_URL: a built deployment instead, e.g. the production image on http://localhost:8000
 *    or the Render URL. Nothing is started then.
 * Needs E2E_USERNAME / E2E_PASSWORD. global-setup.ts signs in once per run (the login endpoint is
 * rate limited) and every test reuses that session. Screenshots are written to ../design/out/.
 */
const BASE_URL = process.env.E2E_BASE_URL ?? "http://localhost:5173";

const DEPLOYED = Boolean(process.env.E2E_BASE_URL);

export default defineConfig({
  testDir: "./e2e",
  // A deployed target (a waking Render free instance, or the image on a busy laptop) answers more
  // slowly than the dev server, so assertions there get more time.
  timeout: DEPLOYED ? 120_000 : 60_000,
  expect: { timeout: DEPLOYED ? 15_000 : 5_000 },
  workers: 1,
  reporter: "list",
  globalSetup: "./e2e/global-setup.ts",
  use: {
    ...devices["Desktop Chrome"],
    baseURL: BASE_URL,
    storageState: "e2e/.auth/state.json",
    viewport: { width: 1440, height: 900 },
    deviceScaleFactor: 1,
    locale: "en-US",
  },
  ...(process.env.E2E_BASE_URL
    ? {}
    : { webServer: { command: "npm run dev", url: "http://localhost:5173/login", reuseExistingServer: true, timeout: 60_000 } }),
});
