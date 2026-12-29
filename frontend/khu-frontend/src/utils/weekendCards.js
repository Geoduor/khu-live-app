import { drawLogo } from "./shareCard";
import { INK, W, box, write } from "./poster";
import { isoDay, kickoff, parseKhuDate } from "./khuDate";
import { weekdayRange } from "./days";

/** All games or results of a weekend, one picture for each league: [{alt, draw, logos}], drawn by poster(). */

/** The Monday of a day's week, "2026-12-07". */
const weekOf = (day) => { const d = new Date(`${day}T12:00:00Z`); d.setUTCDate(d.getUTCDate() - ((d.getUTCDay() + 6) % 7)); return d.toISOString().slice(0, 10); };

/** The games by weekend (a midweek game goes with the weekend after it): [{key, label: "Sat 12 – Sun 13 Dec 2026", games}]. */
export function weekends(matches, newestFirst = false) {
  const by = new Map();
  (matches || []).forEach((m) => { const day = isoDay(m.date); if (day) { const k = weekOf(day); by.set(k, [...(by.get(k) || []), { ...m, day }]); } });
  const list = [...by].map(([key, games]) => {
    const days = games.map((g) => g.day).sort();
    return { key, label: weekdayRange({ start_date: days[0], end_date: days[days.length - 1] }), games: games.sort((a, b) => parseKhuDate(a.date) - parseKhuDate(b.date)) };
  }).sort((a, b) => (a.key < b.key ? -1 : 1));
  return newestFirst ? list.reverse() : list;
}

const OFF = { postponed: "PPD", cancelled: "OFF", suspended: "STOP", abandoned: "ABD" };
const dayName = (m) => parseKhuDate(m.date).toLocaleDateString("en-GB", { weekday: "short" });
const scored = (m) => m.home_score != null && m.away_score != null;
/** What stands between the two clubs: the score, the day and kick-off, or why there is none. */
const middle = (m) => (OFF[m.status_info?.status] || (scored(m) ? `${m.home_score}–${m.away_score}` : [dayName(m), kickoff(m.date)].filter(Boolean).join(" ")));

/** One game, as tall as there is room for: few games get bigger ones. */
function row(ctx, m, images, y, h) {
  const k = Math.min(1.36, h / 156), mid = y + h / 2, crest = 92 * k, hw = scored(m) && m.home_score > m.away_score, aw = scored(m) && m.away_score > m.home_score;
  box(ctx, 48, y + 5, W - 96, h - 10, "rgba(255,255,255,.06)", 20);
  drawLogo(ctx, images[m.home_team], m.home_team, 66 + crest / 2, mid, crest);
  drawLogo(ctx, images[m.away_team], m.away_team, W - 66 - crest / 2, mid, crest);
  const edge = 412, max = edge - 84 - crest;
  const name = (text, x, align, faint) => {
    const size = 44 * Math.min(k, 1.2);
    ctx.font = `700 ${size}px 'Barlow Condensed'`;
    write(ctx, text, x, mid + (ctx.measureText(text).width > max ? -6 : size / 3), { size, weight: 700, align, max, lines: 2, lead: 0.96, color: faint ? INK.soft : INK.white });
  };
  name(m.home_team, edge, "right", aw);
  name(m.away_team, W - edge, "left", hw);
  const off = OFF[m.status_info?.status], under = scored(m) ? dayName(m) : m.venue || "";
  write(ctx, middle(m), W / 2, mid + 12 * k, { size: (scored(m) ? 86 : 64) * k, align: "center", max: 216, color: scored(m) || off ? INK.white : INK.amber });
  write(ctx, under, W / 2, mid + 48 * k, { font: "txt", size: 26, align: "center", color: INK.soft, max: 236 });
}

/** what: "results" or "fixtures"; weekend: one of weekends(); leagues: [{short, name}] in their order; logo: address -> address to load. */
export function weekendCards({ what, weekend, leagues, logo }) {
  return leagues.map(({ short, name }) => {
    const games = weekend.games.filter((m) => m.league_short === short), title = name.replace(" — ", ", ");
    if (!games.length) return null;
    const logos = Object.fromEntries(games.flatMap((m) => [[m.home_team, logo(m.home_logo_url)], [m.away_team, logo(m.away_logo_url)]]));
    const goals = games.reduce((s, m) => s + (scored(m) ? m.home_score + m.away_score : 0), 0);
    return {
      alt: `${title}, ${weekend.label}: ${games.map((m) => `${m.home_team} ${scored(m) ? middle(m) : "v"} ${m.away_team}${scored(m) ? "" : `, ${middle(m)}`}`).join("; ")}.`, logos,
      draw: (ctx, images) => {
        write(ctx, what === "results" ? "Results" : "Fixtures", 60, 210, { size: 84, color: INK.amber });
        write(ctx, title, 60, 320, { size: 112, max: W - 120 });
        write(ctx, weekend.label, 60, 384, { font: "txt", size: 40, color: INK.soft });
        const top = 440, h = Math.min(230, (1650 - top) / games.length);
        games.forEach((m, i) => row(ctx, m, images, top + i * h, h));
        if (what === "results") write(ctx, `${games.length} ${games.length === 1 ? "game" : "games"}, ${goals} ${goals === 1 ? "goal" : "goals"}`, 60, top + games.length * h + 62, { font: "txt", size: 36, color: INK.soft });
      },
    };
  }).filter(Boolean);
}
