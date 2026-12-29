import { drawLogo } from "./shareCard";
import { INK, W, box, heading, write } from "./poster";
import { parseDate } from "./days";
import { shortDate } from "./khuDate";
import { ordinal } from "./ordinal";
import { monthOf, pathLine } from "./seasonReview";

/** The pictures of a season in numbers (utils/seasonReview.js): [{alt, draw, logos}], drawn by poster(). */

const plural = (n, one, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const day = (iso) => shortDate(iso).replace(/ \d{4}$/, ""); // the season is on the picture
const span = (r) => (r.from === r.to ? day(r.to) : `${day(r.from)} to ${day(r.to)}`);
const best = (rank, of, what) => (rank === 1 ? `Best ${what}` : rank <= of / 2 ? `${ordinal(rank)} best ${what}` : `${ordinal(rank)} of ${of}`);
const title = (ctx, text, y = 420) => write(ctx, text, 72, y, { size: 84, color: INK.amber });

/** A line of figures in a row, as on a scoreboard: [[figure, what]]. */
function strip(ctx, cells, y, size = 104) {
  box(ctx, 60, y, W - 120, 210);
  const w = (W - 120) / cells.length;
  cells.forEach(([figure, what], i) => {
    const x = 60 + w * (i + 0.5);
    write(ctx, figure, x, y + 118, { size, align: "center", max: w - 16 });
    write(ctx, what, x, y + 172, { font: "txt", size: 32, weight: 700, align: "center", color: INK.soft });
    if (i) { ctx.fillStyle = INK.rule; ctx.fillRect(60 + w * i, y + 40, 2, 130); }
  });
}

/** Two bars, one under the other, on the same scale: [[what, value, colour]]. */
function bars(ctx, rows, y) {
  const most = Math.max(...rows.map((r) => r[1]), 0.1);
  rows.forEach(([what, value, color], i) => {
    const at = y + i * 118;
    write(ctx, what, 72, at, { font: "txt", size: 34, color: INK.soft });
    box(ctx, 72, at + 20, Math.max(12, (W - 300) * (value / most)), 40, color, 6);
    write(ctx, value.toFixed(1), 92 + (W - 300) * (value / most), at + 60, { size: 60 });
  });
}

/** Places after each weekend. lines: [{team, path, color, width}], the last drawn on top. */
function race(ctx, lines, clubs, images, top = 760, bottom = 1580) {
  const left = 150, right = lines.length > 1 ? 940 : 900, days = lines.flatMap((l) => l.path.map((p) => p.day)).sort();
  const t0 = parseDate(days[0]).getTime(), t1 = parseDate(days[days.length - 1]).getTime();
  const x = (iso) => left + ((parseDate(iso).getTime() - t0) / Math.max(1, t1 - t0)) * (right - left);
  const y = (place) => top + ((place - 1) / Math.max(1, clubs - 1)) * (bottom - top);
  for (let p = 1; p <= clubs; p += 1) {
    ctx.fillStyle = INK.rule; ctx.fillRect(left, y(p) - 1, right - left, 2);
    write(ctx, p, 108, y(p) + 14, { size: 44, weight: 700, align: "right", color: p === 1 ? INK.amber : INK.faint });
  }
  // the first weekend of each month gets the month's name, where there is room for it
  let last = -200;
  days.filter((d, i) => days.findIndex((e) => e.slice(0, 7) === d.slice(0, 7)) === i).forEach((d) => {
    if (x(d) - last < 96) return;
    last = x(d);
    write(ctx, monthOf(d).slice(0, 3), x(d), bottom + 72, { font: "txt", size: 32, align: "center", color: INK.soft });
  });
  lines.forEach(({ team, path, color, width }) => {
    ctx.strokeStyle = ctx.fillStyle = color; ctx.lineWidth = width; ctx.lineJoin = ctx.lineCap = "round";
    ctx.beginPath(); path.forEach((p, i) => (i ? ctx.lineTo(x(p.day), y(p.place)) : ctx.moveTo(x(p.day), y(p.place)))); ctx.stroke();
    if (lines.length === 1) path.forEach((p) => { ctx.beginPath(); ctx.arc(x(p.day), y(p.place), width * 0.95, 0, 7); ctx.fill(); });
    const end = path[path.length - 1];
    if (lines.length > 1) drawLogo(ctx, images[team], team, x(end.day) + 56, y(end.place), 66);
    else write(ctx, ordinal(end.place), x(end.day) + 30, y(end.place) + 24, { size: 76, color });
  });
}

/** One result, as on a scoreboard. */
function result(ctx, images, g, y) {
  box(ctx, 60, y, W - 120, 330);
  [[g.home_team, 190], [g.away_team, W - 190]].forEach(([team, x]) => {
    drawLogo(ctx, images[team], team, x, y + 118, 140);
    write(ctx, team, x, y + 240, { font: "txt", size: 30, weight: 700, align: "center", max: 230, lines: 2, lead: 1.2 });
  });
  write(ctx, `${g.home_score}–${g.away_score}`, W / 2, y + 190, { size: 190, align: "center" });
  write(ctx, day(g.day), W / 2, y + 262, { font: "txt", size: 34, align: "center", color: INK.soft });
}

/** Rows of a figure and what it is: [[figure, what, detail]]. */
function facts(ctx, rows, y) {
  rows.forEach(([figure, what, detail], i) => {
    const at = y + i * 172;
    if (i) { ctx.fillStyle = INK.rule; ctx.fillRect(72, at - 118, W - 144, 2); }
    write(ctx, figure, 72, at + 8, { size: 118, max: 270 });
    write(ctx, what, 372, at - 32, { font: "txt", size: 42, weight: 700, max: W - 444 });
    write(ctx, detail, 372, at + 18, { font: "txt", size: 34, color: INK.soft, max: W - 444 });
  });
}

/** The scorers, at most six. */
function list(ctx, scorers, y, withClub, images) {
  scorers.slice(0, 6).forEach((s, i) => {
    const at = y + i * 164;
    if (i) { ctx.fillStyle = INK.rule; ctx.fillRect(72, at - 104, W - 144, 2); }
    const x = withClub ? 220 : 72;
    if (withClub) drawLogo(ctx, images[s.team], s.team, 130, at - 20, 104);
    write(ctx, s.name, x, withClub ? at - 24 : at + 4, { size: 74, max: W - 260 - x });
    if (withClub) write(ctx, s.team, x, at + 26, { font: "txt", size: 34, color: INK.soft, max: W - 260 - x });
    write(ctx, s.goals, W - 72, at + 16, { size: 116, align: "right", color: INK.amber });
  });
}
const sheetNote = (r, all) => (r.named < all ? `KHU's match sheets name the scorers of ${r.named} of the ${all} goals.` : "");

const enough = (r, all) => r.scorers.length > 1 && r.named >= all / 3; // fewer named, and the list says little about who scored most

/** r: clubReview(). about: {league, season, champion: the club that has won it}. logo: (name, full size) -> address of a crest. */
export function clubCards(r, about, logo) {
  const year = `${about.season}${r.over ? "" : " so far"}`, league = about.league.replace(" — ", ", "), sub = `${league} ${year}`, me = { [r.club]: logo(r.club, true) };
  const top = (ctx, im) => heading(ctx, im[r.club], r.club, sub);
  const record = `P${r.p} W${r.w} D${r.d} L${r.l}`, line = r.path.length ? pathLine(r, ordinal) : "", won = r.over && about.champion === r.club;
  const cards = [{
    alt: `${r.club}: ${won ? "champions of" : `${ordinal(r.place)} of ${r.clubs} in`} the ${sub}, ${plural(r.pts, "point")}, ${record}, goals ${r.gf}–${r.ga}.`, logos: me,
    draw: (ctx, im) => {
      write(ctx, r.over ? `Season ${about.season} in numbers` : `${about.season} in numbers, so far`, W / 2, 250, { size: 76, align: "center", color: INK.amber });
      drawLogo(ctx, im[r.club], r.club, W / 2, 480, 320);
      write(ctx, r.club, W / 2, 790, { size: 118, align: "center", max: W - 140 });
      if (won) write(ctx, "Champions", W / 2, 1140, { size: 280, weight: 900, align: "center", max: W - 120, color: INK.amber });
      else write(ctx, ordinal(r.place), W / 2, 1200, { size: 440, weight: 900, align: "center" });
      write(ctx, league, W / 2, 1296, { font: "txt", size: 44, weight: 700, align: "center", color: INK.soft, max: W - 140 });
      strip(ctx, [[r.pts, "Pts"], [r.p, "P"], [r.w, "W"], [r.d, "D"], [r.l, "L"]], 1370);
    },
  }, line && {
    alt: `Place after every weekend. ${line}.`, logos: me,
    draw: (ctx, im) => {
      top(ctx, im); title(ctx, "Place after every weekend");
      write(ctx, line, 72, 540, { size: 116, max: W - 144, lines: 2 });
      race(ctx, [{ team: r.club, path: r.path, color: INK.amber, width: 13 }], r.clubs, im, 780);
    },
  }, {
    alt: `Goals: ${r.gf} for (${best(r.attack, r.clubs, "attack").toLowerCase()}), ${r.ga} against (${best(r.defence, r.clubs, "defence").toLowerCase()}), ${plural(r.cleanSheets, "clean sheet")}.`, logos: me,
    draw: (ctx, im) => {
      top(ctx, im); title(ctx, "Goals");
      [[r.gf, "GF", best(r.attack, r.clubs, "attack"), 72], [r.ga, "GA", best(r.defence, r.clubs, "defence"), 580]].forEach(([n, what, rank, x]) => {
        write(ctx, n, x, 790, { size: 400, weight: 900, max: 440 });
        write(ctx, what, x, 880, { size: 80, weight: 700, color: INK.soft });
        write(ctx, rank, x, 940, { font: "txt", size: 38, weight: 700, max: 430 });
      });
      write(ctx, "Per game", 72, 1080, { size: 64 });
      bars(ctx, [["GF", r.gf / r.p, INK.amber], ["GA", r.ga / r.p, INK.white], ["Average of the league", r.leagueRate, INK.faint]], 1140);
      if (r.cleanSheets) write(ctx, plural(r.cleanSheets, "clean sheet"), 72, 1610, { size: 110, max: W - 144 });
    },
  }].filter(Boolean);
  const g = r.bestWin || r.bestDraw;
  if (g) {
    const where = (x) => `W${x.w} D${x.d} L${x.l}`;
    cards.push({
      alt: `${r.bestWin ? "Biggest win" : "Best result"}: ${g.game.home_team} ${g.game.home_score}–${g.game.away_score} ${g.game.away_team}, ${day(g.day)}. Longest unbeaten run: ${plural(r.unbeaten.n, "game")}. Home ${where(r.home)}, away ${where(r.away)}.`,
      logos: { ...me, [g.opponent]: logo(g.opponent) },
      draw: (ctx, im) => {
        top(ctx, im); title(ctx, r.bestWin ? "Biggest win" : "Best result");
        result(ctx, im, g.game, 480);
        facts(ctx, [
          r.unbeaten.n > 1 && [r.unbeaten.n, "games unbeaten", span(r.unbeaten)],
          r.winning?.n > 1 && [r.winning.n, "wins in a row", span(r.winning)],
          r.home.w > 0 && [r.home.w, r.home.w === 1 ? "win at home" : "wins at home", where(r.home)], r.away.w > 0 && [r.away.w, r.away.w === 1 ? "win away" : "wins away", where(r.away)],
          !r.w && [r.d, r.d === 1 ? "draw" : "draws", `Home ${where(r.home)}, away ${where(r.away)}`],
        ].filter(Boolean), 1010);
      },
    });
  }
  if (enough(r, r.gf)) {
    cards.push({
      alt: `Scorers: ${r.scorers.slice(0, 6).map((s) => `${s.name} ${s.goals}`).join(", ")}. ${sheetNote(r, r.gf)}`, logos: me,
      draw: (ctx, im) => {
        top(ctx, im); title(ctx, "Scorers");
        list(ctx, r.scorers, 590, false, im);
        write(ctx, sheetNote(r, r.gf), 72, 1640, { font: "txt", size: 32, color: INK.soft, max: W - 144, lines: 2 });
      },
    });
  }
  return cards;
}

/** r: leagueReview(). champion: the club that has won it, "" while that is open. */
export function leagueCards(r, about, logo, champion = "") {
  const year = `${about.season}${r.over ? "" : " so far"}`, league = about.league.replace(" — ", ", "), first = r.table[0], four = r.table.slice(0, 4).map((x) => x.team);
  const top = (ctx) => { write(ctx, league, 72, 200, { size: 84, max: W - 144 }); write(ctx, `Season ${year}`, 72, 254, { font: "txt", size: 34, color: INK.soft }); };
  const logos = (...teams) => Object.fromEntries(teams.map((t) => [t, logo(t)]));
  const of = (team) => r.paths.find((p) => p.team === team).path;
  const cards = [{
    alt: `${league} ${year}: ${champion ? `champions ${champion}` : `${first.team} lead`} with ${plural(first.pts, "point")}. ${r.games} games, ${r.goals} goals.`, logos: { [first.team]: logo(first.team, true) },
    draw: (ctx, im) => {
      write(ctx, r.over ? `Season ${about.season} in numbers` : `${about.season} in numbers, so far`, W / 2, 250, { size: 76, align: "center", color: INK.amber });
      write(ctx, league, W / 2, 360, { size: 104, align: "center", max: W - 140 });
      drawLogo(ctx, im[first.team], first.team, W / 2, 620, 340);
      write(ctx, champion ? "Champions" : "Top of the table", W / 2, 960, { font: "txt", size: 44, weight: 700, align: "center", color: INK.soft });
      write(ctx, first.team, W / 2, 1090, { size: 136, align: "center", max: W - 140, lines: 2 });
      strip(ctx, [[first.pts, "Pts"], [first.w, "W"], [first.d, "D"], [first.l, "L"], [first.gd > 0 ? `+${first.gd}` : first.gd, "GD"]], 1370);
    },
  }, {
    alt: `The race: ${four.map((t, i) => `${ordinal(i + 1)} ${t}`).join(", ")}.`, logos: logos(...four),
    draw: (ctx, im) => {
      top(ctx); title(ctx, "The race");
      write(ctx, `${first.team}: ${pathLine({ path: of(first.team), place: 1, clubs: r.clubs }, ordinal).replace(/^T/, "t")}`, 72, 530, { size: 92, max: W - 144, lines: 2 });
      const colors = [INK.amber, "rgba(255,255,255,.9)", "rgba(255,255,255,.55)", "rgba(255,255,255,.32)"];
      race(ctx, four.map((team, i) => ({ team, path: of(team), color: colors[i], width: i ? 8 : 14 })).reverse(), r.clubs, im, 760);
    },
  }, {
    alt: `${r.goals} goals in ${plural(r.games, "game")}. Home wins ${r.homeWins}, draws ${r.draws}, away wins ${r.awayWins}.`, logos: {},
    draw: (ctx) => {
      top(ctx); title(ctx, "Goals");
      write(ctx, r.goals, 72, 830, { size: 460, weight: 900 });
      write(ctx, `in ${plural(r.games, "game")}, ${(r.goals / r.games).toFixed(1)} a game`, 72, 910, { font: "txt", size: 44, weight: 700, color: INK.soft });
      const parts = [[r.homeWins, "Home wins", INK.amber], [r.draws, "Draws", INK.faint], [r.awayWins, "Away wins", INK.white]];
      let x = 72;
      parts.forEach(([n, what, color]) => {
        const w = (W - 144) * (n / r.games);
        ctx.fillStyle = color; ctx.fillRect(x, 1090, w - 8, 90);
        write(ctx, n, x, 1300, { size: 110 }); write(ctx, what, x, 1350, { font: "txt", size: 32, color: INK.soft, max: Math.max(w - 16, 150) });
        x += w;
      });
      facts(ctx, [[r.attack.n, "GF, the most", r.attack.teams], [r.defence.n, "GA, the fewest", r.defence.teams]], 1490);
    },
  }, {
    alt: `Biggest win: ${r.biggestWin.home_team} ${r.biggestWin.home_score}–${r.biggestWin.away_score} ${r.biggestWin.away_team}. Longest unbeaten run: ${r.unbeaten.team}, ${plural(r.unbeaten.n, "game")}.`,
    logos: logos(r.biggestWin.home_team, r.biggestWin.away_team),
    draw: (ctx, im) => {
      top(ctx); title(ctx, "Biggest win");
      result(ctx, im, r.biggestWin, 480);
      const g = r.mostGoals, high = g.home_score + g.away_score;
      facts(ctx, [
        [r.unbeaten.n, "games unbeaten", `${r.unbeaten.team}, ${span(r.unbeaten)}`],
        [r.winning.n, "wins in a row", `${r.winning.team}, ${span(r.winning)}`],
        [r.cleanSheets.n, "clean sheets", r.cleanSheets.team],
        g !== r.biggestWin && [high, "goals in one game", `${g.home_team} ${g.home_score}–${g.away_score} ${g.away_team}`],
      ].filter(Boolean), 1010);
    },
  }];
  if (enough(r, r.goals)) {
    const names = r.scorers.slice(0, 6);
    cards.push({
      alt: `Top scorers: ${names.map((s) => `${s.name} (${s.team}) ${s.goals}`).join(", ")}. ${sheetNote(r, r.goals)}`, logos: logos(...names.map((s) => s.team)),
      draw: (ctx, im) => {
        top(ctx); title(ctx, "Top scorers");
        list(ctx, names, 590, true, im);
        write(ctx, sheetNote(r, r.goals), 72, 1640, { font: "txt", size: 32, color: INK.soft, max: W - 144, lines: 2 });
      },
    });
  }
  return cards;
}
