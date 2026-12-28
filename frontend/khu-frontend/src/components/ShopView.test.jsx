import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, within, waitFor } from "@testing-library/react";

const STORE = { store_id: "s1", name: "Pitchside Gear", tagline: "Kit", delivery_fee: 300, delivery_note: "Nairobi same day", has_logo: false, whatsapp: "254700000000", product_count: 2 };
const PRODUCTS = [
  { product_id: "p1", store_id: "s1", name: "Hockey stick", brand: "Grays", category: "Sticks", description: "Composite", price: 8500, in_stock: true, images: ["i1"] },
  { product_id: "p2", store_id: "s1", name: "Match ball", brand: "Kookaburra", category: "Balls", description: "", price: 950, in_stock: true, images: [] },
  { product_id: "p3", store_id: "s1", name: "Stick bag", brand: "Grays", category: "Bags", description: "", price: 3900, in_stock: false, images: [] },
];
const ORDER = { order_id: "KHU-7QX4MP", store_id: "s1", store_name: "Pitchside Gear", store_whatsapp: "254700000000", delivery_note: "Nairobi same day", status: "shipped", subtotal: 10400, delivery_fee: 300, total: 10700, town: "Kisumu",
  items: [{ product_id: "p1", name: "Hockey stick", price: 8500, qty: 1, image: "i1" }, { product_id: "p2", name: "Match ball", price: 950, qty: 2, image: "" }],
  failure_reason: "", mpesa_receipt: "TLR7XK29QA", created_at: "2026-12-27T10:12:00" };
const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({
  getShopStores: () => Promise.resolve({ stores: [STORE], payments_ready: true }), getShopStore: (...a) => api.store(...a), getShopOrder: (...a) => api.order(...a), createShopOrder: (...a) => api.create(...a),
  shopImageUrl: (id) => `/img/${id}`, shopLogoUrl: (id) => `/logo/${id}`,
}));
import ShopView from "./ShopView";

const main = () => [...document.querySelectorAll(".btn-main")].map((b) => b.textContent);
const inStore = async () => { fireEvent.click(await screen.findByRole("button", { name: /Pitchside Gear/ })); await screen.findByText("Hockey stick"); };
const remember = (...ids) => localStorage.setItem("khu_shop_orders", JSON.stringify(ids.map((order_id) => ({ order_id, phone: "0712345678" }))));

beforeEach(() => {
  localStorage.clear();
  api.store = vi.fn(() => Promise.resolve({ store: STORE, products: PRODUCTS, payments_ready: true }));
  api.order = vi.fn((id) => Promise.resolve({ ...ORDER, order_id: id }));
  api.create = vi.fn(() => Promise.resolve({ order_id: "KHU-NEW111", total: 9750, status: "pending_payment" }));
});

describe("The shop: one main button at a time", () => {
  it("'Add' on a product is quiet; the one big button is the bag, once something is in it", async () => {
    render(<ShopView onBack={() => {}} />);
    await inStore();
    expect(main()).toEqual([]);
    expect(screen.getByText("Sold out")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Add Hockey stick to the bag" }));
    fireEvent.click(screen.getByRole("button", { name: "Add Match ball to the bag" }));
    fireEvent.click(screen.getByRole("button", { name: "One more: Match ball" }));
    expect(main()).toEqual(["View bag, 3 itemsKES 10,400"]);
    fireEvent.click(screen.getByRole("button", { name: "One less: Hockey stick" }));
    expect(screen.getByRole("button", { name: "Add Hockey stick to the bag" })).toBeInTheDocument();
  });

  it("the bag shows what is in it, and paying opens the order with its products", async () => {
    localStorage.setItem("khu_shop_me", JSON.stringify({ name: "Amina", phone: "0712345678", town: "Kisumu", address: "Milimani" }));
    render(<ShopView onBack={() => {}} />);
    await inStore();
    fireEvent.click(screen.getByRole("button", { name: "Add Hockey stick to the bag" }));
    fireEvent.click(screen.getByRole("button", { name: "Add Match ball to the bag" }));
    fireEvent.click(screen.getByRole("button", { name: /^View bag/ }));
    expect(screen.getByText("Hockey stick").closest(".so-item").querySelector("img")).toHaveAttribute("src", "/img/i1");
    expect(main()).toEqual(["Checkout"]);
    fireEvent.click(screen.getByRole("button", { name: "Checkout" }));
    expect(main()).toEqual(["Pay KES 9,750 with M-Pesa"]);
    fireEvent.click(screen.getByRole("button", { name: /^Pay KES/ }));
    expect(await screen.findByRole("heading", { name: "Waiting for your payment" })).toBeInTheDocument();
    expect(api.create.mock.calls[0][0].items).toEqual([{ product_id: "p1", qty: 1 }, { product_id: "p2", qty: 1 }]);
    expect(screen.getByText(/enter your M-Pesa PIN/)).toBeInTheDocument();
    expect(screen.getByText("Hockey stick")).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem("khu_shop_orders"))[0]).toMatchObject({ order_id: "KHU-NEW111", name: "Hockey stick and 1 more", image: "i1" });
    expect(JSON.parse(localStorage.getItem("khu_cart")).lines).toEqual({});
  });
});

describe("My orders", () => {
  it("names an order by what was bought, in plain words, with colour only where something is to be done", async () => {
    remember("KHU-AAA111", "KHU-BBB222");
    api.order = (id) => Promise.resolve({ ...ORDER, order_id: id, ...(id === "KHU-BBB222" ? { status: "failed", items: [ORDER.items[1]] } : {}) });
    render(<ShopView onBack={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "My orders" }));
    const row = (await screen.findByText("Hockey stick and 1 more")).closest("button");
    expect(row).toHaveTextContent(/On the way, ordered Sun 27 Dec/);
    expect(row.querySelector("img")).toHaveAttribute("src", "/img/i1");
    expect(row.querySelector(".so-act")).toBeNull();
    expect(screen.getByText("Match ball").closest("button").querySelector(".so-act")).toHaveTextContent("Payment did not go through");
    expect(document.body.textContent).not.toMatch(/KHU-AAA111|KHU-BBB222/);
    expect(JSON.parse(localStorage.getItem("khu_shop_orders"))[0]).toMatchObject({ name: "Hockey stick and 1 more", status: "shipped" }); // there at once next time
  });

  it("an order says what is happening and how far it is; the code is in the details", async () => {
    remember("KHU-7QX4MP");
    render(<ShopView onBack={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "My orders" }));
    fireEvent.click((await screen.findByText("Hockey stick and 1 more")).closest("button"));
    expect(await screen.findByRole("heading", { name: "On the way" })).toBeInTheDocument();
    expect(screen.getByText("Delivery: Nairobi same day")).toBeInTheDocument();
    const steps = document.querySelectorAll(".so-steps li");
    expect([...steps].map((s) => [s.textContent, s.className])).toEqual([["Paid", "on"], ["Being prepared", "on"], ["On the way", "on"], ["Delivered", ""]]);
    expect(document.querySelector(".so-steps [aria-current]")).toHaveTextContent("On the way");
    expect(main()).toEqual(["Ask the store on WhatsApp"]);
    expect(screen.getByRole("link", { name: "Ask the store on WhatsApp" }).href).toMatch(/^https:\/\/wa\.me\/254700000000\?text=.*KHU-7QX4MP/);
    const details = screen.getByText("Order details").closest("details");
    expect(details.open).toBe(false);
    expect(within(details).getByText("KHU-7QX4MP")).toBeInTheDocument();
    expect(within(details).getByText("TLR7XK29QA")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "← Back" })); // back to the list it was opened from
    expect(screen.getByRole("heading", { name: "My orders" })).toBeInTheDocument();
  });

  it("after a payment that failed, 'Try again' puts the same products back in the bag at today's price", async () => {
    remember("KHU-7QX4MP");
    api.order = () => Promise.resolve({ ...ORDER, status: "failed", failure_reason: "Request cancelled by user" });
    api.store = () => Promise.resolve({ store: STORE, products: [{ ...PRODUCTS[0], price: 9000 }, { ...PRODUCTS[1], in_stock: false }], payments_ready: true });
    render(<ShopView onBack={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "My orders" }));
    fireEvent.click((await screen.findByText("Hockey stick and 1 more")).closest("button"));
    expect(await screen.findByText("You cancelled the M-Pesa request on your phone.")).toBeInTheDocument();
    expect(main()).toEqual(["Try again"]);
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Your bag" })).toBeInTheDocument();
    expect(screen.getByText("One product of this order is sold out now.")).toBeInTheDocument();
    expect(JSON.parse(localStorage.getItem("khu_cart")).lines).toEqual({ p1: { name: "Hockey stick", brand: "Grays", price: 9000, image: "i1", qty: 1 } });
  });

  it("nobody is pulled back to an order after leaving it, and a lost connection says so", async () => {
    remember("KHU-7QX4MP");
    let answer;
    api.order = () => new Promise((ok) => { answer = ok; });
    const { unmount } = render(<ShopView onBack={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "My orders" }));
    fireEvent.click(screen.getByText("Order KHU-7QX4MP").closest("button")); // nothing known about it yet
    expect(screen.getByText("Looking up your order...")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "← Back" }));
    answer(ORDER);
    await waitFor(() => expect(screen.getByText("Hockey stick and 1 more")).toBeInTheDocument());
    expect(screen.getByRole("heading", { name: "My orders" })).toBeInTheDocument();
    unmount();
    localStorage.clear();
    remember("KHU-7QX4MP");
    api.order = () => Promise.reject(new Error("offline"));
    render(<ShopView onBack={() => {}} />);
    fireEvent.click(await screen.findByRole("button", { name: "My orders" }));
    expect(await screen.findByText("Could not check it now")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Order KHU-7QX4MP").closest("button"));
    expect(await screen.findByRole("heading", { name: "Could not check this order" })).toBeInTheDocument();
    expect(main()).toEqual(["Try again"]);
  });
});
