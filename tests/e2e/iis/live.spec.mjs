/** Exercise actual inventory transactions and failure recovery without API interception. */
import { expect, test } from "@playwright/test";
import { execFile } from "node:child_process";
import { randomUUID } from "node:crypto";
import { join } from "node:path";
import { promisify } from "node:util";
import { repositoryRoot } from "../../configuration.mjs";
import { loadFixture } from "./configuration.mjs";

const fixture = loadFixture();
const execute = promisify(execFile);

/** Run the owned, integrated-auth SQL control boundary and preserve its stderr audit output. */
async function database(action) {
  const result = await execute("powershell.exe", [
    "-NoLogo", "-NoProfile", "-NonInteractive", "-File",
    join(repositoryRoot, "tests/e2e/iis/Invoke-Sql.ps1"),
    "-StatePath", fixture.statePath, "-Action", action,
  ], { cwd: repositoryRoot, timeout: 90_000, maxBuffer: 64 * 1024 });
  if (result.stderr) console.error(result.stderr.trim());
  return action === "snapshot" ? JSON.parse(result.stdout) : undefined;
}

// Serial workers and a committed SQL reset isolate every viewport, browser and test.
test.beforeEach(async () => {
  await database("reset");
});

test("a browser order persists in SQL across page reloads", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Live outsystems", { exact: true })).toBeVisible();
  const card = page.getByRole("article").filter({ hasText: "Airwave Headphones" });
  await expect(card.getByText("12 in stock")).toBeVisible();
  await page.getByRole("button", { name: "Order Airwave Headphones" }).click();
  await page.getByRole("button", { name: "Confirm order", exact: true }).click();
  await expect(page.getByRole("status")).toContainText("Test order recorded");
  await expect(card.getByText("11 in stock")).toBeVisible();
  await page.reload();
  await expect(card.getByText("11 in stock")).toBeVisible();
  const saved = await database("snapshot");
  expect(saved.orders).toBe(1);
  expect(saved.inventory.find((item) => item.id === "airwave").stock).toBe(11);
});

test("concurrent retries apply one transaction and reject conflicting reuse", async ({ request }) => {
  const data = { itemId: "link", requestId: randomUUID() };
  const responses = await Promise.all(Array.from({ length: 2 }, () => request.post("/demo/write/orders", { data })));
  for (const response of responses) {
    expect(response.status()).toBe(200);
    expect(await response.json()).toEqual({ ...data, state: "complete", stock: 7 });
  }
  const receipt = await request.get("/demo/read/orders/" + data.requestId);
  expect(receipt.status()).toBe(200);
  expect(await receipt.json()).toEqual({ ...data, state: "complete", stock: 7 });
  const conflict = await request.post("/demo/write/orders", { data: { ...data, itemId: "field" } });
  expect(conflict.status()).toBe(409);
  const saved = await database("snapshot");
  expect(saved.orders).toBe(1);
  expect(saved.inventory).toEqual([
    { id: "airwave", stock: 12 }, { id: "field", stock: 5 }, { id: "link", stock: 7 },
  ]);
});

test("IIS roles and SQL grants enforce the read/write boundary", async ({ request }) => {
  await database("permissions");
  const readAsWrite = await request.post(fixture.readURL + "/demo/write/orders", {
    data: { itemId: "airwave", requestId: randomUUID() },
  });
  expect(readAsWrite.status()).toBe(404);
  expect((await request.get(fixture.writeURL + "/demo/read/items")).status()).toBe(404);
  const invalid = await request.post("/demo/write/orders", { data: { itemId: "airwave", requestId: "invalid" } });
  expect(invalid.status()).toBe(400);
  expect((await database("snapshot")).orders).toBe(0);
  for (const target of [fixture.readURL, fixture.writeURL]) {
    expect((await request.get(target + "/healthz")).status()).toBe(200);
    expect((await request.get(target + "/readyz")).status()).toBe(200);
    const metrics = await request.get(target + "/metrics");
    expect(metrics.status()).toBe(200);
    expect(await metrics.text()).toMatch(/relay_requests_total(?:\{[^}]*\})? \d+/);
  }
});

test("SQL exhaustion rejects an oversell without partial effects", async ({ request }) => {
  for (let index = 0; index < 5; index += 1) {
    const data = { itemId: "field", requestId: randomUUID() };
    const accepted = await request.post("/demo/write/orders", { data });
    expect(accepted.status()).toBe(200);
    expect(await accepted.json()).toEqual({ ...data, state: "complete", stock: 4 - index });
  }
  const rejectedWork = { itemId: "field", requestId: randomUUID() };
  const rejection = { ...rejectedWork, state: "rejected", stock: 0 };
  const rejected = await request.post("/demo/write/orders", { data: rejectedWork });
  expect(rejected.status()).toBe(409);
  expect(await rejected.json()).toEqual(rejection);
  const replay = await request.post("/demo/write/orders", { data: rejectedWork });
  expect(replay.status()).toBe(409);
  expect(await replay.json()).toEqual(rejection);
  const receipt = await request.get("/demo/read/orders/" + rejectedWork.requestId);
  expect(receipt.status()).toBe(409);
  expect(await receipt.json()).toEqual(rejection);
  const saved = await database("snapshot");
  expect(saved.orders).toBe(5);
  expect(saved.inventory.find((item) => item.id === "field").stock).toBe(0);
});

test("a SQL outage preserves liveness, withdraws readiness and recovers", async ({ page, request }) => {
  test.setTimeout(180_000);
  try {
    await database("pause");
    for (const target of [fixture.readURL, fixture.writeURL]) {
      expect((await request.get(target + "/healthz")).status()).toBe(200);
      expect((await request.get(target + "/readyz")).status()).toBe(503);
    }
    await page.goto("/");
    await expect(page.getByRole("alert")).toContainText("unavailable");
    for (const button of await page.getByRole("button", { name: /^Order / }).all()) {
      await expect(button).toBeDisabled();
    }
  } finally {
    await database("resume");
  }
  for (const target of [fixture.readURL, fixture.writeURL]) {
    await expect.poll(async () => (await request.get(target + "/readyz")).status(), { timeout: 45_000 }).toBe(200);
  }
  await page.reload();
  await expect(page.getByText("Live outsystems", { exact: true })).toBeVisible();
  await expect(page.getByRole("button", { name: "Order Airwave Headphones" })).toBeEnabled();
});
