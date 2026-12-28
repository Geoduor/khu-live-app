// Offline checks for the drawn home page (docs/HOME_PAGE.md). Run after `npm run build`: node home.test.mjs
import crypto from "node:crypto";
import fs from "node:fs";
import { pathToFileURL } from "node:url";
import path from "node:path";

let fails = 0;
const check = (label, ok, extra = "") => { console.log(`  [${ok ? "PASS" : "FAIL"}] ${label}${ok || !extra ? "" : `  -> ${extra}`}`); if (!ok) fails++; };
const read = (f) => fs.readFileSync(new URL(f, import.meta.url), "utf8");
const count = (s, re) => (s.match(re) || []).length;

console.log("The page file");
const built = read("./build/index.html");
const inline = [...built.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
const print = inline.map((s) => `'sha256-${crypto.createHash("sha256").update(s).digest("base64")}'`);
const site = JSON.parse(read("./vercel.json"));
const csp = site.headers[0].headers.find((h) => h.key === "Content-Security-Policy").value;
check("the one script inside the page is the one vercel.json allows", print.length === 1 && csp.includes(print[0]), `put ${print} in script-src`);
check("no other inline script is allowed", !/script-src[^;]*'unsafe-inline'/.test(csp) && count(csp, /'sha256-/g) === 1);
const about = built.match(/name="description"\s+content="([^"]*)"/)?.[1] || "";
check("the description fits in a search result (50 to 160 letters)", about.length >= 50 && about.length <= 160, `${about.length}`);
check("without scores there is still one heading and a link to every page", count(built, /<h1/g) === 1 && ["leagues", "results", "fixtures", "tournaments", "news", "teams", "seasons"].every((p) => built.includes(`href="/${p}/"`)));

console.log("The site handed to Vercel");
const out = "./.vercel/output/";
const cfg = JSON.parse(read(`${out}config.json`));
const home = cfg.routes.findIndex((r) => r.dest === "/home-page");
check("the address / is the drawn page, before any file", home >= 0 && home < cfg.routes.findIndex((r) => r.handle === "filesystem") && new RegExp(cfg.routes[home].src).test("/") && !new RegExp(cfg.routes[home].src).test("/about.html"));
check("no plain index.html is left to be served instead", !fs.existsSync(new URL(`${out}static/index.html`, import.meta.url)));
const files = (d) => fs.readdirSync(new URL(d, import.meta.url), { recursive: true }).filter((f) => f !== "index.html").sort().join();
check("every other file of the build is there", files("./build/") === files(`${out}static/`));
const kept = JSON.parse(read(`${out}functions/home-page.prerender-config.json`));
check("kept by Vercel, redrawn no more than every 10 minutes, whatever follows the ?", kept.expiration >= 600 && Array.isArray(kept.allowQuery) && !kept.allowQuery.length);
check("a page to show before the first redraw", /<h1/.test(read(`${out}functions/${kept.fallback}`)));

console.log("Drawing the page");
const K = "https://www.kenyahockeyunion.org";
const game = (date, home_team, home_score, away_team, away_score, short = "PLM") => ({ date, home_team, home_score, away_team, away_score, league: "Premier League Men", league_short: short,
  home_team_url: `${K}/joomsport_team/a/`, away_team_url: `${K}/joomsport_team/b/`, home_logo_url: `${K}/a.png`, away_logo_url: "", match_url: `${K}/joomsport_match/${home_score}-${away_score}/`, venue: "" });
const soon = (days) => new Date(Date.now() + days * 86400000).toISOString().slice(0, 10);
const nasty = '</script><img src=x onerror="alert(1)">';
const answers = {
  "/api/leagues": { leagues: [{ key: "premier_league_men", name: "Premier League Men", short: "PLM", url: "" }] },
  "/api/results": { results: [game("13-12-2026 11:00", "Butali Warriors", 4, "Sikh Union Nairobi", 1), game("13-12-2026 09:00", nasty, 2, "Wazalendo", 2), ...Array.from({ length: 200 }, (_, i) => game("01-09-2026 10:00", `Old ${i}`, 1, "Side", 0))] },
  "/api/standings/all": { standings: { premier_league_men: { standings: [{ team: "Western Jaguars", points: "38", team_logo_url: "", played: "18" }, { team: "Second", points: "37" }] } } },
  "/api/fixtures": { fixtures: [game("05-01-2099 15:00", "Kenya Police", null, "Greensharks", null)] },
  "/api/roundups/latest": { slug: "r", title: "Kenya hockey round-up, Sat 12 – Sun 13 Dec 2026: Butali go top", days: "", url: "/news/kenya-hockey-round-up-2026-12-13" },
  "/api/kenya": { teams: [{ key: "men-u21", name: "Kenya under-21 men", short: "U21 men", next: { id: "jac.men", team: "men-u21", name: "Junior Africa Cup", place: "Nairobi", start: soon(5), end: soon(12), tid: "jac", out: false, game: null } },
    { key: "women", name: "Kenya women", short: "Women", next: { id: "ac.women", team: "women", name: "Africa Cup", place: "Nairobi", start: soon(-1), end: soon(4), tid: "ac", out: true, game: { date: soon(0), time: "14:00", stage: "Pool A", opp: "Egypt", id: "x1", live: { for: 7, against: 8, status: "Q3" } } } }], next: { team: "women" } },
  "/api/highlights/latest": { videos: [{ youtube_id: "abcdefghijk", title: "Butali 4–1 Sikh Union", subtitle: "Premier League Men" }] },
};
const quiet = { warn: console.warn, error: console.error };
console.warn = console.error = () => {};
const { default: handler } = await import(pathToFileURL(path.resolve(".vercel/output/functions/home-page.func/index.mjs")));
async function ask(missing = [], method = "GET") {
  let asked = 0;
  globalThis.fetch = async (u) => { asked++; const p = new URL(u).pathname; return missing.includes(p) ? new Response("no", { status: 503 }) : Response.json(answers[p]); };
  const r = { status: 0, headers: {}, body: "" };
  await handler({ method }, { writeHead: (s, h) => { r.status = s; r.headers = h; }, end: (b) => { r.body = b || ""; } });
  return { ...r, asked };
}
const page = await ask();
const drawn = page.body.match(/<!--home-->([\s\S]*?)<!--\/home-->/)?.[1] || "";
const json = page.body.match(/<script type="application\/json" id="first-data">([\s\S]*?)<\/script>/)?.[1] || "null";
const data = JSON.parse(json);
check("answers with a page", page.status === 200 && /text\/html/.test(page.headers["Content-Type"]), `${page.status}`);
check("the latest results are in it", drawn.includes("Butali Warriors") && drawn.includes("Sikh Union Nairobi") && /matches · 9 goals/.test(drawn.replace(/<!-- -->/g, "")));
check("so are the table leader, the next game and the round-up", drawn.includes("Western Jaguars") && drawn.includes("Kenya Police") && drawn.includes("Butali go top"));
check("Kenya's coming tournament, with a link to the team's page", drawn.includes("Junior Africa Cup") && drawn.includes('href="/kenya/men-u21"') && data.data["/api/kenya"].next.team === "women");
check("a game that is on: its time, not a score that would be minutes old", drawn.includes("Kenya v Egypt") && drawn.includes("14:00") && !drawn.includes("7 – 8") && !json.includes('"live"'));
check("one heading, and links to the main pages and each league's table", count(page.body, /<h1/g) === 1 && ["/leagues/", "/results/", "/fixtures/", "/tournaments/", "/teams/", "/seasons/", "/news/", "/leagues/premier-league-men"].every((h) => drawn.includes(`href="${h}"`)));
check("kick-off times are Kenyan", drawn.includes("15:00"));
check("a team name can never become code", !page.body.includes("<img src=x") && !json.includes("<"));
check("the app gets the same scores to open with, a short list only", data.data["/api/results"].results.length === 12 && data.data["/api/results"].partial === true && data.leaders.premier_league_men.team === "Western Jaguars" && !data.leaders.premier_league_men.played);
check("the page only changes when the scores do", (await ask()).body === page.body);
check("small enough to load fast", page.body.length < 110 * 1024, `${Math.round(page.body.length / 1024)} KB`);
check("nothing in it comes from another company's site", !/(?:src|href)="https?:\/\/(?!khulive\.co\.ke|khu-edge\.geoduor\.workers\.dev)/.test(page.body));
for (const need of ["/api/leagues", "/api/results", "/api/standings/all"]) check(`without ${need} it reports a failure, so the last good page stays`, (await ask([need])).status === 503);
const less = await ask(["/api/fixtures", "/api/highlights/latest", "/api/roundups/latest", "/api/kenya"]);
check("without the extras it still draws the scores", less.status === 200 && less.body.includes("Butali Warriors"));
const post = await ask([], "POST");
check("only reads are answered", post.status === 405 && post.asked === 0);
Object.assign(console, quiet);

console.log(fails ? `\n${fails} FAILED` : "\nall checks passed");
process.exit(fails ? 1 : 0);
