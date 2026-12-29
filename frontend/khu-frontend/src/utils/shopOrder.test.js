import { STEPS, orderName, orderState, whyNotPaid } from "./shopOrder";

describe("an order in plain words", () => {
  it("knows how far along an order is, and when the buyer has to act", () => {
    expect(["paid", "processing", "shipped", "delivered"].map((s) => STEPS[orderState(s).step - 1])).toEqual(STEPS);
    expect(["pending_payment", "failed", "expired"].every((s) => orderState(s).act)).toBe(true);
    expect(["paid", "processing", "shipped", "delivered", "cancelled"].some((s) => orderState(s).act)).toBe(false);
    expect(orderState("expired").title).toBe("No payment received yet"); // never "did not go through": it can still arrive
    expect(orderState("something new").title).toBe("Checking…");
  });
  it("is called by its first product, never by its code", () => {
    expect(orderName([{ name: "Match ball" }])).toBe("Match ball");
    expect(orderName([{ name: "Hockey stick" }, { name: "Match ball" }, { name: "Shirt" }])).toBe("Hockey stick and 2 more");
    expect(orderName(undefined)).toBe("");
  });
  it("says why a payment failed the way a person would", () => {
    expect(whyNotPaid("Request cancelled by user")).toBe("You cancelled the M-Pesa request on your phone.");
    expect(whyNotPaid("The balance is insufficient for the transaction.")).toMatch(/not enough money/);
    expect(whyNotPaid("The initiator information is invalid.")).toMatch(/PIN was not right/);
    expect(whyNotPaid("DS timeout user cannot be reached")).toMatch(/could not be reached/);
    expect(whyNotPaid("Payment was not completed in time.")).toBe("Payment was not completed in time.");
    expect(whyNotPaid()).toBe("");
  });
});
