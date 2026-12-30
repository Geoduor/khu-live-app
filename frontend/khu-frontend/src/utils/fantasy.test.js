import { beforeEach, describe, expect, it } from "vitest";
import { costOf, draft, fill, freeChanges, fresh, hindrance, idsOf, keepDraft, money, needs, nobody, put, reshape, same, signed, teamOf, whyText } from "./fantasy";

const RULES = { budget: 1000, club: 3, changes: 3 };
// Six clubs with a goalkeeper, four defenders, four midfielders and three forwards each.
const players = Array.from({ length: 6 }, (_, club) => ["GK", "DEF", "DEF", "DEF", "DEF", "MID", "MID", "MID", "MID", "FWD", "FWD", "FWD"].map((pos, i) => ({ n: club * 100 + i + 1, name: `P${club}${i}`, club, pos, price: 60 + 10 * club + i }))).flat();
const by = Object.fromEntries(players.map((p) => [p.n, p]));
const saved = { players: [1, 2, 3, 102, 103, 206, 207, 306, 310, 410, 510], captain: 310 };

describe("a fantasy team", () => {
  beforeEach(() => localStorage.clear());

  it("stands in its lines: the formation follows from the players", () => {
    const t = teamOf(saved, by);
    expect([t.shape, t.places, t.captain]).toEqual(["4-3-3", saved.players, 310]);
    expect(teamOf({ players: [1, 2, 3, 102, 206, 207, 306, 307, 310, 410, 510], captain: 1 }, by).shape).toBe("3-4-3");
    expect([same(t, saved), same(put(t, 1, 104, by), saved), same({ ...t, captain: 1 }, saved), same(t, null)]).toEqual([true, false, false, false]);
  });

  it("another formation keeps everybody there is room for, and the cheapest goes", () => {
    const { team, out } = reshape(teamOf(saved, by), "3-4-3", by);
    expect([team.shape, team.places, out]).toEqual(["3-4-3", [1, 3, 102, 103, 206, 207, 306, 0, 310, 410, 510], [2]]);
    expect(reshape({ ...teamOf(saved, by), captain: 2 }, "3-4-3", by).team.captain).toBe(0);
    expect(reshape(nobody(), "5-3-2", by)).toEqual({ team: { shape: "5-3-2", places: Array(11).fill(0), captain: 0 }, out: [] });
  });

  it("says what is missing, in the order in which it matters", () => {
    const t = teamOf(saved, by), most = 1000;
    expect(needs(nobody(), by, RULES, null, most)).toBe("11 more players to choose.");
    expect(needs(put(t, 1, 0, by), by, RULES, null, most)).toBe("1 more player to choose.");
    expect(needs(t, by, RULES, null, most)).toBe("");
    expect(needs(t, by, RULES, null, costOf(saved.players, by) - 25)).toBe("This team costs 2.5M too much.");
    expect(needs(t, { ...by, 2: { ...by[2], out: true } }, RULES, null, most)).toBe("P01 is not in the game any more. Choose somebody else.");
    const base = [1, 4, 5, 104, 105, 206, 207, 306, 310, 410, 510];
    expect([fresh(t, base), needs(t, by, RULES, base, most)]).toEqual([4, "1 new player too many this week."]);
    expect([freeChanges(base, { ...by, 4: { ...by[4], out: true } }, RULES), needs(t, { ...by, 4: { ...by[4], out: true } }, RULES, base, most)]).toEqual([4, ""]);
  });

  it("a player who does not fit says why; the one he takes the place of does not count", () => {
    const t = teamOf(saved, by);
    expect(hindrance(by[4], put(t, 1, 4, by), 2, by, RULES, 1000)).toBe("");
    expect(hindrance(by[4], t, 3, by, RULES, 1000)).toBe("club"); // three of the club stand elsewhere
    expect(hindrance(by[4], t, 1, by, RULES, 1000)).toBe("");
    expect(hindrance(by[504], t, 1, by, RULES, costOf(saved.players, by))).toBe("dear");
  });

  it("the armband: gone with its player, and never missing in a full team", () => {
    const t = teamOf(saved, by), open = put(t, 8, 0, by);
    expect([open.captain, put(open, 8, 311, by).captain, put(t, 1, 104, by).captain]).toEqual([0, 510, 310]);
  });

  it("fills the empty places within the rules and spends most of the money", () => {
    let seed = 7; const random = () => { seed = (seed * 16807) % 2147483647; return seed / 2147483647; };
    for (let i = 0; i < 20; i += 1) {
      const t = fill(put(nobody(), 10, 510, by), players, by, RULES, 1000, random), ns = idsOf(t);
      expect([new Set(ns).size, t.places[10], needs(t, by, RULES, null, 1000), Boolean(t.captain)]).toEqual([11, 510, "", true]);
      expect(Math.max(...[0, 1, 2, 3, 4, 5].map((c) => ns.filter((n) => by[n].club === c).length))).toBeLessThanOrEqual(3);
      expect(costOf(ns, by)).toBeGreaterThan(900);
    }
    expect(fill(nobody(), players, by, RULES, 300)).toBeNull();
    expect(fill(nobody(), players.filter((p) => p.pos !== "GK"), by, RULES, 1000)).toBeNull();
  });

  it("keeps a team that is not saved yet, for its season", () => {
    const t = put(nobody(), 0, 1, by);
    keepDraft("2027", t);
    expect([draft("2027"), draft("2028")]).toEqual([t, null]);
    keepDraft("2027", null);
    expect(draft("2027")).toBeNull();
    localStorage.setItem("khu_fantasy", '{"season":"2027","team":{"shape":"9-9-9","places":[1]}}');
    expect(draft("2027")).toBeNull();
  });

  it("words and numbers", () => {
    expect([money(95), money(1000), money(5), signed(-3), signed(0)]).toEqual(["9.5M", "100M", "0.5M", "−3", "0"]);
    expect([["win", 1, 3], ["clean", 1, 4], ["goal", 1, 5], ["goal", 2, 8], ["green", 1, -1], ["yellow", 2, -4]].map(whyText)).toEqual(["Win", "Clean sheet", "1 goal", "2 goals", "1 green card", "2 yellow cards"]);
  });
});
