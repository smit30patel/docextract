import { defineConfig } from "@playwright/test";

// Smoke test: real backend (offline "fake" LLM, SQLite) + the production frontend build.
// Locally, servers already running on :8000 / :3000 are reused.
// Run: npm run build && npm run test:e2e
// Against the deployed site instead: E2E_BASE_URL=https://docextract-one.vercel.app npm run test:e2e
const liveUrl = process.env.E2E_BASE_URL;
const backendEnv = {
  DATABASE_URL: "sqlite:///./e2e.db",
  LLM_PROVIDER: "fake",
  STORAGE_DIR: "storage-e2e",
  CORS_ORIGINS: "http://localhost:3000",
};

export default defineConfig({
  testDir: "./e2e",
  timeout: liveUrl ? 180_000 : 60_000, // a sleeping free API can take a minute to wake
  retries: process.env.CI ? 1 : 0,
  use: {
    baseURL: liveUrl ?? "http://localhost:3000",
    viewport: { width: 1440, height: 900 },
    trace: "off",
  },
  webServer: liveUrl
    ? undefined
    : [
        {
          command:
            "rm -f e2e.db && uv run alembic upgrade head && uv run uvicorn app.main:app --port 8000",
          cwd: "../backend",
          env: backendEnv,
          url: "http://localhost:8000/health",
          reuseExistingServer: !process.env.CI,
          timeout: 120_000,
        },
        {
          command: "npm run start -- -p 3000",
          url: "http://localhost:3000",
          reuseExistingServer: !process.env.CI,
          timeout: liveUrl ? 180_000 : 60_000, // a sleeping free API can take a minute to wake
        },
      ],
});
