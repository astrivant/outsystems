import { expect, test } from "@playwright/test";

test("show all three product cards and place a browser-only mock order", async ({ page }) => {
  const consoleTraces = [];
  const sent = [];
  page.on("console", (message) => {
    if (message.text().startsWith("[Relay trace]")) consoleTraces.push(message.text());
  });
  page.on("request", (request) => {
    if (new URL(request.url()).pathname.startsWith("/demo/")) sent.push(request.url());
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Device catalog" })).toBeVisible();
  const cards = page.getByRole("article");
  await expect(cards).toHaveCount(3);
  await expect(cards.getByRole("heading")).toHaveText(["Airwave Headphones", "Link USB-C Hub", "Field Power Bank"]);
  await expect(page.getByRole("searchbox")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Retailer console" })).toHaveCount(0);
  const card = cards.filter({ has: page.getByRole("heading", { name: "Airwave Headphones" }) });
  await expect(card.getByText("12 in stock")).toBeVisible();
  await page.getByRole("button", { name: "Order Airwave Headphones" }).click();
  await page.getByRole("button", { name: "Confirm order" }).click();
  await expect(page.getByRole("status")).toContainText("Mock order placed");
  await expect(card.getByText("11 in stock")).toBeVisible();
  await page.reload();
  await expect(page.getByRole("article").filter({ hasText: "Airwave Headphones" }).getByText("11 in stock")).toBeVisible();
  expect(consoleTraces.some((line) => line.includes("SIMULATED GET /demo/read/items") && line.includes("win-iis-read-od"))).toBe(true);
  expect(consoleTraces.some((line) => line.includes("SIMULATED POST /demo/write/orders") && line.includes("win-iis-write-od"))).toBe(true);
  const saved = await page.evaluate(() => JSON.parse(localStorage.getItem("relay-supply-request-log-v1")));
  expect(saved.some((entry) => entry.path === "/demo/write/orders" && entry.sent === false)).toBe(true);
  expect(sent).toHaveLength(0);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize().width);
});

test('live mode sends role-specific requests and applies the returned stock', async ({ page }) => {
  await page.route('**/runtime.json', (route) => route.fulfill({ json: { mode: 'live' } }));
  await page.route('**/demo/read/items', (route) => route.fulfill({ json: [
    { id: 'airwave', stock: 12 }, { id: 'field', stock: 5 }, { id: 'link', stock: 8 },
  ] }));
  let submitted;
  await page.route('**/demo/write/orders', async (route) => {
    submitted = route.request().postDataJSON();
    await route.fulfill({ json: { stock: 11 } });
  });
  await page.goto('/');
  await expect(page.getByText('Live outsystems', { exact: true })).toBeVisible();
  await page.getByRole('button', { name: 'Order Airwave Headphones' }).click();
  await page.getByRole('button', { name: 'Confirm order', exact: true }).click();
  await expect(page.getByRole('status')).toContainText('Test order recorded');
  expect(submitted.itemId).toBe('airwave');
  expect(submitted.requestId).toMatch(/^[a-f0-9-]{36}$/);
});
