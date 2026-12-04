import { defineConfig } from "@playwright/test";

const PORT = 8765;

export default defineConfig({
  testDir: "e2e",
  fullyParallel: false,
  workers: 1,
  reporter: "list",
  outputDir: "test-results",
  use: { baseURL: `http://127.0.0.1:${PORT}/app/`, trace: "retain-on-failure" },
  // A real backend (temp SQLite, seeded offers) serving the build in dist/.
  webServer: {
    command: "uv run python -m tests.e2e_front.server web/dist",
    cwd: "..",
    url: `http://127.0.0.1:${PORT}/app/`,
    reuseExistingServer: false,
    timeout: 60_000,
  },
});
