import { describe, it, expect, beforeEach, vi } from "vitest";
import { act, renderHook } from "@testing-library/react";
vi.mock("../api", () => ({ default: { post: vi.fn(() => Promise.resolve({})) } }));
import api from "../api";
import { followPayload, readFollows, useFavorites } from "./useFavorites";

const BW = "https://k/butali-warriors/";
beforeEach(() => { localStorage.clear(); api.post.mockClear(); });

describe("what a phone follows", () => {
  it("clubs followed before are still followed", () => {
    localStorage.setItem("khu_favorite_teams", JSON.stringify({ [BW]: "Butali Warriors" }));
    expect(followPayload(readFollows())).toEqual({ favoriteTeams: [BW], follows: { players: [], matches: [], news: [], without: [], only: true } });
  });
  it("the star of a club without a page belonged to all of them: it goes to the one that was tapped", () => {
    localStorage.setItem("khu_favorite_teams", JSON.stringify({ "": "Kisumu Queens" }));
    expect(readFollows().teams).toEqual({ "Kisumu Queens": "Kisumu Queens" });
  });
  it("a match is dropped once it is over, one without a date stays", () => {
    localStorage.setItem("khu_follows", JSON.stringify({ matches: { old: { date: "10-01-2027 14:00" }, yesterday: { date: "15-01-2027 14:00" }, next: { date: "2027-01-23" }, open: { date: "" } }, only: true }));
    expect(Object.keys(readFollows(new Date(2027, 0, 16, 9)).matches)).toEqual(["yesterday", "next", "open"]);
  });
  it("spoilt or missing storage is an empty list, with alerts about every match as before", () => {
    localStorage.setItem("khu_favorite_teams", "[1"); localStorage.setItem("khu_follows", "[]");
    expect(followPayload(readFollows())).toEqual({ favoriteTeams: [], follows: { players: [], matches: [], news: [], without: [], only: false } });
  });
  it("following and stopping: kept on the phone, and never back to alerts about every match by itself", () => {
    const { result } = renderHook(() => useFavorites());
    act(() => result.current.toggle("players", "a1", { name: "Festus Onyango" }));
    act(() => result.current.toggleFavorite("Kisumu Queens", "Kisumu Queens"));
    expect([result.current.isFavorite("Kisumu Queens"), result.current.isFavorite(""), Object.keys(result.current.players)]).toEqual([true, false, ["a1"]]);
    expect(JSON.parse(localStorage.getItem("khu_follows")).players).toEqual({ a1: { name: "Festus Onyango" } });
    act(() => { result.current.toggle("players", "a1"); result.current.toggleFavorite("Kisumu Queens"); });
    expect(result.current.payload()).toEqual({ favoriteTeams: [], follows: { players: [], matches: [], news: [], without: [], only: true } });
    act(() => result.current.hearAll());
    expect(result.current.payload().follows.only).toBe(false);
  });
  it("news is asked for apart from the games: it does not end the alerts about every match, unless it is all somebody wanted", () => {
    const { result } = renderHook(() => useFavorites());
    act(() => result.current.tellNews("roundup", true));
    expect(result.current.payload()).toEqual({ favoriteTeams: [], follows: { players: [], matches: [], news: ["roundup"], without: [], only: false } });
    act(() => { result.current.tellNews("khu", true, true); result.current.tellNews("roundup", false); });
    expect(result.current.payload().follows).toEqual({ players: [], matches: [], news: ["khu"], without: [], only: true });
    expect(readFollows()).toMatchObject({ news: { khu: true }, only: true });
  });
  it("one kind of alert switched off: kept on the phone and told to the server; hearing about every match needs the live ones", () => {
    const { result } = renderHook(() => useFavorites());
    act(() => { result.current.tellKind("goal", false); result.current.tellKind("live", false); });
    expect([result.current.payload().follows.without, readFollows().off]).toEqual([["goal", "live"], { goal: true, live: true }]);
    act(() => result.current.hearAll());
    expect(result.current.payload().follows).toMatchObject({ without: ["goal"], only: false });
    act(() => result.current.tellKind("goal", true));
    expect(result.current.payload().follows.without).toEqual([]);
  });
  it("for the server Kenya is one more team to send alerts about", () => {
    const { result } = renderHook(() => useFavorites());
    act(() => { result.current.toggle("nations", "Kenya", "Kenya"); result.current.toggleFavorite(BW, "Butali Warriors"); });
    expect(result.current.payload()).toEqual({ favoriteTeams: [BW, "Kenya"], follows: { players: [], matches: [], news: [], without: [], only: true } });
    expect(result.current.favoriteList).toEqual([{ team_url: BW, team_name: "Butali Warriors" }]); // it is no club
    expect(readFollows().nations).toEqual({ Kenya: "Kenya" });
  });
  it("tells the alerts of this phone at once, when they are on", async () => {
    const sub = { endpoint: "https://fcm.googleapis.com/x" };
    vi.stubGlobal("navigator", Object.assign(Object.create(navigator), { serviceWorker: { ready: Promise.resolve({ pushManager: { getSubscription: () => Promise.resolve(sub) } }) } }));
    const { result } = renderHook(() => useFavorites());
    await act(async () => { result.current.toggle("matches", "https://k/m/", { home: "A", away: "B", date: "" }); await new Promise((r) => setTimeout(r)); });
    expect(api.post).toHaveBeenCalledWith("/api/push/update-favorites", { endpoint: sub.endpoint, favoriteTeams: [], follows: { players: [], matches: ["https://k/m/"], news: [], without: [], only: true } });
    vi.unstubAllGlobals();
  });
});
