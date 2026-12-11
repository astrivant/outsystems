export const items = [
  { id: "airwave", name: "Airwave Headphones", category: "Audio", price: 89, stock: 12, art: "headphones", tone: "mint", blurb: "Over-ear sound for the everyday." },
  { id: "link", name: "Link USB-C Hub", category: "Accessories", price: 49, stock: 8, art: "hub", tone: "peach", blurb: "Six ports, one tidy desk." },
  { id: "field", name: "Field Power Bank", category: "Power", price: 39, stock: 5, art: "battery", tone: "blue", blurb: "Pocket-sized power for the road." },
];
export const categories = ["All", ...items.map((item) => item.category)];
export function filterItems(catalog, keyword, category) {
  const query = keyword.trim().toLowerCase();
  return catalog.filter((item) => (category === "All" || item.category === category)
    && (item.name + " " + item.blurb + " " + item.category).toLowerCase().includes(query));
}
function adjust(catalog, id, delta) {
  const item = catalog.find((entry) => entry.id === id);
  if (!item) throw new Error("That device is no longer available.");
  if (item.stock + delta < 0) throw new Error("This item is out of stock.");
  return catalog.map((entry) => entry.id === id ? { ...entry, stock: entry.stock + delta } : entry);
}
export function order(catalog, id) { return adjust(catalog, id, -1); }
export function restock(catalog, id) { return adjust(catalog, id, 5); }
