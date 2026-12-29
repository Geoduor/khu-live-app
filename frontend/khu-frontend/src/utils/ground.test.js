import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { beforeEach, describe, expect, it } from "vitest";
import { clockParts, clockText, inPhoneTime, minuteOf } from "./clock";
import { apply, before, forget, keep, kept, myGames, newStep, next, scoreOf } from "./ground";

const T0 = 1800000000; // seconds
const game = { phase: "", since: 0, starts: {}, events: [] };

describe("a game on the phone (ground.js)", () => {
  it("goes the way the server has it, step by step (backend/ground_game.json, also read by verify_ground.py)", () => {
    const steps = JSON.parse(readFileSync(resolve(process.cwd(), "../../backend/ground_game.json"), "utf8"));
    let g = game;
    for (const x of steps) {
      g = apply(g, { ...x.step, at: (T0 + x.at) * 1000 });
      const now = (T0 + x.at) * 1000;
      expect({ id: x.step.id, phase: g.phase, since: g.since ? Math.round(g.since - T0) : null, score: scoreOf(g), so: scoreOf(g, "so"), minute: minuteOf(g, now), events: g.events.map(({ what, team, name, minute, how }) => ({ what, team, name, minute, how })) })
        .toEqual({ id: x.step.id, phase: x.phase, since: x.since, score: x.score, so: x.so, minute: x.minute, events: x.events });
    }
    expect(steps.length).toBeGreaterThan(25);
  });

  it("knows what comes next and what was before, and sends a level play-off game to the shoot-out", () => {
    const at = (phase, events = [], starts = {}) => ({ phase, events, starts }), goal = (team, what = "goal") => ({ id: team + what, what, team });
    expect(["", "Q1", "E1", "Q2", "HT", "Q3", "E3", "Q4", "FT"].map((p) => next(at(p))?.[0])).toEqual(["Q1", "E1", "Q2", "HT", "Q3", "E3", "Q4", "FT", undefined]);
    expect(next(at("Q2"))).toEqual(["HT", "Half time"]);
    expect(next(at("Q4"), true)).toEqual(["SO", "Start the shoot-out"]);
    expect(next(at("Q4", [goal("home")]), true)).toEqual(["FT", "Full time"]);
    expect(next(at("Q4"), false)).toEqual(["FT", "Full time"]); // a league game may end level
    expect(next(at("SO", [goal("home", "so"), goal("away", "so")]), true)).toBeNull();
    expect(next(at("SO", [goal("home", "so")]), true)).toEqual(["FT", "Full time"]);
    expect([before(at("")), before(at("Q1")), before(at("HT")), before(at("SO")), before(at("FT")), before(at("FT", [], { SO: 1 }))].map((x) => x && x[0])).toEqual([null, "", "Q2", "Q4", "Q4", "SO"]);
  });

  it("a goal counts once, also when it is applied again over what the server already has", () => {
    const goal = { ...newStep({ do: "goal", team: "home" }), at: (T0 + 60) * 1000 }, on = apply(game, { ...newStep({ do: "phase", to: "Q1" }), at: T0 * 1000 });
    expect(scoreOf(apply(apply(on, goal), goal))).toEqual([1, 0]);
  });

  it("a phone whose clock is wrong still gets the right minute", () => {
    const wrong = -3600; // it is an hour behind the server
    const on = apply(game, { ...newStep({ do: "phase", to: "Q1" }), at: (T0 + wrong) * 1000 }, -wrong);
    expect(on.since).toBe(T0);
    expect(apply(on, { ...newStep({ do: "goal", team: "away" }), at: (T0 + wrong + 400) * 1000 }, -wrong).events[0].minute).toBe(7);
  });

  it("every step has a number of its own, in the form the server takes", () => {
    const ids = Array.from({ length: 200 }, () => newStep({ do: "goal", team: "home" }).id);
    expect(new Set(ids).size).toBe(200);
    expect(ids.every((id) => /^[a-z0-9]{6,24}$/.test(id))).toBe(true);
  });
});

describe("the links on this phone", () => {
  beforeEach(() => localStorage.clear());

  it("are kept with what still has to be sent, and go when their time is over", () => {
    keep("tokenA", { title: "Gorillas v Black Tigers", until: "2027-01-25T15:00:00+03:00", queue: [{ id: "x1" }] });
    keep("tokenB", { title: "Old", until: "2020-01-01T00:00:00+03:00" });
    expect(myGames(new Date("2027-01-24T12:00:00Z")).map((g) => [g.token, g.title])).toEqual([["tokenA", "Gorillas v Black Tigers"]]);
    expect(kept("tokenA").queue).toEqual([{ id: "x1" }]);
    expect(kept("nobody").queue).toEqual([]);
    forget("tokenA");
    expect(kept("tokenA").queue).toEqual([]);
  });

  it("what else stands in the storage does no harm", () => {
    for (const bad of ["{", "null", "[]", "7", '{"t":{"queue":"x"}}']) {
      localStorage.setItem("khu_ground", bad);
      expect(Array.isArray(myGames())).toBe(true);
      expect(kept("t").queue).toEqual([]);
    }
  });
});

describe("the clock of a game", () => {
  it("says the quarter and the minute, and stays on the last minute of a quarter that runs over", () => {
    const at = (s) => (T0 + s) * 1000;
    expect(clockText({ phase: "Q1", since: T0 }, at(0))).toBe("Q1 1'");
    expect(clockText({ phase: "Q3", since: T0 }, at(7 * 60 + 5))).toBe("Q3 38'");
    expect(clockText({ phase: "Q4", since: T0 }, at(40 * 60))).toBe("Q4 60'");
    expect(clockText({ phase: "Q2", since: T0 }, at(-30))).toBe("Q2 16'");
    expect([["E1"], ["HT"], ["E3"], ["FT"], [""], ["<b>"]].map(([phase]) => clockParts({ phase, since: T0 }, at(0)))).toEqual([["End", "Q1"], ["HT"], ["End", "Q3"], [], [], []]);
    expect(clockText(undefined)).toBe("");
  });

  it("is put right for a phone whose own clock is far off, and left alone otherwise", () => {
    const m = { clock: { phase: "Q1", since: T0 } };
    expect(inPhoneTime(m, T0 + 10, (T0 + 20) * 1000)).toBe(m);
    expect(clockText(inPhoneTime(m, T0 + 300, (T0 + 300 + 7200) * 1000).clock, (T0 + 300 + 7200) * 1000)).toBe("Q1 6'");
    expect(inPhoneTime({ home_team: "A" }, undefined)).toEqual({ home_team: "A" });
  });
});
