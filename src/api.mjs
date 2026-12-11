const root = "/demo";
export const apiMode = import.meta.env.VITE_DEMO_MODE === "api";
async function request(path, init = {}) {
  const response = await fetch(root + path, {
    ...init,
    credentials: "same-origin",
    headers: { Accept: "application/json", ...init.headers },
  });
  if (!response.ok) throw new Error("The demo service returned HTTP " + response.status + ".");
  return response.json();
}
function mutate(path, body) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "Idempotency-Key": crypto.randomUUID() },
    body: JSON.stringify(body),
  });
}
export const readItems = () => request("/read/items");
export const sendOrder = (id) => mutate("/write/orders", { itemId: id, quantity: 1 });
export const sendRestock = (id) => mutate("/write/stock-adjustments", { itemId: id, delta: 5 });
