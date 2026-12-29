import { describe, it, expect } from "vitest";
import { clubReview, leagueReview, pathLine } from "./seasonReview";
import { ordinal } from "./ordinal";

const g = (date, home_team, hs, as, away_team, scorers = []) => ({ date, home_team, away_team, home_score: hs, away_score: as, scorers });
const by = (team, ...names) => names.map((player_name) => ({ team, player_name }));
// Four clubs, everybody twice. Otters win it on the last weekend.
const GAMES = [
  g("02-05-2026 10:00", "Otters", 0, 1, "Herons"), g("03-05-2026 10:00", "Kites", 2, 2, "Swifts"),
  g("09-05-2026 10:00", "Otters", 3, 0, "Kites", by("home", "Ann Awino", "Ann Awino", "Bea Were")), g("10-05-2026 10:00", "Herons", 1, 0, "Swifts"),
  g("16-05-2026 10:00", "Swifts", 0, 4, "Otters", by("away", "Ann Awino", "Cate Moraa")), g("16-05-2026 12:00", "Kites", 0, 2, "Herons"),
  g("06-06-2026 10:00", "Herons", 0, 0, "Otters"), g("06-06-2026 12:00", "Swifts", 1, 1, "Kites"),
  g("13-06-2026 10:00", "Kites", 0, 1, "Otters"), g("13-06-2026 12:00", "Swifts", 2, 1, "Herons"),
  g("20-06-2026 10:00", "Otters", 2, 0, "Swifts"), g("20-06-2026 12:00", "Herons", 0, 1, "Kites"),
];
const row = (position, team, points) => ({ position: String(position), team, points: String(points), played: "6" });
const TABLE = [row(1, "Otters", 13), row(2, "Herons", 10), row(3, "Kites", 5), row(4, "Swifts", 5)];

describe("a club's season in numbers", () => {
  const r = clubReview(GAMES, "Otters", TABLE);
  it("counts the record, the goals and where they rank", () => {
    expect([r.place, r.pts, r.p, r.w, r.d, r.l, r.gf, r.ga, r.gd]).toEqual([1, 13, 6, 4, 1, 1, 10, 1, 9]);
    expect([r.attack, r.defence, r.cleanSheets, r.clubs, r.over]).toEqual([1, 1, 5, 4, true]);
    expect([r.home, r.away]).toEqual([{ w: 2, d: 0, l: 1 }, { w: 2, d: 1, l: 0 }]);
    expect(r.leagueRate).toBeCloseTo(24 / 12 / 2);
  });
  it("has the place after every weekend, Saturday and Sunday as one", () => {
    expect(r.path.map((x) => x.place)).toEqual([4, 2, 2, 2, 1, 1]);
    expect(r.path[0].day).toBe("2026-05-03");
    expect(pathLine(r, ordinal)).toBe("Top of the table after 2 of 6 weekends");
  });
  it("finds the biggest win and the longest runs", () => {
    expect([r.bestWin.opponent, r.bestWin.gf, r.bestWin.ga, r.bestWin.home]).toEqual(["Swifts", 4, 0, false]);
    expect(r.unbeaten).toEqual({ n: 5, from: "2026-05-09", to: "2026-06-20" });
    expect(r.winning).toEqual({ n: 2, from: "2026-05-09", to: "2026-05-16" });
  });
  it("adds up the scorers that the match sheets name, and says how many goals that is", () => {
    expect(r.scorers.map((s) => `${s.name} ${s.goals}`)).toEqual(["Ann Awino 3", "Bea Were 1", "Cate Moraa 1"]);
    expect(r.named).toBe(5);
  });
  it("a club without a win shows its best draw", () => {
    const k = clubReview(GAMES.filter((x) => x.home_score !== 0 || x.away_score !== 1 || x.away_team !== "Kites"), "Kites", TABLE);
    expect([k.w, k.bestWin, k.bestDraw.gf]).toEqual([0, null, 2]);
  });
  it("needs five games, and is not over while more are to come", () => {
    expect(clubReview(GAMES.slice(0, 6), "Otters", TABLE)).toBeNull();
    expect(clubReview(GAMES.slice(0, 11), "Otters", TABLE).over).toBe(false);
  });
  it("points that KHU took off: its table counts, and there is no way through the table to show", () => {
    const x = clubReview(GAMES, "Otters", [row(1, "Herons", 10), row(2, "Otters", 9), ...TABLE.slice(2)]);
    expect([x.place, x.pts, x.path]).toEqual([2, 9, []]);
  });
  it("an old season that does not come out as in KHU's table is left alone", () => {
    expect(clubReview(GAMES, "Otters", TABLE, true).over).toBe(true);
    expect(clubReview(GAMES, "Otters", [row(1, "Otters", 16), ...TABLE.slice(1)], true)).toBeNull();
  });
  it("a club that dropped out is not ranked, but its games count, as at KHU", () => {
    const x = clubReview([...GAMES, g("27-06-2026", "Reeds", 5, 0, "Kites"), g("28-06-2026", "Reeds", 5, 0, "Swifts")], "Herons", TABLE);
    expect([x.place, x.clubs]).toEqual([2, 4]);
  });
});

describe("the line about the way through the table", () => {
  const line = (places, clubs = 10) => pathLine({ path: places.map((place, i) => ({ place, day: `2026-0${5 + (i % 4)}-10` })), place: places[places.length - 1], clubs }, ordinal);
  it("says the best there is to say, and only what is true", () => {
    expect(line([1, 1, 1])).toBe("Top of the table from start to finish");
    expect(line([1, 1, 1, 2, 3])).toBe("Top of the table after 3 of 5 weekends");
    expect(line([4, 8, 7, 5])).toBe("From 8th up to 5th");
    expect(line([4, 5, 4])).toBe("Never below 5th");
    expect(line([8, 7, 8, 9])).toBe("As high as 7th, in June");
    expect(line([10, 10])).toBe("10th from start to finish");
    expect(line([9, 9, 8, 7])).toBe("Up to 7th by August");
  });
});

describe("the league's season in numbers", () => {
  const r = leagueReview([...GAMES, ...GAMES], TABLE);
  it("counts games, goals and results, and finds who stood out", () => {
    expect([r.games, r.goals, r.homeWins, r.draws, r.awayWins]).toEqual([24, 48, 8, 6, 10]);
    expect([r.biggestWin.home_team, r.biggestWin.away_score]).toEqual(["Swifts", 4]);
    expect(r.attack).toEqual({ n: 20, teams: "Otters" });
    expect(r.paths[0].team).toBe("Otters");
    expect([r.scorers[0].name, r.scorers[0].team, r.scorers[0].goals]).toEqual(["Ann Awino", "Otters", 6]);
  });
  it("is left alone when the first in KHU's table is somebody else, or with a handful of games", () => {
    expect(leagueReview([...GAMES, ...GAMES], [TABLE[1], TABLE[0]])).toBeNull();
    expect(leagueReview(GAMES, TABLE)).toBeNull();
  });
});
