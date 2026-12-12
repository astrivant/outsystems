import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./e2e",
  retries: process.env.CI ? 1 : 0,
  use: { baseURL: "http://127.0.0.1:4173" },
  webServer: { command: "npm run preview -- --host 127.0.0.1 --strictPort", url: "http://127.0.0.1:4173", reuseExistingServer: !process.env.CI },
  projects: ["chromium", "firefox"].flatMap((browserName) => [
    { name: browserName + "-desktop", use: { browserName, viewport: { width: 1280, height: 800 } } },
    { name: browserName + "-phone", use: { browserName, viewport: { width: 390, height: 844 } } },
  ]),
});
