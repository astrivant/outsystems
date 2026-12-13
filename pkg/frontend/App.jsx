import React, { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { items, order } from "./model.mjs";
import { recordRequest, createApiClient } from "./api.mjs";
import "./style.css";

const formatPrice = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const api = createApiClient();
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
  const [catalog, setCatalog] = useState(demoItems);
  const [pick, setPick] = useState(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const [mode, setMode] = useState("loading");
  const [pending, setPending] = useState(false);
  useEffect(() => {
    let active = true;
    (async () => {
      try {
        const selected = await api.mode();
        if (selected === "live") {
          const rows = await api.catalog();
          if (active) setCatalog(items.map((item) => ({ ...item, stock: rows.find((row) => row.id === item.id).stock })));
        } else { recordRequest("catalog"); }
        if (active) setMode(selected);
      } catch (err) { if (active) { setError(err.message); setMode("unavailable"); } }
    })();
    return () => { active = false; };
  }, []);
  useEffect(() => { if (mode === "simulated") saveStock(catalog); }, [catalog, mode]);

  async function handle(item) {
    setError(""); setNotice("");
    setPending(true);
    try {
      let updated;
      if (mode === "live") {
        const key = "outsystems-pending-" + item.id;
        let requestId;
        try { requestId = localStorage.getItem(key); } catch { /* The current call still owns its identity. */ }
        requestId ||= crypto.randomUUID();
        try { localStorage.setItem(key, requestId); } catch { /* Uncertain delivery still preserves this call's UUID. */ }
        setNotice("Waiting for the order's committed result.");
        let stock;
        try {
          stock = await api.order(item.id, requestId);
        } catch (failure) {
          if (failure.status === 409) {
            try { localStorage.removeItem(key); } catch { /* Storage availability leaves the terminal result visible. */ }
          }
          throw failure;
        }
        try { localStorage.removeItem(key); } catch { /* Replaying the retained UUID returns the same receipt. */ }
        updated = catalog.map((entry) => entry.id === item.id ? { ...entry, stock } : entry);
      } else {
        updated = order(catalog, item.id);
        recordRequest("order");
      }
      setCatalog(updated);
      setPick(null);
      setNotice((mode === "live" ? "Test order recorded for " : "Mock order placed for ") + item.name + ". No payment was taken.");
    } catch (err) { setError(err.message); }
    finally { setPending(false); }
  }

  return <>
    <header className="top"><div className="wrap masthead">
      <div className="brand"><img width="36" height="36" src="/relay.svg" alt=""/>Relay Supply</div>
      <span className="stamp">{mode === "live" ? "Live outsystems" : "Local demo"}</span>
    </div></header>
    <main className="wrap">
      <h1 id="catalog">Device catalog</h1>
      <div role="status" aria-live="polite" className="feedback">{notice}</div>
      {error && <p role="alert" className="error">{error}</p>}
      <section aria-labelledby="catalog">
          <div className="grid">{catalog.map((item) => <article key={item.id} className="card">
            <div className={"visual " + item.tone}><Art name={item.art}/></div>
            <div className="card-body"><div className="card-top"><span>{item.category}</span><span>{item.stock > 0 ? item.stock + " in stock" : "Out of stock"}</span></div>
              <h2>{item.name}</h2><p>{item.blurb}</p><div className="card-bottom"><strong>{formatPrice.format(item.price)}</strong>
              <button type="button" disabled={item.stock <= 0 || pending || mode === "loading" || mode === "unavailable"} onClick={() => { setPick(item.id); setNotice(""); setError(""); }} aria-label={"Order " + item.name}>Order</button></div>
              {pick === item.id && <div className="confirm"><span>Place this mock order?</span><div>
                <button type="button" disabled={pending} onClick={() => handle(item)}>Confirm order</button>
                <button className="secondary" type="button" onClick={() => setPick(null)}>Cancel</button></div></div>}
            </div></article>)}</div>
      </section>
    </main>
    <footer className="wrap"><b>Relay Supply</b><span>Fictional storefront. Test inventory only.</span></footer>
  </>;
}
createRoot(document.getElementById("root")).render(<App />);
