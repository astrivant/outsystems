import test from "node:test";
import assert from "node:assert/strict";
import { filterItems, items, order, restock } from "../src/model.mjs";

test("filter combines search with category", () => {
  assert.deepEqual(filterItems(items, " hub ", "All").map((x) => x.id), ["link"]);
  assert.equal(filterItems(items, "hub", "Audio").length, 0);
});
test("mock order decrements only the selected device and leaves input unchanged", () => {
  const result = order(items, "airwave");
  assert.equal(result[0].stock, 11);
  assert.equal(items[0].stock, 12);
  assert.equal(result[1], items[1]);
});
test("out-of-stock and unknown devices fail; restock adds exactly five", () => {
  assert.throws(() => order([{id:"empty",stock:0}],"empty"), /out of stock/);
  assert.throws(() => restock(items, "unknown"), /no longer available/);
  assert.equal(restock(items, "link")[1].stock, 13);
});

test("request trace is simulated, browser-local, and contains intended routing only", async () => {
  const { recordRequest, traceStorageKey } = await import("../src/api.mjs");
  const memory = new Map();
  const messages = [];
  const browser = {
    location: { origin: "https://outsystems.astrivant.com" },
    localStorage: { getItem: (key) => memory.get(key), setItem: (key, value) => memory.set(key, value) },
    fetch() { throw new Error("The demo must not make API requests."); },
  };
  const logger = { info: (...args) => messages.push(args) };
  recordRequest("catalog", browser, logger);
  recordRequest("order", browser, logger);
  recordRequest("restock", browser, logger);
  const saved = JSON.parse(memory.get(traceStorageKey));
  assert.deepEqual(saved.map((x) => [x.method, x.path, x.intendedNodePool]), [
    ["GET", "/demo/read/items", "win-iis-read-od"],
    ["POST", "/demo/write/orders", "win-iis-write-od"],
    ["POST", "/demo/write/stock-adjustments", "win-iis-write-od"],
  ]);
  assert.ok(saved.every((x) => x.mode === "simulated" && x.sent === false));
  assert.equal(saved[0].url, "https://outsystems.astrivant.com/demo/read/items");
  assert.equal(messages.length, 3);
});
