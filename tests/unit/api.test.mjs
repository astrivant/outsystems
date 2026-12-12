import test from "node:test";
import assert from "node:assert/strict";
import { createApiClient } from "../../src/api.mjs";

test("Pages selects the explicit simulated runtime", async () => {
  const client = createApiClient(async () => new Response('{"mode":"simulated"}'));
  assert.equal(await client.mode(), "simulated");
});

test("live work uses same-origin bounded routes and preserves the retry identity", async () => {
  const observed = [];
  const client = createApiClient(async (path, options) => {
    observed.push({ path, options });
    return new Response(path.includes("items")
      ? JSON.stringify(["airwave", "field", "link"].map((id) => ({ id, stock: 2 }))) : '{"stock":1}');
  });
  assert.equal((await client.catalog()).length, 3);
  assert.equal(await client.order("airwave", "synthetic-request"), 1);
  assert.equal(observed[1].path, "/demo/write/orders");
  assert.deepEqual(JSON.parse(observed[1].options.body), { itemId: "airwave", requestId: "synthetic-request" });
  assert.equal(observed[1].options.credentials, "omit");
});

test("partial catalogs and unavailable services preserve the last application state", async () => {
  await assert.rejects(createApiClient(async () => new Response("[]")).catalog(), /invalid inventory/);
  await assert.rejects(createApiClient(async () => new Response("{}", { status: 503 })).order("link", "retry"), /unavailable/);
});
