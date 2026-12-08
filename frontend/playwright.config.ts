import { existsSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests: the real FastAPI backend and the Vite dev server, driven through Chromium.
 *
 * Default: a synthetic data directory is generated first (backend/tests/e2e_data.py, both datasets,
 * every pipeline stage), so the run needs no download and works in CI.
 * E2E_REAL=1: use the installation's own data directory (after scripts/setup.ps1) instead.
 */
const here = dirname(fileURLToPath(import.meta.url));
const real = process.env.E2E_REAL === "1";
const backend = resolve(here, "../backend");
const dataDir = resolve(here, "e2e/.data");
const apiPort = Number(process.env.E2E_API_PORT ?? 8011);
const webPort = Number(process.env.E2E_WEB_PORT ?? 5181);

function python(): string {
  if (process.env.LOGPULSE_PYTHON) return process.env.LOGPULSE_PYTHON;
  const win = resolve(backend, ".venv/Scripts/python.exe");
  const nix = resolve(backend, ".venv/bin/python");
  return existsSync(win) ? win : existsSync(nix) ? nix : "python";
}

const py = `"${python()}"`;
const serve = `${py} -m uvicorn logpulse.api.app:create_app --factory --host 127.0.0.1 --port ${apiPort}`;

export default defineConfig({
  testDir: "e2e",
  timeout: 60_000,
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${webPort}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: real ? serve : `${py} -m tests.e2e_data "${dataDir}" && ${serve}`,
      cwd: backend,
      url: `http://127.0.0.1:${apiPort}/api/health`,
      timeout: 180_000,
      reuseExistingServer: false,
      env: {
        ...(real ? {} : { LOGPULSE_DATA_DIR: dataDir }),
        // The advisor must not call a paid API from tests, even where credentials exist.
        LOGPULSE_ADVISOR_MODE: "offline",
      },
    },
    {
      // --bypass-lock: a developer's own dev server (port 5173) may be running; this one has its own port.
      command: `npm run dev -- --host 127.0.0.1 --port ${webPort} --strictPort --bypass-lock`,
      url: `http://127.0.0.1:${webPort}`,
      timeout: 60_000,
      reuseExistingServer: false,
      env: { LOGPULSE_API_URL: `http://127.0.0.1:${apiPort}` },
    },
  ],
});
