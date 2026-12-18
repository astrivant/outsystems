import test from "node:test";
import assert from "node:assert/strict";
import { createApiClient } from "../../pkg/frontend/api.mjs";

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


test("queued orders poll durable completion with the original identity", async () => {
  const calls = [];
  const identity = "a0984127-700b-48ec-8670-171460380dd7";
  const states = [
    { state: "queued", requestId: identity, itemId: "airwave" },
    { state: "queued", requestId: identity },
    { state: "complete", requestId: identity, itemId: "airwave", stock: 11 },
  ];
  const client = createApiClient(async (path, options) => {
    calls.push({ path, options });
    return { ok: true, json: async () => states.shift() };
  }, async () => {});
  assert.equal(await client.order("airwave", identity), 11);
  assert.equal(calls.filter((call) => call.options.method === "POST").length, 1);
  assert.equal(calls[1].path, "/demo/read/orders/" + identity + "?itemId=airwave");
});
