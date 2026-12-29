// What an order's state means for the person who placed it, in plain words.

/** The way of an order that was paid, one step after the other. */
export const STEPS = ["Paid", "Being prepared", "On the way", "Delivered"];

/** step: how far along STEPS it is (0 = not on the way at all). act: the buyer has something to do, so it gets the colour. */
const STATES = {
  pending_payment: { title: "Waiting for your payment", step: 0, act: true },
  paid: { title: "Paid", step: 1 },
  processing: { title: "Being prepared", step: 2 },
  shipped: { title: "On the way", step: 3 },
  delivered: { title: "Delivered", step: 4 },
  failed: { title: "Payment did not go through", step: 0, act: true, again: true },
  expired: { title: "No payment received yet", step: 0, act: true, again: true }, // we do not know: a late one still counts
  cancelled: { title: "Cancelled", step: 0 },
};
export const orderState = (status) => STATES[status] || { title: "Checking…", step: 0 };

/** Safaricom's words for a payment that failed, the way a person would say them. Our own sentences stay as they are. */
export function whyNotPaid(reason) {
  const r = String(reason || "");
  if (/insufficient/i.test(r)) return "There was not enough money in the M-Pesa account.";
  if (/initiator information|wrong pin|invalid pin/i.test(r)) return "The M-Pesa PIN was not right.";
  if (/cancel/i.test(r)) return "You cancelled the M-Pesa request on your phone.";
  if (/timeout|timed out|cannot be reached|no response from user/i.test(r)) return "Your phone could not be reached, or the PIN was not entered in time.";
  return r;
}

/** Words that stay on one line together: a narrow phone must not leave "Oct" or "more" alone on the next one. */
export const together = (words) => String(words).replace(/ /g, "\u00a0");

/** "Composite hockey stick and 1 more": an order is called by its first product, not by its code. */
export function orderName(items) {
  const list = items || [];
  if (!list.length) return "";
  return list.length === 1 ? list[0].name : `${list[0].name} and ${list.length - 1} more`;
}
