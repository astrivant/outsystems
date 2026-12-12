export const traceStorageKey = "relay-supply-request-log-v1";
const routes = {
  catalog: ["GET", "/demo/read/items", "iis-read", "win-iis-read-od"],
  order: ["POST", "/demo/write/orders", "iis-write", "win-iis-write-od"],
};

export function describeRequest(action, origin, timestamp = new Date().toISOString()) {
  const route = routes[action];
  if (!route) throw new Error("Unknown demo route: " + action);
  const [method, path, service, nodePool] = route;
  return { timestamp, mode: "simulated", method, path, url: new URL(path, origin).href,
    gateway: "public-https", intendedService: service, intendedNodePool: nodePool, sent: false };
}

export function recordRequest(action, browser = window, logger = console) {
  const trace = describeRequest(action, browser.location.origin);
  try {
    const saved = JSON.parse(browser.localStorage.getItem(traceStorageKey) || "[]");
    const previous = Array.isArray(saved) ? saved : [];
    browser.localStorage.setItem(traceStorageKey, JSON.stringify([...previous, trace].slice(-100)));
  } catch { /* Storage can be unavailable; the console trace still works. */ }
  logger.info("[Relay trace] SIMULATED " + trace.method + " " + trace.path
    + " -> " + trace.intendedService + " / " + trace.intendedNodePool, trace);
  return trace;
}

export function createApiClient(fetcher = fetch) {
  async function response(path, options = {}) {
    const result = await fetcher(path, { ...options, credentials: "omit", cache: "no-store" });
    if (!result.ok) throw new Error("The lab service is busy or unavailable (" + result.status + ").");
    return result.json();
  }
  return {
    async mode() {
      const result = await fetcher("/runtime.json", { cache: "no-store", credentials: "omit" });
      if (result.status === 404) return "simulated";
      if (!result.ok) throw new Error("The lab configuration is unavailable.");
      const settings = await result.json();
      if (settings.mode !== "live" && settings.mode !== "simulated") throw new Error("The lab mode is invalid.");
      return settings.mode;
    },
    async catalog() {
      const rows = await response("/demo/read/items");
      const expected = ["airwave", "field", "link"];
      if (!Array.isArray(rows) || rows.length !== expected.length
        || rows.map((row) => row.id).sort().join() !== expected.join()
        || rows.some((row) => !Number.isSafeInteger(row.stock) || row.stock < 0)) {
        throw new Error("The lab returned an invalid inventory.");
      }
      return rows;
    },
    async order(itemId, requestId) {
      const result = await response("/demo/write/orders", {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ itemId, requestId }),
      });
      if (!Number.isSafeInteger(result.stock) || result.stock < 0) throw new Error("The lab returned an invalid stock count.");
      return result.stock;
    },
  };
}
