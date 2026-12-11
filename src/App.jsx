import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { items, categories, filterItems, order, restock } from "./model.mjs";
import { apiMode, readItems, sendOrder, sendRestock } from "./api.mjs";
import "./style.css";

const formatPrice = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const storageKey = "relay-supply-stock-v1";
function demoItems() {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    return items.map((item) => ({ ...item, stock: Number.isSafeInteger(saved?.[item.id])
      && saved[item.id] >= 0 ? saved[item.id] : item.stock }));
  } catch { return items; }
}
function saveStock(catalog) {
  try { localStorage.setItem(storageKey, JSON.stringify(Object.fromEntries(catalog.map(({ id, stock }) => [id, stock])))); } catch { /* In-memory demo still works. */ }
}
function Art({ name }) {
  const shapes = {
    headphones: <><path d="M53 90V67a37 37 0 0 1 74 0v23" strokeWidth="7"/><rect x="47" y="77" width="20" height="32" rx="8"/><rect x="113" y="77" width="20" height="32" rx="8"/></>,
    hub: <><rect x="35" y="52" width="103" height="49" rx="12"/><path d="M138 76h14q9 0 9-10V53m-6-5h12v8h-12zM50 76h14m10 0h14m10 0h14" /></>,
    battery: <><rect x="60" y="40" width="60" height="75" rx="13"/><path d="M78 40v-7h24v7m-9 12L79 75h13l-4 19 15-25H90l3-17Z" /><path d="M77 103h26" /></>,
  };
  return <svg className="product-art" viewBox="0 0 180 144" aria-hidden="true" focusable="false"><circle cx="90" cy="72" r="57" className="orbit"/><g fill="none" stroke="currentColor" strokeWidth="4" strokeLinecap="round" strokeLinejoin="round">{shapes[name]}</g></svg>;
}
function App() {
  const [catalog, setCatalog] = useState(() => apiMode ? [] : demoItems());
  const [view, setView] = useState("shop");
  const [keyword, setKeyword] = useState("");
  const [category, setCategory] = useState("All");
  const [pick, setPick] = useState(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(apiMode);
  const selected = catalog.find((item) => item.id === pick);
  const visible = filterItems(catalog, keyword, category);
  useEffect(() => {
    if (!apiMode) return undefined;
    let active = true;
    readItems().then((data) => { if (active) setCatalog(data.items); })
      .catch((err) => { if (active) setError(err.message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  useEffect(() => { if (!apiMode) saveStock(catalog); }, [catalog]);

  function go(page) { setView(page); setPick(null); setNotice(""); setError(""); }
  async function handle(item, action) {
    if (busy) return;
    setBusy(true); setError(""); setNotice("");
    try {
      if (apiMode) {
        const data = await (action === "order" ? sendOrder(item.id) : sendRestock(item.id));
        if (!Number.isSafeInteger(data.stock) || data.stock < 0) throw new Error("Write succeeded, but returned no valid stock. Refresh before retrying.");
        setCatalog((list) => list.map((entry) => entry.id === item.id ? { ...entry, stock: data.stock } : entry));
      } else setCatalog(action === "order" ? order(catalog, item.id) : restock(catalog, item.id));
      setPick(null);
      setNotice(action === "order" ? "Mock order placed for " + item.name + ". No payment was taken." : "Added five units to " + item.name + ".");
    } catch (err) { setError(err.message); }
    finally { setBusy(false); }
  }

  return <>
    <header className="top"><div className="wrap masthead">
      <button className="brand" type="button" onClick={() => go("shop")}><img width="36" height="36" src="/relay.svg" alt=""/>Relay Supply</button>
      <nav aria-label="Demo views"><button type="button" aria-pressed={view === "shop"} onClick={() => go("shop")}>Storefront</button><button type="button" aria-pressed={view === "retail"} onClick={() => go("retail")}>Retailer console</button></nav>
    </div></header>
    <main className="wrap">
      <section className="hero"><div><p className="eyebrow">{view === "shop" ? "01 / Storefront" : "02 / Retailer console"}</p>
        <h1>{view === "shop" ? "Good gear. Easy orders." : "View and adjust stock."}</h1>
        <p>{view === "shop" ? "Browse three useful devices and place a mock order." : "See the same inventory as the storefront and add test stock."}</p></div>
        <div className="stamp"><span aria-hidden="true"></span>{apiMode ? "Connected demo" : "Local demo"}</div>
      </section>
      <div role="status" aria-live="polite" className="feedback">{notice}</div>
      {error && <p role="alert" className="error">{error}</p>}
      {loading ? <p role="status">Loading devices...</p> : view === "shop" ?
        <section aria-labelledby="catalog">
          <div className="toolbar"><h2 id="catalog">Device catalog</h2><label>Search devices<input type="search" value={keyword} onChange={(e) => setKeyword(e.target.value)} placeholder="Headphones, hub..."/></label></div>
          <div className="chips" aria-label="Device categories">{categories.map((c) => <button type="button" key={c} aria-pressed={category === c} onClick={() => setCategory(c)}>{c}</button>)}</div>
          {visible.length === 0 && <p>No devices match your filters.</p>}
          <div className="grid">{visible.map((item) => <article key={item.id} className="card">
            <div className={"visual " + item.tone}><Art name={item.art}/></div>
            <div className="card-body"><div className="card-top"><span>{item.category}</span><span>{item.stock > 0 ? item.stock + " in stock" : "Out of stock"}</span></div>
              <h3>{item.name}</h3><p>{item.blurb}</p><div className="card-bottom"><strong>{formatPrice.format(item.price)}</strong>
              <button type="button" disabled={item.stock <= 0 || busy} onClick={() => { setPick(item.id); setNotice(""); setError(""); }} aria-label={"Order " + item.name}>Order</button></div>
              {selected?.id === item.id && <div className="confirm"><span>Place this mock order?</span><div>
                <button type="button" disabled={busy} onClick={() => handle(item, "order")}>Confirm order</button>
                <button className="secondary" type="button" disabled={busy} onClick={() => setPick(null)}>Cancel</button></div></div>}
            </div></article>)}</div>
        </section> : <section aria-labelledby="inventory"><h2 id="inventory">Device inventory</h2><ul className="stock">{catalog.map((item) =>
            <li key={item.id}><div><strong>{item.name}</strong><span>{item.stock} in stock</span></div>
              <button type="button" disabled={busy} aria-label={"Restock " + item.name} onClick={() => handle(item, "restock")}>Add 5 units</button></li>)}</ul></section>}
    </main>
    <footer className="wrap"><b>Relay Supply</b><span>Fictional storefront. Test inventory only.</span></footer>
  </>;
}
createRoot(document.getElementById("root")).render(<App />);
