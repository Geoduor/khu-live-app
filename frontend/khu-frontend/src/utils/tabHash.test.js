import { describe, it, expect } from "vitest";
import { parseHash, buildHash, readInitial, writeHash } from "./tabHash";

const P = (tab, extra = {}) => ({ tab, league: null, past: null, view: "table", cups: { mode: "cups", tid: null, cat: null, view: null }, overlay: null, ...extra });

describe("tabHash", () => {
  it("empty or unknown addresses open Home", () => {
    for (const h of ["", "#", "#/", "#/nope", "#/admin", "#home", "#/../x", undefined, null]) expect(parseHash(h)).toEqual(P("home"));
  });
  it("opens each real tab", () => {
    for (const t of ["home", "table", "fixtures", "results", "tournaments"]) expect(parseHash(`#/${t}`).tab).toBe(t);
  });
  it("keeps a plain league key on the Table tab only", () => {
    expect(parseHash("#/table/premier_league_men").league).toBe("premier_league_men");
    expect(parseHash("#/results/premier_league_men").league).toBe(null);
  });
  it("remembers a past season and its league on the Table tab", () => {
    expect(parseHash("#/table/2018/PLM").past).toEqual({ season: "2018", short: "PLM" });
    expect(parseHash("#/table/2017/NLM-PO").past).toEqual({ season: "2017", short: "NLM-PO" });
    expect(parseHash("#/table/2013").past).toEqual({ season: "2013", short: "" });
    expect(parseHash("#/table/2018/PLM").league).toBe(null);
    expect(parseHash("#/results/2018/PLM").past).toBe(null);
    for (const bad of ["#/table/2018/<b>", "#/table/2018/../x"]) expect(parseHash(bad).past).toEqual({ season: "2018", short: "" });
    expect(parseHash("#/table/18<script>").past).toBe(null);
    expect(buildHash(P("table", { league: "premier_league_men", past: { season: "2018", short: "PLM" } }))).toBe("#/table/2018/PLM");
    expect(buildHash(P("table", { league: "premier_league_men", past: { season: "x", short: "PLM" } }))).toBe("#/table/premier_league_men");
  });
  it("remembers Stats, Transfers and an old season's Results", () => {
    expect(parseHash("#/table/premier_league_men/stats")).toEqual(P("table", { league: "premier_league_men", view: "stats" }));
    expect(parseHash("#/table/2018/PLM/results")).toEqual(P("table", { past: { season: "2018", short: "PLM" }, view: "results" }));
    for (const h of ["#/table/premier_league_men/stats", "#/table/2018/PLM/moves", "#/table/2018/PLM/results"]) expect(buildHash(parseHash(h))).toBe(h);
    expect(buildHash(P("results", { league: "premier_league_men", view: "stats" }))).toBe("#/results");
    for (const bad of ["#/table/premier_league_men/<b>", "#/table/2018/PLM/admin"]) expect(parseHash(bad).view).toBe("table");
  });
  it("rejects hostile league values", () => {
    for (const bad of ["<script>alert(1)</script>", "a b", "x".repeat(80), "../../etc", "%3Cimg", "javascript:alert(1)"]) expect(parseHash(`#/table/${bad}`).league).toBe(null);
  });
  it("remembers the Cups screen: past seasons, a tournament, Men/Women and Matches/Tables", () => {
    expect(parseHash("#/tournaments/past").cups.mode).toBe("seasons");
    expect(parseHash("#/tournaments/t/fih-youth-hockey5s-world-cup-2026-cairo/women/tables").cups)
      .toEqual({ mode: "cups", tid: "fih-youth-hockey5s-world-cup-2026-cairo", cat: "women", view: "tables" });
    expect(parseHash("#/tournaments/t/<img>/women/tables").cups.tid).toBe(null);
    expect(parseHash("#/tournaments/t/abc/WOMEN!/drop").cups).toEqual({ mode: "cups", tid: "abc", cat: null, view: null });
  });
  it("remembers Kenya's teams and their tournaments", () => {
    const K = (cat, tid) => P("tournaments", { cups: { mode: "kenya", tid, cat, view: null } });
    for (const [h, p] of [["#/tournaments/kenya", K(null, null)], ["#/tournaments/kenya/men-u21", K("men-u21", null)], ["#/tournaments/kenya/women/1814", K("women", "1814")],
      ["#/tournaments/kenya/men-u21/junior-africa-cup-2027.men", K("men-u21", "junior-africa-cup-2027.men")]]) { expect(parseHash(h)).toEqual(p); expect(buildHash(p)).toBe(h); }
    for (const view of ["tournaments", "records", "ranking"]) {
      const h = `#/tournaments/kenya/women/${view}`, p = P("tournaments", { cups: { mode: "kenya", tid: null, cat: "women", view } });
      expect(parseHash(h)).toEqual(p); expect(buildHash(p)).toBe(h);
    }
    expect(buildHash(P("tournaments", { cups: { mode: "kenya", tid: "1814", cat: "women", view: "records" } }))).toBe("#/tournaments/kenya/women/1814");
    expect(parseHash("#/tournaments/kenya/boys/1814")).toEqual(K(null, null));
    expect(parseHash("#/tournaments/kenya/men/<img>").cups.tid).toBe(null);
    const game = P("tournaments", { cups: { mode: "kenya", tid: "1815", cat: "men", view: null, game: "21793" } });
    expect(parseHash("#/tournaments/kenya/men/1815/21793")).toEqual(game); expect(buildHash(game)).toBe("#/tournaments/kenya/men/1815/21793");
    for (const junk of ["x", "123456789", "1<b>", "-1"]) expect(parseHash(`#/tournaments/kenya/men/1815/${junk}`)).toEqual(K("men", "1815"));
  });
  it("remembers Kenya's umpires and clubs", () => {
    const W = (view, tid, cat) => P("tournaments", { cups: { mode: "kenya", tid, cat, view } });
    for (const [h, p] of [["#/tournaments/kenya/umpires", W("umpires", null, null)], ["#/tournaments/kenya/umpires/11400", W("umpires", "11400", null)],
      ["#/tournaments/kenya/clubs", W("clubs", null, null)], ["#/tournaments/kenya/clubs/men", W("clubs", null, "men")]]) { expect(parseHash(h)).toEqual(p); expect(buildHash(p)).toBe(h); }
    expect(parseHash("#/tournaments/kenya/umpires/<img>")).toEqual(W("umpires", null, null));
    expect(parseHash("#/tournaments/kenya/clubs/boys")).toEqual(W("clubs", null, null));
  });
  it("remembers an open team / match / player / shop page on top of a tab", () => {
    const t = parseHash("#/fixtures?o=team&u=https%3A%2F%2Fkenyahockeyunion.org%2Fteam%2Fbutali&n=Butali%20Warriors&l=premier_league_men");
    expect(t.tab).toBe("fixtures");
    expect(t.overlay).toEqual({ type: "team", url: "https://kenyahockeyunion.org/team/butali", name: "Butali Warriors", league: "premier_league_men" });
    expect(parseHash("#/?o=player&id=123").overlay).toEqual({ type: "player", id: "123" });
    expect(parseHash("#/results?o=shop").overlay).toEqual({ type: "shop" });
    expect(parseHash("#/results?o=match&u=https%3A%2F%2Fwww.kenyahockeyunion.org%2Fevent%2F9").overlay.type).toBe("match");
  });
  it("remembers a game KHU has no page for", () => {
    const url = "game:nlm-ez-2027-01-24-gorillas-v-black-tigers", place = P("fixtures", { overlay: { type: "match", url } });
    expect(parseHash("#/fixtures?o=match&u=game%3Anlm-ez-2027-01-24-gorillas-v-black-tigers")).toEqual(place);
    expect(parseHash(buildHash(place))).toEqual(place);
    for (const bad of ["game:", "game:x", "game:<script>alert(1)</script>", "game:../../../etc/passwd", "GAME:NLM-EZ-2027-01-24-a-v-b", `game:${"a".repeat(300)}`]) {
      expect(parseHash(`#/fixtures?o=match&u=${encodeURIComponent(bad)}`).overlay).toBe(null);
      expect(buildHash(P("fixtures", { overlay: { type: "match", url: bad } }))).toBe("#/fixtures");
    }
  });
  it("the key of a game to score opens its page, and never stays in the address or its history", () => {
    const key = "AbCdEfGhIjKlMnOpQrStUv_-";
    expect(parseHash(`#/?o=ground&k=${key}`).overlay).toEqual({ type: "ground", token: key });
    expect(parseHash("#/?o=ground").overlay).toEqual({ type: "ground", token: "" });
    for (const bad of ["short", "<b>aaaaaaaaaaaaaaaa", `${key} x`, "a".repeat(65)]) expect(parseHash(`#/?o=ground&k=${encodeURIComponent(bad)}`).overlay).toEqual({ type: "ground", token: "" });
    const calls = [], win = { location: { hash: `#/?o=ground&k=${key}`, pathname: "/", search: "" }, history: { replaceState: (_, __, u) => calls.push(["replace", u]), pushState: (_, __, u) => calls.push(["push", u]) } };
    writeHash(P("home", { overlay: { type: "ground", token: key } }), win);
    expect(calls).toEqual([["replace", "/#/?o=ground"]]);
  });
  it("predictions: their pages, a group, and a player's number that leaves the address at once", () => {
    const me = "0123456789abcdef0123456789abcdef", o = (h) => parseHash(h).overlay;
    expect(o("#/?o=predict")).toEqual({ type: "predict", view: "games" });
    expect(o("#/?o=predict&v=points")).toEqual({ type: "predict", view: "points" });
    expect(o("#/?o=predict&g=k7m2qx")).toEqual({ type: "predict", view: "games", code: "K7M2QX" });
    expect([o("#/?o=predict&v=money"), o("#/?o=predict&g=<b>&me=zz")]).toEqual([{ type: "predict", view: "games" }, { type: "predict", view: "games" }]);
    expect(o(`#/?o=predict&me=${me}`)).toEqual({ type: "predict", view: "games", me });
    expect(buildHash(P("fixtures", { overlay: { type: "predict", view: "groups" } }))).toBe("#/fixtures?o=predict&v=groups");
    expect(buildHash(P("home", { overlay: { type: "predict", view: "groups", code: "K7M2QX", at: "game:x" } }))).toBe("#/?o=predict&g=K7M2QX");
    const calls = [], win = { location: { hash: `#/?o=predict&me=${me}`, pathname: "/", search: "" }, history: { replaceState: (_, __, u) => calls.push(["replace", u]), pushState: (_, __, u) => calls.push(["push", u]) } };
    writeHash(P("home", { overlay: { type: "predict", view: "games", me } }), win);
    win.location.hash = "#/?o=predict&v=groups"; writeHash(P("home", { overlay: { type: "predict", code: "K7M2QX" } }), win); // a group is a page of its own for the phone's Back button
    expect(calls).toEqual([["replace", "/#/?o=predict"], ["push", "/#/?o=predict&g=K7M2QX"]]);
  });
  it("fantasy hockey: its pages and a group, like the predictions; words of JavaScript itself open nothing", () => {
    const me = "0123456789abcdef0123456789abcdef", o = (h) => parseHash(h).overlay;
    expect([o("#/?o=fantasy"), o("#/?o=fantasy&v=points"), o("#/?o=fantasy&v=games")]).toEqual([{ type: "fantasy", view: "team" }, { type: "fantasy", view: "points" }, { type: "fantasy", view: "team" }]);
    expect([o("#/?o=fantasy&g=K7M2QX"), o(`#/?o=fantasy&me=${me}`)]).toEqual([{ type: "fantasy", view: "team", code: "K7M2QX" }, { type: "fantasy", view: "team", me }]);
    expect([{ view: "team" }, { view: "groups" }, { view: "groups", code: "K7M2QX", me }].map((x) => buildHash(P("home", { overlay: { type: "fantasy", ...x } })))).toEqual(["#/?o=fantasy", "#/?o=fantasy&v=groups", "#/?o=fantasy&g=K7M2QX"]);
    expect([o("#/?o=constructor"), o("#/?o=toString"), o("#/?o=__proto__")]).toEqual([null, null, null]);
  });

  it("fantasy hockey of another league has its own address; the men's Premier League needs none", () => {
    const o = (h) => parseHash(h).overlay;
    expect([o("#/?o=fantasy&l=PLW"), o("#/?o=fantasy&l=slm&v=points"), o("#/?o=fantasy&l=PLM"), o("#/?o=fantasy&l=NLM"), o("#/?o=predict&l=PLW")]).toEqual([
      { type: "fantasy", view: "team", league: "PLW" }, { type: "fantasy", view: "points", league: "SLM" }, { type: "fantasy", view: "team" }, { type: "fantasy", view: "team" }, { type: "predict", view: "games" }]);
    expect([{ league: "PLW", view: "team" }, { league: "SLW", view: "points" }, { league: "PLM", view: "groups" }, { league: "PLW", view: "groups", code: "K7M2QX" }].map((x) => buildHash(P("home", { overlay: { type: "fantasy", ...x } }))))
      .toEqual(["#/?o=fantasy&l=PLW", "#/?o=fantasy&l=SLW&v=points", "#/?o=fantasy&v=groups", "#/?o=fantasy&l=PLW&g=K7M2QX"]);
  });
  it("what if: a league's page; another league is no new screen", () => {
    const W = (league) => P("table", { league: "super_league_men", overlay: { type: "whatif", league } });
    expect(parseHash("#/?o=whatif&l=super_league_men").overlay).toEqual({ type: "whatif", league: "super_league_men" });
    expect([parseHash("#/?o=whatif").overlay, parseHash("#/?o=whatif&l=<b>").overlay]).toEqual([null, null]);
    expect(buildHash(W("national_league_men_ez"))).toBe("#/table/super_league_men?o=whatif&l=national_league_men_ez");
    const calls = [], win = { location: { hash: "#/table/super_league_men", pathname: "/", search: "" }, history: { replaceState: (_, __, u) => calls.push(["replace", u]), pushState: (_, __, u) => calls.push(["push", u]) } };
    writeHash(W("super_league_men"), win); win.location.hash = buildHash(W("super_league_men")); writeHash(W("super_league_women"), win);
    expect(calls.map((c) => c[0])).toEqual(["push", "replace"]);
  });
  it("refuses overlays that point anywhere but kenyahockeyunion.org, or carry junk", () => {
    for (const h of ["#/?o=team&u=https%3A%2F%2Fevil.com%2Fx", "#/?o=match&u=javascript%3Aalert(1)", "#/?o=match&u=https%3A%2F%2Fkenyahockeyunion.org.evil.com%2F",
      "#/?o=player&id=%3Cscript%3E", "#/?o=admin", "#/?o=team"]) expect(parseHash(h).overlay).toBe(null);
    expect(parseHash("#/?o=team&n=%3Cb%3EKisumu").overlay.name).toBe("bKisumu");
  });
  it("builds clean addresses", () => {
    expect(buildHash(P("home"))).toBe("");
    expect(buildHash(P("results", { league: "premier_league_men" }))).toBe("#/results");
    expect(buildHash(P("table", { league: "premier_league_men" }))).toBe("#/table/premier_league_men");
    expect(buildHash(P("table", { league: "bad key" }))).toBe("#/table");
    expect(buildHash(P("evil"))).toBe("");
    expect(buildHash(P("tournaments", { cups: { mode: "cups", tid: "x1", cat: "men", view: "matches" } }))).toBe("#/tournaments/t/x1/men/matches");
    expect(buildHash(P("home", { overlay: { type: "shop" } }))).toBe("#/?o=shop");
    expect(buildHash(P("results", { overlay: { type: "match", url: "https://evil.com/" } }))).toBe("#/results");
  });
  it("round-trips every kind of place", () => {
    const places = [
      P("table", { league: "super_league_women" }), P("table", { past: { season: "2018", short: "SLM" } }), P("table", { past: { season: "2013", short: "" } }), P("fixtures"),
      P("tournaments", { cups: { mode: "seasons", tid: null, cat: null, view: null } }),
      P("tournaments", { cups: { mode: "cups", tid: "fih-youth-hockey5s-world-cup-2026-cairo", cat: "women", view: "tables" } }),
      P("results", { overlay: { type: "team", url: "https://kenyahockeyunion.org/teams/x?id=3", name: "Kisumu Youngstars", league: "nlm_south" } }),
      P("home", { overlay: { type: "player", id: "p_42" } }),
      P("tournaments", { overlay: { type: "bracket" } }), P("home", { overlay: { type: "news" } }),
      P("table", { league: "super_league_men", overlay: { type: "search", q: "festus ony" } }), P("home", { overlay: { type: "search", q: "" } }), P("fixtures", { overlay: { type: "following" } }),
    ];
    for (const p of places) expect(parseHash(buildHash(p))).toEqual(p);
  });
  it("Back closes a screen instead of leaving the app, and closing in the app never leaves a stale entry", () => {
    // A tiny browser history: entries of [state, hash]; back() moves one step and reports the new hash.
    const stack = [[null, ""]]; let i = 0; const log = [];
    const win = { location: { hash: "", pathname: "/", search: "" }, history: {
      get state() { return stack[i][0]; },
      pushState: (s, t, url) => { stack.splice(i + 1); stack.push([s, url.slice(url.indexOf("#") >= 0 ? url.indexOf("#") : url.length)]); i++; win.location.hash = stack[i][1]; log.push("push"); },
      replaceState: (s, t, url) => { stack[i] = [s, url.slice(url.indexOf("#") >= 0 ? url.indexOf("#") : url.length)]; win.location.hash = stack[i][1]; log.push("replace"); },
      back: () => { if (i > 0) i--; win.location.hash = stack[i][1]; log.push("back"); },
    } };
    const team = { type: "team", url: "https://kenyahockeyunion.org/teams/x?id=3", name: "Butali Warriors", league: "premier_league_men" };
    writeHash(P("results"), win);                       // Home -> Results: Back returns Home
    expect(log).toEqual(["push"]);
    writeHash(P("fixtures"), win);                      // Results -> Fixtures: same level, no new entry
    expect(log).toEqual(["push", "replace"]);
    writeHash(P("fixtures", { overlay: team }), win);   // open a team page
    expect(stack.length).toBe(3);
    win.history.back();                                 // the phone's Back button closes it...
    expect(parseHash(win.location.hash)).toEqual(P("fixtures"));
    writeHash(P("fixtures"), win);                      // ...and the app following along writes nothing
    expect(log.slice(-1)).toEqual(["back"]);
    writeHash(P("fixtures", { overlay: team }), win);   // open it again, then close it with the app's own button
    writeHash(P("fixtures"), win);
    expect(log.slice(-1)).toEqual(["back"]);            // steps back rather than adding an entry
    expect(i).toBe(1);
    writeHash(P("table", { league: "premier_league_men" }), win);
    writeHash(P("table", { past: { season: "2018", short: "PLM" } }), win);  // an old season: Back returns to this one
    expect(log.slice(-1)).toEqual(["push"]);
    writeHash(P("table", { past: { season: "2017", short: "PLM" } }), win);  // another year: no new entry
    expect(log.slice(-1)).toEqual(["replace"]);
    win.history.back();
    expect(parseHash(win.location.hash)).toEqual(P("table", { league: "premier_league_men" }));
    writeHash(P("home"), win);                          // tapping Home steps back to the first entry
    expect(i).toBe(0);
    writeHash(P("home", { overlay: { type: "search", q: "" } }), win);      // the search is a screen,
    writeHash(P("home", { overlay: { type: "search", q: "but" } }), win);   // what is typed in it is not
    expect(log.slice(-2)).toEqual(["push", "replace"]);
    writeHash(P("home", { overlay: team }), win);       // open a club that was found: Back brings the typed text back
    win.history.back();
    expect(parseHash(win.location.hash).overlay).toEqual({ type: "search", q: "but" });
    writeHash(P("home"), win);
    expect(i).toBe(0);
    expect(win.location.hash).toBe("");
    // Kenya's pages: each step deeper is a screen; Back takes them away one by one, on the phone and in the app
    const K = (cups) => P("tournaments", { cups: { mode: "kenya", tid: null, cat: "men", view: null, ...cups } });
    const game = K({ tid: "1815", game: "21793" }), umpire = K({ cat: null, view: "umpires", tid: "11400" });
    writeHash(K({}), win);
    for (const deeper of [K({ view: "ranking" }), game, umpire]) writeHash(deeper, win);
    expect(log.slice(-4)).toEqual(["push", "push", "push", "push"]);
    writeHash(game, win);
    win.history.back();
    writeHash(K({}), win);
    expect([i, log.slice(-3)]).toEqual([1, ["back", "back", "back"]]);
    writeHash(K({ view: "records" }), win);             // one of the team's tabs is no screen of its own
    writeHash(K({ view: "clubs" }), win);
    writeHash(K({ view: "clubs", cat: "women" }), win);
    expect(log.slice(-3)).toEqual(["replace", "push", "replace"]);
    writeHash(K({ view: "records" }), win);
    expect([i, log.slice(-1)]).toEqual([1, ["back"]]);
  });
  it("writeHash replaces (no history spam), keeps path and query, and skips no-op writes", () => {
    const calls = [];
    const win = { location: { hash: "#/results", pathname: "/", search: "?a=1" }, history: { state: null, replaceState: (s, t, url) => { calls.push(url); win.location.hash = url.slice(url.indexOf("#") >= 0 ? url.indexOf("#") : url.length); } } };
    writeHash(P("fixtures"), win);
    writeHash(P("fixtures"), win);
    writeHash(P("home"), win);
    expect(calls).toEqual(["/?a=1#/fixtures", "/?a=1"]);
  });
  it("never throws without a window", () => {
    expect(readInitial(null)).toEqual(P("home"));
    expect(() => writeHash(P("results"), null)).not.toThrow();
  });
  it("remembers a head-to-head page, and refuses odd input", () => {
    const place = { tab: "fixtures", overlay: { type: "versus", a: "Butali Warriors", b: "Kenya Police", league: "PLM" } };
    const h = buildHash(place);
    expect(parseHash(h).overlay).toEqual({ type: "versus", a: "Butali Warriors", b: "Kenya Police", league: "PLM" });
    expect(parseHash("#/?o=vs&a=X&b=Kenya%20Police").overlay).toBeNull();
    expect(parseHash("#/?o=vs&a=%3Cscript%3EAa&b=Bb&l=%3Cx%3E").overlay).toEqual({ type: "versus", a: "scriptAa", b: "Bb", league: "" });
  });
  it("remembers a season in numbers: a club's, the league's, and an old season's", () => {
    for (const overlay of [{ type: "review", club: "Butali Warriors", league: "PLM", season: "" }, { type: "review", club: "", league: "NLM-EZ", season: "2025" }]) {
      expect(parseHash(buildHash({ tab: "home", overlay })).overlay).toEqual(overlay);
    }
    expect(buildHash({ tab: "home", overlay: { type: "review", club: "", league: "PLM", season: "" } })).toBe("#/?o=review&l=PLM");
    expect(parseHash("#/?o=review&n=Butali").overlay).toBeNull(); // no league
    expect(parseHash("#/?o=review&l=PLM&s=19x").overlay).toBeNull();
  });
  it("remembers a weekend's pictures and a team being picked", () => {
    for (const overlay of [{ type: "poster", what: "results", league: "" }, { type: "poster", what: "fixtures", league: "PLM" }, { type: "eleven", side: "women-u21" },
      { type: "eleven", url: "https://www.kenyahockeyunion.org/joomsport_team/butali/", name: "Butali Warriors", league: "PLM" }]) {
      expect(parseHash(buildHash({ tab: "results", overlay })).overlay).toEqual(overlay);
    }
    expect(buildHash({ overlay: { type: "eleven", name: "Butali Warriors", league: "PLM" } })).toBe("#/?o=eleven&n=Butali+Warriors&l=PLM");
    for (const bad of ["o=poster", "o=poster&w=photos", "o=poster&w=results&l=../x", "o=eleven", "o=eleven&k=men-u18", "o=eleven&u=https://evil.example/&n=x"]) expect(parseHash(`#/?${bad}`).overlay).toBeNull();
  });
});
