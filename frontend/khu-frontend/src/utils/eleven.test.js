import { describe, it, expect, beforeEach } from "vitest";
import { SHAPES, SUBS, empty, missing, put, save, saved, spots, twoLines } from "./eleven";

const p = (n) => ({ id: `id${n}`, name: `Player ${n}` });
const full = () => Array.from({ length: 11 }, (_, i) => i).reduce((t, i) => put(t, i, p(i)), empty());

describe("the places on the pitch", () => {
  it("are eleven in every shape, the goalkeeper first and nearest to our goal, all on the pitch", () => {
    for (const shape of SHAPES) {
      const all = spots(shape);
      expect(all).toHaveLength(11);
      expect(all[0]).toMatchObject({ role: "Goalkeeper", code: "GK" });
      expect(Math.max(...all.map((s) => s.y))).toBe(all[0].y);
      for (const s of all) { expect(s.x).toBeGreaterThan(0.05); expect(s.x).toBeLessThan(0.95); expect(s.y).toBeGreaterThan(0.05); }
      expect(["Defender", "Midfielder", "Forward"].map((r) => all.filter((s) => s.role === r).length).join("-")).toBe(shape);
    }
  });
  it("shows the first and the last name", () => {
    expect(twoLines("Calvins Kanu Omondi")).toEqual(["Calvins", "Omondi"]);
    expect(twoLines("Pele")).toEqual(["", "Pele"]);
  });
});

describe("putting players in", () => {
  it("lets two players change places instead of having one twice", () => {
    const t = put(full(), 3, p(7));
    expect(t.places[3].id).toBe("id7");
    expect(t.places[7].id).toBe("id3");
    expect(missing(t)).toBe(0);
  });
  it("swaps somebody from the bench with whoever was on the place", () => {
    const t = put(put(full(), "bench", p(20)), 5, p(20));
    expect(t.places[5].id).toBe("id20");
    expect(t.bench.map((x) => x.id)).toEqual(["id5"]);
  });
  it("takes a player who goes to the bench off the pitch, and stops at seven substitutes", () => {
    let t = put(full(), "bench", p(4));
    expect(t.places[4]).toBeNull();
    for (let i = 30; i < 40; i += 1) t = put(t, "bench", p(i));
    expect(t.bench).toHaveLength(SUBS);
  });
  it("a captain who leaves the eleven is captain no more", () => {
    const t = { ...full(), captain: "id2" };
    expect(put(t, 5, p(2)).captain).toBe("id2"); // only moved
    expect(put(t, 2, null).captain).toBe("");
    expect(put(t, "bench", p(2)).captain).toBe("");
  });
  it("knows a typed name again, however it is written", () => {
    const t = put(put(empty(), 1, { id: "", name: "John Otieno" }), 2, { id: "", name: "JOHN OTIENO" });
    expect(t.places.filter(Boolean)).toHaveLength(1);
  });
});

describe("what the phone keeps", () => {
  beforeEach(() => localStorage.clear());
  it("brings a club's team back, and has nothing for another", () => {
    const t = { ...put(empty(), 0, p(1)), shape: "3-5-2" };
    save("Butali Warriors|men", t);
    expect(saved("Butali Warriors|men")).toEqual(t);
    expect(saved("Otters|men")).toEqual(empty());
  });
  it("keeps the last twelve teams only, and survives what it cannot read", () => {
    for (let i = 0; i < 15; i += 1) save(`club ${i}`, put(empty(), 0, p(i)));
    expect(missing(saved("club 0"))).toBe(11);
    expect(missing(saved("club 14"))).toBe(10);
    localStorage.setItem("khu_elevens", '{"x":{"shape":"9-9-9","places":[]},"y":{"shape":"4-3-3","places":[1,"a",{},null,null,null,null,null,null,null,{"name":"Ok"}],"bench":"no"}}');
    expect(saved("x")).toEqual(empty());
    expect(saved("y").places.filter(Boolean)).toEqual([{ name: "Ok" }]);
    localStorage.setItem("khu_elevens", "not json");
    expect(saved("x")).toEqual(empty());
  });
});
