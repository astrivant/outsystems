/** Execute serialized browser-to-IIS-to-SQL acceptance against one disposable database. */
import { defineConfig } from "@playwright/test";
import { join } from "node:path";
import { repositoryRoot } from "../../configuration.mjs";
import { loadFixture } from "./configuration.mjs";

const fixture = loadFixture();
const evidence = join(repositoryRoot, ".cache/iis-e2e/evidence");

export default defineConfig({
  testDir: ".",
  testMatch: "live.spec.mjs",
  outputDir: join(evidence, "test-results"),
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["junit", { outputFile: join(evidence, "junit.xml") }]],
  use: {
    baseURL: fixture.gatewayURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: {
    command: "npm run test:iis:gateway",
    cwd: repositoryRoot,
    url: fixture.gatewayURL + "/healthz",
    reuseExistingServer: false,
    timeout: 60_000,
    stdout: "pipe",
    stderr: "pipe",
  },
  projects: ["chromium", "firefox"].flatMap((browserName) => [
    { name: browserName + "-desktop", use: { browserName, viewport: { width: 1280, height: 800 } } },
    { name: browserName + "-phone", use: { browserName, viewport: { width: 390, height: 844 } } },
  ]),
});
