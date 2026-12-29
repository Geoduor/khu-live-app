import { describe, it, expect } from "vitest";
import { weekendCards, weekends } from "./weekendCards";

const game = (date, home, away, hs = null, as = null, more = {}) => ({ date, home_team: home, away_team: away, home_score: hs, away_score: as, league_short: "PLM", home_logo_url: `${home}.png`, away_logo_url: `${away}.png`, ...more });
const leagues = [{ short: "PLM", name: "Premier League Men" }, { short: "NLM-EZ", name: "National League Men — Eastern Zone" }];

describe("weekends", () => {
  it("puts games together by week, with the days they are on", () => {
    const all = weekends([game("13-12-2026 11:00", "A", "B", 1, 0), game("12-12-2026 09:00", "C", "D", 2, 2), game("29-11-2026 10:00", "A", "C", 0, 3), game("no date", "X", "Y")], true);
    expect(all.map((w) => [w.key, w.label, w.games.length])).toEqual([["2026-12-07", "Sat 12 – Sun 13 Dec 2026", 2], ["2026-11-23", "Sun 29 Nov 2026", 1]]);
    expect(all[0].games.map((g) => g.home_team)).toEqual(["C", "A"]); // in the order they were played
  });
  it("counts a midweek game to the weekend after it, also over New Year", () => {
    const [w] = weekends([game("30-12-2026 16:00", "A", "B"), game("02-01-2027 10:00", "C", "D")]);
    expect(w).toMatchObject({ key: "2026-12-28", label: "Wed 30 Dec – Sat 2 Jan 2027" });
  });
});

describe("the pictures of a weekend", () => {
  const draw = (what, games) => weekendCards({ what, leagues, weekend: weekends(games)[0], logo: (u) => `small:${u}` });
  it("makes one for each league that played, with every game in words", () => {
    const cards = draw("results", [game("12-12-2026 09:00", "A", "B", 1, 0), game("13-12-2026 09:00", "Tigers", "West", 3, 2, { league_short: "NLM-EZ" })]);
    expect(cards.map((c) => c.alt)).toEqual(["Premier League Men, Sat 12 – Sun 13 Dec 2026: A 1–0 B.", "National League Men, Eastern Zone, Sat 12 – Sun 13 Dec 2026: Tigers 3–2 West."]);
    expect(cards[0].logos).toEqual({ A: "small:A.png", B: "small:B.png" });
  });
  it("gives the day and time of games to come, and why one is not played", () => {
    const [card] = draw("fixtures", [game("16-01-2027 10:00", "A", "B"), game("17-01-2027 11:30", "C", "D", null, null, { status_info: { status: "postponed" } })]);
    expect(card.alt).toBe("Premier League Men, Sat 16 – Sun 17 Jan 2027: A v B, Sat 10:00; C v D, PPD.");
  });
});
