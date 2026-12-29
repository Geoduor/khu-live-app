import React, { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { getShopStores, getShopStore, shopImageUrl, shopLogoUrl, createShopOrder, getShopOrder } from "../api";
import LoadingState from "./LoadingState";
import ErrorState from "./ErrorState";
import HumanCheck, { humanCheckOn } from "./HumanCheck";
import { newAttemptId } from "../utils/checkoutAttempt";
import { STEPS, orderName, orderState, together, whyNotPaid } from "../utils/shopOrder";
import { todayKey } from "../utils/days";
import { friendlyDate, shortDate } from "../utils/khuDate";
import { BagIcon } from "./HeaderIcons";

const kes = (n) => `KES ${Number(n || 0).toLocaleString("en-KE")}`;
const CART_KEY = "khu_cart";
const ORDERS_KEY = "khu_shop_orders";
const ME_KEY = "khu_shop_me";

function load(key, fallback) {
  try { const v = JSON.parse(localStorage.getItem(key) || "null"); return v == null ? fallback : v; } catch (e) { return fallback; }
}
function save(key, value) {
  try { localStorage.setItem(key, JSON.stringify(value)); } catch (e) { /* private mode: the shop still works */ }
}
const MOST = 10; // of one product in an order (the server says the same)

function StoreLogo({ store, size = 44 }) {
  const [failed, setFailed] = useState(false);
  if (store.has_logo && !failed) {
    return <img className="shop-logo" style={{ width: size, height: size }} src={shopLogoUrl(store.store_id)} alt="" onError={() => setFailed(true)} />;
  }
  return <div className="shop-logo shop-logo-fallback" style={{ width: size, height: size }} aria-hidden="true">{(store.name || "?").slice(0, 1).toUpperCase()}</div>;
}

/** A product's picture; a grey bag when it has none. alt: only where its name does not stand beside it. */
function Pic({ id, alt = "", className }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => { setFailed(false); }, [id]);
  return id && !failed
    ? <img className={className} src={shopImageUrl(id)} alt={alt} loading="lazy" onError={() => setFailed(true)} />
    : <span className={`${className} shop-noimg`} aria-hidden="true"><BagIcon /></span>;
}

function Stepper({ name, qty, onQty }) {
  return (
    <div className="shop-qty">
      <button type="button" aria-label={`One less: ${name}`} onClick={() => onQty(qty - 1)}>−</button>
      <span aria-live="polite">{qty}</span>
      <button type="button" aria-label={`One more: ${name}`} disabled={qty >= MOST} onClick={() => onQty(qty + 1)}>+</button>
    </div>
  );
}

/** One product. "Add" is quiet on purpose: the one big button of this screen is the bag at the bottom. */
function ProductCard({ p, qty, onQty }) {
  const [open, setOpen] = useState(false);
  const [shown, setShown] = useState(0);
  const images = p.images || [];
  return (
    <div className="shop-product">
      <div className="shop-product-row">
        <button type="button" className="shop-product-main" onClick={() => setOpen(!open)} aria-expanded={open}>
          <Pic className="shop-product-img" id={images[0]} />
          <span className="shop-product-info">
            <b>{p.name}</b>
            {p.brand && <small>{p.brand}</small>}
            <span className="shop-price">{kes(p.price)}</span>
          </span>
        </button>
        {!p.in_stock ? <span className="shop-soldout">Sold out</span>
          : qty ? <Stepper name={p.name} qty={qty} onQty={onQty} />
            : <button type="button" className="btn-quiet shop-add" aria-label={`Add ${p.name} to the bag`} onClick={() => onQty(1)}>Add</button>}
      </div>
      {open && (
        <div className="shop-product-more">
          {images.length > 1 && (
            <div className="shop-thumbs">
              {images.map((id, i) => (
                <button type="button" key={id} className={`shop-thumb ${i === shown ? "on" : ""}`} aria-label={`Picture ${i + 1}`} aria-pressed={i === shown} onClick={() => setShown(i)}>
                  <img src={shopImageUrl(id)} alt="" />
                </button>
              ))}
            </div>
          )}
          {images.length > 0 && <Pic className="shop-big" id={images[shown]} alt={p.name} />}
          {p.description && <p className="shop-desc">{p.description}</p>}
        </div>
      )}
    </div>
  );
}

const waLink = (number, text) => `https://wa.me/${number}?text=${encodeURIComponent(text)}`;

function Totals({ items, fee, total }) {
  return (
    <dl className="shop-totals">
      {items != null && <div><dt>Items</dt><dd>{kes(items)}</dd></div>}
      <div><dt>Delivery</dt><dd>{fee ? kes(fee) : "Free"}</dd></div>
      <div className="shop-total"><dt>Total</dt><dd>{kes(total)}</dd></div>
    </dl>
  );
}

/** How far an order is: Paid, Being prepared, On the way, Delivered. */
function Progress({ step }) {
  return (
    <ol className="so-steps">
      {STEPS.map((label, i) => (
        <li key={label} className={i < step ? "on" : ""} aria-current={i === step - 1 ? "step" : undefined}>{label}</li>
      ))}
    </ol>
  );
}

/**
 * One order: what is happening with it in plain words, how far it is, what was bought (with pictures), and one main
 * button, the thing that helps most right now. The code and the receipt, needed once in a while, are one tap away.
 */
function OrderPage({ order, note, onAgain, onRetry }) {
  if (order.loading) return <LoadingState message="Looking up your order..." />;
  if (order.missing) {
    return (
      <>
        <h2 className="shop-h">Could not check this order</h2>
        <p className="shop-sub">Check your connection and try again. Your order code is {order.order_id}.</p>
        <button type="button" className="btn-main" onClick={onRetry}>Try again</button>
      </>
    );
  }
  const st = orderState(order.status);
  const items = order.items || [];
  const under = order.status === "pending_payment" ? "Check your phone and enter your M-Pesa PIN. This page updates by itself."
    : order.status === "cancelled" ? "Your refund is being arranged."
      : order.status === "expired" ? "M-Pesa has not told us about a payment. If you entered your PIN, wait for its message before you try again."
      : st.again ? whyNotPaid(order.failure_reason)
        : order.status === "paid" ? "The store is getting your order ready."
          : order.status !== "delivered" && order.delivery_note ? `Delivery: ${order.delivery_note}` : "";
  const ask = order.store_whatsapp && order.status !== "pending_payment" && (
    <a className={st.again || order.status === "delivered" ? "btn-quiet" : "btn-main"} target="_blank" rel="noopener noreferrer"
      href={waLink(order.store_whatsapp, `Hello, I am asking about my KHU Live order ${order.order_id}.`)}>
      {order.status === "cancelled" ? "Ask the store about the refund" : "Ask the store on WhatsApp"}
    </a>
  );
  return (
    <>
      <h2 className={`shop-h ${st.act ? "so-act" : ""}`}>{st.title}</h2>
      {under && <p className="shop-sub">{under}</p>}
      {order.status === "pending_payment" && <div className="spinner" style={{ margin: "16px auto" }} />}
      {st.step > 0 && <Progress step={st.step} />}
      {items.length > 0 && (
        <div className="shop-list">
          {items.map((i) => (
            <div key={i.product_id} className="so-item">
              <Pic className="so-pic" id={i.image} />
              <span className="so-text"><b>{i.name}</b>{i.qty > 1 && <small>{i.qty} × {kes(i.price)}</small>}</span>
              <span className="so-price">{kes(i.price * i.qty)}</span>
            </div>
          ))}
        </div>
      )}
      <Totals fee={order.delivery_fee} total={order.total} />
      {note && <div className="shop-error" role="alert">{note}</div>}
      <div className="so-do">
        {st.again && order.store_id && <button type="button" className="btn-main" onClick={onAgain}>Try again</button>}
        {ask}
      </div>
      <details className="so-more">
        <summary>Order details</summary>
        <dl>
          <div><dt>Order code</dt><dd>{order.order_id}</dd></div>
          {order.store_name && <div><dt>Store</dt><dd>{order.store_name}</dd></div>}
          {order.created_at && <div><dt>Ordered</dt><dd>{shortDate(order.created_at)}</dd></div>}
          {order.town && <div><dt>Delivery to</dt><dd>{order.town}</dd></div>}
          {order.mpesa_receipt && <div><dt>M-Pesa receipt</dt><dd>{order.mpesa_receipt}</dd></div>}
        </dl>
        <p className="shop-fine">You find this order again under “My orders” in the shop. <a href="/refunds.html" target="_blank" rel="noopener noreferrer">Refund policy</a></p>
      </details>
    </>
  );
}

/**
 * The shop: stores -> products -> bag -> checkout -> pay with M-Pesa -> order status.
 * The server works out every price; this screen only shows them. Orders are remembered on this phone
 * (code + phone number) so a fan can check on them again.
 */
export default function ShopView({ onBack }) {
  const [screen, setScreen] = useState("stores"); // stores | store | bag | checkout | pay | orders
  const [stores, setStores] = useState(null);
  const [paymentsReady, setPaymentsReady] = useState(true);
  const [error, setError] = useState(false);
  const [store, setStore] = useState(null);
  const [products, setProducts] = useState([]);
  const [cart, setCart] = useState(() => load(CART_KEY, { storeId: "", lines: {} }));
  const [me, setMe] = useState(() => load(ME_KEY, { name: "", phone: "", town: "", address: "" }));
  const [note, setNote] = useState("");
  const [formError, setFormError] = useState("");
  const [bagNote, setBagNote] = useState("");
  const [againNote, setAgainNote] = useState("");
  const [placing, setPlacing] = useState(false);
  const [humanToken, setHumanToken] = useState("");
  const [humanReset, setHumanReset] = useState(0);
  const [order, setOrder] = useState(null); // current order being paid / tracked
  const [myOrders, setMyOrders] = useState(() => load(ORDERS_KEY, []));
  const [orderStates, setOrderStates] = useState({}); // code -> the order as the server has it, or "failed"
  const timer = useRef(null);
  const watched = useRef(""); // the order whose page is open
  const cameFrom = useRef("stores"); // where Back goes from an order: the list of orders, or the shop after paying

  // Saved together with the screen, not a moment later: after Pay, the M-Pesa request can cover this page at once.
  useLayoutEffect(() => { save(CART_KEY, cart); }, [cart]);
  // Keep the delivery details as they are typed, so closing the page mid-checkout doesn't lose them.
  useEffect(() => { save(ME_KEY, me); }, [me]);

  const loadStores = useCallback(() => {
    setError(false);
    getShopStores().then((d) => { setStores(d.stores || []); setPaymentsReady(!!d.payments_ready); }).catch(() => setError(true));
  }, []);
  useEffect(() => { loadStores(); }, [loadStores]);
  useEffect(() => () => { if (timer.current) clearInterval(timer.current); }, []);

  const toLine = (p, qty) => ({ name: p.name, brand: p.brand, price: p.price, image: (p.images || [])[0] || "", qty });
  /** The bag stays on this phone, perhaps for weeks: its names, prices and pictures as the store has them now. */
  const freshen = (d) => setCart((c) => (c.storeId !== d.store.store_id ? c : {
    ...c, lines: Object.fromEntries(Object.entries(c.lines).map(([id, l]) => { const p = (d.products || []).find((x) => x.product_id === id); return [id, p ? toLine(p, l.qty) : l]; })),
  }));
  useEffect(() => { if (Object.keys(cart.lines).length) getShopStore(cart.storeId).then(freshen).catch(() => {}); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const openStore = (id) => {
    setScreen("store"); setStore(null); setProducts([]); setError(false);
    getShopStore(id).then((d) => { setStore(d.store); setProducts(d.products || []); setPaymentsReady(!!d.payments_ready); freshen(d); }).catch(() => setError(true));
  };

  const lineCount = Object.values(cart.lines).reduce((n, l) => n + l.qty, 0);
  const subtotal = Object.values(cart.lines).reduce((n, l) => n + l.qty * l.price, 0);
  const cartStoreId = cart.storeId;

  const addToBag = (p) => {
    if (cartStoreId && cartStoreId !== p.store_id && lineCount > 0 && !window.confirm("Your bag has items from another store. Start a new bag with this item?")) return;
    setCart((c) => {
      const base = c.storeId === p.store_id ? c : { storeId: p.store_id, lines: {} };
      const cur = base.lines[p.product_id];
      return { storeId: p.store_id, lines: { ...base.lines, [p.product_id]: toLine(p, Math.min(MOST, (cur ? cur.qty : 0) + 1)) } };
    });
  };
  const setQty = (id, qty) => setCart((c) => {
    const lines = { ...c.lines };
    if (qty <= 0) delete lines[id]; else lines[id] = { ...lines[id], qty: Math.min(MOST, qty) };
    return { ...c, lines };
  });

  const bagStore = (stores || []).find((s) => s.store_id === cartStoreId) || store;
  const fee = bagStore ? bagStore.delivery_fee || 0 : 0;

  /** Remember on this phone what an order looks like, so "My orders" shows it at once next time. */
  const keep = (st) => {
    setOrderStates((s) => ({ ...s, [st.order_id]: st }));
    setMyOrders((all) => {
      const list = all.map((o) => (o.order_id === st.order_id ? { ...o, name: orderName(st.items), image: st.items?.[0]?.image || "", status: st.status, at: st.created_at } : o));
      save(ORDERS_KEY, list);
      return list;
    });
  };

  const startPolling = (o, phone) => {
    if (timer.current) clearInterval(timer.current);
    let tries = 0;
    const mine = setInterval(async () => {
      tries += 1;
      try {
        const st = await getShopOrder(o.order_id, phone);
        keep(st);
        if (watched.current === o.order_id) setOrder({ ...st, phone }); // an answer can come when another order is open
        if (st.status !== "pending_payment" || tries > 40) { clearInterval(mine); if (timer.current === mine) timer.current = null; }
      } catch (e) { /* keep trying; the payment may still arrive */ }
    }, 4000);
    timer.current = mine;
  };

  const placeOrder = async () => {
    setFormError("");
    if (me.name.trim().length < 2) return setFormError("Enter your name.");
    if (!me.phone.trim()) return setFormError("Enter the Safaricom number that will pay.");
    if (!me.town.trim() || me.address.trim().length < 3) return setFormError("Enter the town and where to deliver.");
    if (humanCheckOn() && !humanToken) return setFormError("Please tick the box to show you are not a robot.");
    setPlacing(true);
    const attempt = cart.attempt || newAttemptId();
    if (!cart.attempt) { const kept = { ...cart, attempt }; setCart(kept); save(CART_KEY, kept); }
    try {
      const res = await createShopOrder({
        store_id: cart.storeId, customer_name: me.name, phone: me.phone, town: me.town, address: me.address, note,
        items: Object.entries(cart.lines).map(([product_id, l]) => ({ product_id, qty: l.qty })), attempt_id: attempt,
      }, humanToken);
      save(ME_KEY, me);
      const items = Object.entries(cart.lines).map(([product_id, l]) => ({ product_id, ...l }));
      const status = res.status || "pending_payment";
      const entry = { order_id: res.order_id, phone: me.phone, name: orderName(items), image: items[0]?.image || "", status, at: todayKey() };
      const list = [entry, ...myOrders.filter((o) => o.order_id !== res.order_id)].slice(0, 20);
      setMyOrders(list); save(ORDERS_KEY, list);
      setCart({ storeId: "", lines: {} });
      watched.current = res.order_id;
      cameFrom.current = "stores";
      setAgainNote("");
      setOrder({ order_id: res.order_id, store_name: bagStore?.name || "", status, items, delivery_fee: fee, total: res.total, phone: me.phone });
      setScreen("pay");
      if (status === "pending_payment") startPolling(res, me.phone);
    } catch (e) {
      const d = e && e.response && e.response.data && e.response.data.detail;
      setFormError(typeof d === "string" ? d : "We could not place the order. Please try again.");
      setHumanToken(""); setHumanReset((n) => n + 1);
    } finally { setPlacing(false); }
  };

  const openOrders = () => {
    setScreen("orders");
    myOrders.forEach((o) => getShopOrder(o.order_id, o.phone).then(keep).catch(() => setOrderStates((s) => ({ ...s, [o.order_id]: s[o.order_id] || "failed" }))));
  };
  const trackOrder = (o) => {
    const known = orderStates[o.order_id];
    watched.current = o.order_id;
    cameFrom.current = screen === "orders" ? "orders" : cameFrom.current;
    setAgainNote("");
    setOrder(known && known !== "failed" ? { ...known, phone: o.phone } : { order_id: o.order_id, phone: o.phone, status: o.status || "", loading: true });
    setScreen("pay");
    getShopOrder(o.order_id, o.phone).then((st) => {
      keep(st);
      if (watched.current !== o.order_id) return; // another page is open by now
      setOrder({ ...st, phone: o.phone });
      if (st.status === "pending_payment") startPolling(o, o.phone);
    }).catch(() => {
      if (watched.current !== o.order_id) return;
      if (known?.status === "pending_payment") startPolling(o, o.phone); // its page says that it updates by itself
      else setOrder((cur) => (cur && cur.loading ? { ...cur, loading: false, missing: true } : cur));
    });
  };

  /** No payment: the same products go back into the bag, at today's price, without what is sold out by now. */
  const orderAgain = async () => {
    setAgainNote("");
    try {
      const now = await getShopOrder(order.order_id, order.phone); // it may have been paid after all: nobody pays twice
      keep(now);
      if (watched.current !== order.order_id) return;
      if (!orderState(now.status).again) { setOrder({ ...now, phone: order.phone }); return; }
      const d = await getShopStore(order.store_id);
      if (watched.current !== order.order_id) return;
      const lines = {};
      order.items.forEach((i) => { const p = d.products.find((x) => x.product_id === i.product_id && x.in_stock); if (p) lines[p.product_id] = toLine(p, i.qty); });
      const left = order.items.length - Object.keys(lines).length;
      if (left === order.items.length) { setAgainNote(left === 1 ? "This product is sold out now." : "These products are sold out now."); return; }
      if (lineCount > 0 && !window.confirm("Your bag has other items. Put this order in the bag instead?")) return;
      setStore(d.store); setProducts(d.products); setPaymentsReady(!!d.payments_ready);
      setCart({ storeId: d.store.store_id, lines });
      setBagNote(left ? `${left === 1 ? "One product of this order is" : `${left} products of this order are`} sold out now.` : "");
      setScreen("bag");
    } catch (e) {
      setAgainNote(e?.response?.status === 404 ? "This store is not open now." : "Could not open the store. Check your connection and try again.");
    }
  };

  // ── screens ──
  const back = () => {
    if (screen === "stores") return onBack();
    if (screen === "bag") return setScreen(store ? "store" : "stores");
    if (screen === "checkout") return setScreen("bag");
    if (screen === "pay") {
      watched.current = "";
      if (timer.current) { clearInterval(timer.current); timer.current = null; }
      return setScreen(cameFrom.current);
    }
    return setScreen("stores");
  };

  const topBar = (
    <div className="shop-top">
      <button className="back-btn" onClick={back}>← Back</button>
      {myOrders.length > 0 && (screen === "stores" || screen === "store") && <button className="shop-link" onClick={openOrders}>My orders</button>}
    </div>
  );
  // The one big button while looking around: what is in the bag so far.
  const bagBar = lineCount > 0 && (
    <div className="shop-room">
      <button type="button" className="btn-main shop-bar" onClick={() => { setBagNote(""); setScreen("bag"); }}>
        <span>View bag, {lineCount} {lineCount === 1 ? "item" : "items"}</span><span>{kes(subtotal)}</span>
      </button>
    </div>
  );

  if (error && stores === null) return <div>{topBar}<ErrorState title="Shop unavailable" message="We could not load the shop. Check your connection and try again." compact /></div>;

  if (screen === "stores") {
    return (
      <div className="shop">
        {topBar}
        <h2 className="shop-h">Shop</h2>
        <p className="shop-sub">Hockey gear from our partner stores. Pay with M-Pesa and get it delivered. Stores are independent sellers: they are not the Kenya Hockey Union.</p>
        {!paymentsReady && <div className="shop-note">Ordering opens soon. You can look around in the meantime.</div>}
        {stores === null ? <LoadingState message="Loading stores..." /> : stores.length === 0 ? <div className="shop-empty">No stores yet. Check back soon.</div> : (
          <div className="shop-stores">
            {stores.map((s) => (
              <button key={s.store_id} className="shop-store" onClick={() => openStore(s.store_id)}>
                <StoreLogo store={s} size={56} />
                <div className="shop-store-text">
                  <div className="shop-store-name">{s.name}</div>
                  {s.tagline && <div className="shop-store-tag">{s.tagline}</div>}
                  <div className="shop-store-meta">{s.product_count} product{s.product_count === 1 ? "" : "s"}, delivery {s.delivery_fee ? kes(s.delivery_fee) : "free"}</div>
                </div>
              </button>
            ))}
          </div>
        )}
        {bagBar}
      </div>
    );
  }

  if (screen === "store") {
    return (
      <div className="shop">
        {topBar}
        {!store ? (error ? <ErrorState title="Could not open the store" message="Check your connection and try again." compact /> : <LoadingState message="Loading store..." />) : (
          <>
            <div className="shop-store-head">
              <StoreLogo store={store} size={56} />
              <div className="shop-store-text">
                <h2 className="shop-h">{store.name}</h2>
                {store.tagline && <div className="shop-store-tag">{store.tagline}</div>}
              </div>
            </div>
            <p className="shop-sub">Delivery {store.delivery_fee ? kes(store.delivery_fee) : "is free"}.{store.delivery_note ? ` ${store.delivery_note}.`.replace(/\.\.$/, ".") : ""}</p>
            {bagNote && <div className="shop-note" role="status">{bagNote}</div>}
            {!paymentsReady && <div className="shop-note">Ordering opens soon. You can look around in the meantime.</div>}
            {products.length === 0 ? <div className="shop-empty">No products yet.</div> : (
              <div className="shop-list">
                {products.map((p) => {
                  const line = cart.lines[p.product_id];
                  return <ProductCard key={p.product_id} p={p} qty={line ? line.qty : 0} onQty={(n) => (line ? setQty(p.product_id, n) : addToBag(p))} />;
                })}
              </div>
            )}
            {store.whatsapp && <a className="btn-quiet shop-ask" href={waLink(store.whatsapp, "Hello, I have a question about your store on KHU Live.")} target="_blank" rel="noopener noreferrer">Ask the store on WhatsApp</a>}
            {bagBar}
          </>
        )}
      </div>
    );
  }

  if (screen === "bag") {
    return (
      <div className="shop">
        {topBar}
        <h2 className="shop-h">Your bag</h2>
        {bagNote && <div className="shop-note" role="status">{bagNote}</div>}
        {lineCount === 0 ? <div className="shop-empty">Your bag is empty.</div> : (
          <>
            <div className="shop-list">
              {Object.entries(cart.lines).map(([id, l]) => (
                <div key={id} className="so-item">
                  <Pic className="so-pic" id={l.image} />
                  <span className="so-text"><b>{l.name}</b><small>{l.brand ? `${l.brand}, ` : ""}{kes(l.price)}{l.qty > 1 ? " each" : ""}</small></span>
                  <Stepper name={l.name} qty={l.qty} onQty={(n) => setQty(id, n)} />
                </div>
              ))}
            </div>
            <Totals items={subtotal} fee={fee} total={subtotal + fee} />
            <button className="btn-main" disabled={!paymentsReady} onClick={() => setScreen("checkout")}>{paymentsReady ? "Checkout" : "Ordering opens soon"}</button>
          </>
        )}
      </div>
    );
  }

  if (screen === "checkout") {
    const set = (k) => (e) => setMe({ ...me, [k]: e.target.value });
    return (
      <div className="shop">
        {topBar}
        <h2 className="shop-h">Delivery and payment</h2>
        <div className="shop-form">
          <label>Your name<input value={me.name} onChange={set("name")} maxLength={80} autoComplete="name" /></label>
          <label>M-Pesa phone number<input value={me.phone} onChange={set("phone")} maxLength={20} inputMode="tel" placeholder="0712345678" autoComplete="tel" /></label>
          <label>Town<input value={me.town} onChange={set("town")} maxLength={60} placeholder="e.g. Kisumu" /></label>
          <label>Where to deliver<input value={me.address} onChange={set("address")} maxLength={200} placeholder="Road, building, landmark" autoComplete="street-address" /></label>
          <label>Note for the store (optional)<input value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} /></label>
        </div>
        <p className="shop-fine">
          We will send an M-Pesa request to this number: enter your PIN on your phone to pay. Your name, phone and address are shared only with the store so it can deliver, and are kept
          for order records. By paying you agree to the <a href="/terms.html" target="_blank" rel="noopener noreferrer">terms</a> and <a href="/refunds.html" target="_blank" rel="noopener noreferrer">refund policy</a>. See the <a href="/privacy.html" target="_blank" rel="noopener noreferrer">privacy notice</a>.
        </p>
        <HumanCheck onToken={setHumanToken} resetKey={humanReset} />
        {formError && <div className="shop-error" role="alert">{formError}</div>}
        <button className="btn-main" disabled={placing} onClick={placeOrder}>{placing ? "Sending the M-Pesa request..." : `Pay ${kes(subtotal + fee)} with M-Pesa`}</button>
      </div>
    );
  }

  if (screen === "pay" && order) {
    return (
      <div className="shop">
        {topBar}
        <OrderPage order={order} note={againNote} onAgain={orderAgain} onRetry={() => trackOrder(order)} />
      </div>
    );
  }

  if (screen === "orders") {
    return (
      <div className="shop">
        {topBar}
        <h2 className="shop-h">My orders</h2>
        {myOrders.length === 0 ? <div className="shop-empty">No orders yet on this phone.</div> : (
          <div className="shop-list">
            {myOrders.map((o) => {
              const now = orderStates[o.order_id];
              const st = now && now !== "failed" ? { name: orderName(now.items), image: now.items?.[0]?.image, status: now.status, at: now.created_at } : o;
              const state = orderState(st.status);
              const when = st.at ? friendlyDate(st.at).split(" · ")[0] : "";
              return (
                <button key={o.order_id} type="button" className="so-item so-row" onClick={() => trackOrder(o)}>
                  <Pic className="so-pic" id={st.image} />
                  <span className="so-text">
                    <b>{(st.name || `Order ${o.order_id}`).replace(/and \d+ more$/, together)}</b>
                    <small><span className={state.act ? "so-act" : ""}>{!st.status && now === "failed" ? "Could not check it now" : state.title}</span>{when && `, ${together(`ordered ${when}`)}`}</small>
                  </span>
                  <span className="so-chev" aria-hidden="true">›</span>
                </button>
              );
            })}
          </div>
        )}
      </div>
    );
  }
  return <div className="shop">{topBar}<LoadingState /></div>;
}
