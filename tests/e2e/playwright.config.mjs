import { defineConfig } from "@playwright/test";
import { join } from "node:path";
import { env, repositoryRoot } from "../configuration.mjs";

export default defineConfig({
  testDir: ".",
  testMatch: "**/*.spec.mjs",
  testIgnore: "**/iis/**",
  outputDir: join(repositoryRoot, ".cache/playwright/test-results"),
  retries: env.CI ? 1 : 0,
  use: {
    baseURL: "http://127.0.0.1:4173",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: "npm run preview -- --host 127.0.0.1 --strictPort",
    cwd: repositoryRoot,
    url: "http://127.0.0.1:4173",
    reuseExistingServer: !env.CI,
  },
  projects: ["chromium", "firefox"].flatMap((browserName) => [
    { name: browserName + "-desktop", use: { browserName, viewport: { width: 1280, height: 800 } } },
    { name: browserName + "-phone", use: { browserName, viewport: { width: 390, height: 844 } } },
  ]),
});
