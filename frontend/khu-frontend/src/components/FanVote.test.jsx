import { describe, it, expect, vi, beforeEach } from "vitest";
import { render, screen, fireEvent, waitFor } from "@testing-library/react";
const api = vi.hoisted(() => ({}));
vi.mock("../api", () => ({ sendVote: (...a) => api.send(...a) }));
import FanVote from "./FanVote";

const V = (o) => ({ game: "tms-4", open: true, home: 27, draw: 7, away: 13, ...o });
const show = (votes, props) => render(<FanVote votes={votes} home="Kenya" away="Ghana" {...props} />);
const rows = () => [...document.querySelectorAll(".fv-row")].map((r) => r.textContent);
const status = () => screen.getByRole("status").textContent;
beforeEach(() => { localStorage.clear(); api.send = vi.fn((game, answer) => Promise.resolve(V({ [answer]: V()[answer] + 1 }))); });

describe("Who will win?", () => {
  it("keeps the shares back until this phone has voted; the vote stays after opening the page again", async () => {
    const { unmount } = show(V());
    expect(rows()).toEqual(["Kenya", "Draw", "Ghana"]);
    expect(status()).toBe("47 votes so far. You see them after yours.");
    fireEvent.click(screen.getByRole("button", { name: "Kenya" }));
    await waitFor(() => expect(rows()).toEqual(["Kenyayour vote58%", "Draw15%", "Ghana27%"]));
    expect(status()).toBe("48 votes so far. Tap another answer to change yours.");
    unmount();
    show(V({ home: 28 }));
    expect(rows()[0]).toBe("Kenyayour vote58%");
  });
  it("one random number stands for this phone, the same for every game", async () => {
    show(V());
    fireEvent.click(screen.getByRole("button", { name: "Draw" }));
    await screen.findByText("your vote");
    fireEvent.click(screen.getByRole("button", { name: /Ghana/ }));
    await waitFor(() => expect(api.send).toHaveBeenCalledTimes(2));
    const [[game, first, me], [, second, again]] = api.send.mock.calls;
    expect([game, first, second, me === again]).toEqual(["tms-4", "draw", "away", true]);
    expect(me).toMatch(/^[0-9a-f]{32}$/);
    expect(localStorage.getItem("khu_voter")).toBe(me);
  });
  it("an older copy of the page does not take the new vote away", async () => {
    const { rerender } = show(V());
    fireEvent.click(screen.getByRole("button", { name: "Kenya" }));
    await screen.findByText("your vote");
    rerender(<FanVote votes={V()} home="Kenya" away="Ghana" />);
    expect(status()).toContain("48 votes");
    rerender(<FanVote votes={V({ home: 40 })} home="Kenya" away="Ghana" />);
    expect(status()).toContain("60 votes");
  });
  it("a knockout game has no draw to vote for, and the first vote is asked for", () => {
    show(V({ knockout: true, home: 0, draw: 0, away: 0 }));
    expect(rows()).toEqual(["Kenya", "Ghana"]);
    expect(status()).toBe("Be the first to vote.");
  });
  it("after the start everybody sees the shares, and how many were right once it is over", () => {
    const { rerender } = show(V({ open: false }));
    expect(screen.queryByRole("button")).toBeNull();
    expect(rows()).toEqual(["Kenya57%", "Draw15%", "Ghana28%"]);
    expect(status()).toBe("47 votes before the game.");
    rerender(<FanVote votes={V({ open: false })} home="Kenya" away="Ghana" won="away" />);
    expect(rows()[2]).toBe("Ghanawon28%");
    expect(status()).toBe("13 of 47 votes were right.");
  });
  it("nothing at all for a game without votes that can no longer be voted on", () => {
    const { container } = show(V({ open: false, home: 0, draw: 0, away: 0 }));
    expect(container).toBeEmptyDOMElement();
  });
  it("says why a vote did not count", async () => {
    api.send = () => Promise.reject({ response: { status: 409 } });
    const { unmount } = show(V());
    fireEvent.click(screen.getByRole("button", { name: "Kenya" }));
    await waitFor(() => expect(status()).toBe("The game has started, so voting is closed."));
    expect(screen.queryByRole("button")).toBeNull();
    unmount();
    api.send = () => Promise.reject(new Error("offline"));
    show(V());
    fireEvent.click(screen.getByRole("button", { name: "Kenya" }));
    await waitFor(() => expect(status()).toMatch(/did not get through/));
    expect(screen.getByRole("button", { name: "Kenya" })).toBeEnabled();
    expect(localStorage.getItem("khu_votes")).toBeNull();
  });
});
