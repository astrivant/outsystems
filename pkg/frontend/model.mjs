export const items = [
  { id: "airwave", name: "Airwave Headphones", category: "Audio", price: 89, stock: 12, art: "headphones", tone: "mint", blurb: "Over-ear sound for the everyday." },
  { id: "link", name: "Link USB-C Hub", category: "Accessories", price: 49, stock: 8, art: "hub", tone: "peach", blurb: "Six ports, one tidy desk." },
  { id: "field", name: "Field Power Bank", category: "Power", price: 39, stock: 5, art: "battery", tone: "blue", blurb: "Pocket-sized power for the road." },
];
export function order(catalog, id) {
  const item = catalog.find((entry) => entry.id === id);
  if (!item) throw new Error("That device is no longer available.");
  if (item.stock <= 0) throw new Error("This item is out of stock.");
  return catalog.map((entry) => entry.id === id ? { ...entry, stock: entry.stock - 1 } : entry);
}
