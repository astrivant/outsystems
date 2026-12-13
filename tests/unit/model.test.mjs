import test from "node:test";
import assert from "node:assert/strict";
import { items, order } from "../../pkg/frontend/model.mjs";

test("mock order decrements only the selected device and leaves input unchanged", () => {
  const result = order(items, "airwave");
  assert.equal(result[0].stock, 11);
  assert.equal(items[0].stock, 12);
  assert.equal(result[1], items[1]);
});
test("out-of-stock and unknown devices fail", () => {
  assert.throws(() => order([{id:"empty",stock:0}],"empty"), /out of stock/);
  assert.throws(() => order(items, "unknown"), /no longer available/);
});

test("request trace is simulated, browser-local, and contains intended routing only", async () => {
  const { recordRequest, traceStorageKey } = await import("../../pkg/frontend/api.mjs");
  const memory = new Map();
  const messages = [];
  const browser = {
    location: { origin: "https://storefront.example.invalid" },
    localStorage: { getItem: (key) => memory.get(key), setItem: (key, value) => memory.set(key, value) },
    fetch() { throw new Error("The demo must not make API requests."); },
  };
  const logger = { info: (...args) => messages.push(args) };
  recordRequest("catalog", browser, logger);
  recordRequest("order", browser, logger);
  const saved = JSON.parse(memory.get(traceStorageKey));
  assert.deepEqual(saved.map((x) => [x.method, x.path, x.intendedNodePool]), [
    ["GET", "/demo/read/items", "win-iis-read-od"],
    ["POST", "/demo/write/orders", "win-iis-write-od"],
  ]);
  assert.ok(saved.every((x) => x.mode === "simulated" && x.sent === false));
  assert.equal(saved[0].url, "https://storefront.example.invalid/demo/read/items");
  assert.equal(messages.length, 2);
});
