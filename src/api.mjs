export const traceStorageKey = "relay-supply-request-log-v1";
const routes = {
  catalog: ["GET", "/demo/read/items", "iis-read", "win-iis-read-od"],
  order: ["POST", "/demo/write/orders", "iis-write", "win-iis-write-od"],
  restock: ["POST", "/demo/write/stock-adjustments", "iis-write", "win-iis-write-od"],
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
