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
