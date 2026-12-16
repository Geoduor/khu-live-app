import { describe, expect, it, vi } from "vitest";
import { newAttemptId } from "./checkoutAttempt";

// The server ignores a checkout name that does not look like this, so a mismatch would quietly switch the protection off.
const SERVER_RULE = /^[A-Za-z0-9_-]{16,64}$/;

describe("newAttemptId", () => {
  it("makes names the server accepts, different every time", () => {
    const a = newAttemptId();
    const b = newAttemptId();
    expect(a).toMatch(SERVER_RULE);
    expect(b).toMatch(SERVER_RULE);
    expect(a).not.toBe(b);
  });

  it("still works on phones without crypto.randomUUID", () => {
    const spy = vi.spyOn(window.crypto, "randomUUID").mockImplementation(() => { throw new Error("not here"); });
    const id = newAttemptId();
    expect(id).toMatch(SERVER_RULE);
    expect(id).toHaveLength(32);
    spy.mockRestore();
  });
});
