/** Reject missing or remote IIS fixtures before any browser or SQL operation starts. */
import { test } from "node:test";
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { env, repositoryRoot } from "../configuration.mjs";
import assert from "node:assert/strict";
import { fixtureSettings } from "../e2e/iis/configuration.mjs";

const inputs = Object.freeze({
  IIS_E2E_STATE: ".cache/iis-e2e/state.json",
  IIS_E2E_GATEWAY_URL: "http://127.0.0.1:4174",
  IIS_E2E_READ_URL: "http://172.20.0.2",
  IIS_E2E_WRITE_URL: "http://172.20.0.3",
});

test("fixture parsing preserves its caller and canonicalizes local origins", () => {
  assert.deepEqual(fixtureSettings(inputs), {
    readURL: "http://172.20.0.2", writeURL: "http://172.20.0.3",
    gatewayURL: "http://127.0.0.1:4174", statePath: ".cache/iis-e2e/state.json",
  });
  assert.equal(inputs.IIS_E2E_READ_URL, "http://172.20.0.2");
  assert.ok(Object.isFrozen(fixtureSettings(inputs)));
});

test("fixture parsing rejects incomplete settings and accidental non-local targets", () => {
  for (const key of Object.keys(inputs)) assert.throws(() => fixtureSettings({ ...inputs, [key]: "" }));
  for (const target of ["https://172.20.0.2", "http://example.com", "http://8.8.8.8", "http://172.32.0.2",
    "http://user:secret@172.20.0.2", "http://172.20.0.2/demo", "http://172.20.0.2?x=1", "http://172.20.0.2/#fragment"]) {
    assert.throws(() => fixtureSettings({ ...inputs, IIS_E2E_READ_URL: target }));
  }
  assert.throws(() => fixtureSettings({ ...inputs, IIS_E2E_GATEWAY_URL: "http://172.20.0.1:4174" }));
  assert.throws(() => fixtureSettings({ ...inputs, IIS_E2E_WRITE_URL: inputs.IIS_E2E_READ_URL }));
});


test("preview discovery excludes live Windows tests without fixture environment", () => {
  const output = execFileSync("node", [
    join(repositoryRoot, "node_modules/@playwright/test/cli.js"), "test", "--list",
    "--config", "tests/e2e/playwright.config.mjs",
  ], {
    cwd: repositoryRoot, encoding: "utf8",
    env: { ...env, IIS_E2E_STATE: "", IIS_E2E_GATEWAY_URL: "", IIS_E2E_READ_URL: "", IIS_E2E_WRITE_URL: "" },
  });
  assert.match(output, /demo\.spec\.mjs/);
  assert.doesNotMatch(output, /live\.spec\.mjs/);
});
