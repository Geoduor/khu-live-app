import { useEffect, useState } from "react";
import { getAllStandings, getStats, peekAllStandings, peekStats } from "../api";
import { ordinal } from "../utils/ordinal";

const loose = (s) => String(s || "").toLowerCase().replace(/[^a-z0-9]+/g, "");
const num = (v) => Number(v) || 0;
const aGame = (goals, row) => (num(goals) / num(row.played)).toFixed(1);

/** The league table both clubs are in: the one asked for, else any with both. */
function tableOf(tables, league, a, b) {
  const blocks = Object.entries(tables?.standings || {});
  const row = (block, name) => (block.standings || []).find((r) => loose(r.team) === loose(name));
  const hit = blocks.filter(([, x]) => row(x, a) && row(x, b)).sort(([k, x]) => (x.short === league || k === league ? -1 : 1))[0];
  return hit ? { short: hit[1].short, a: row(hit[1], a), b: row(hit[1], b) } : null;
}

const Form = ({ row }) => ((row.form || []).length
  ? <span className="lt-formrow" aria-label={`Last results: ${row.form.join(" ")}`}>{row.form.map((x, i) => <i key={i} className={`lt-f lt-f-${x === "?" ? "u" : x}`} aria-hidden="true">{x}</i>)}</span>
  : "–");

/**
 * Two clubs side by side: place, points, last results, goals and top scorer this season. From the table and the stats
 * the app has anyway. Nothing when they are not in one table, or one of them has not played yet.
 */
export default function MatchPreview({ a, b, league = "", onOpenPlayer }) {
  const [tables, setTables] = useState(() => peekAllStandings());
  const found = tableOf(tables, league, a, b);
  const short = found?.short || "";
  const [stats, setStats] = useState(() => peekStats(short));
  useEffect(() => {
    let alive = true;
    getAllStandings().then((d) => alive && setTables(d)).catch(() => {});
    return () => { alive = false; };
  }, []);
  useEffect(() => {
    if (!short) return undefined;
    let alive = true;
    setStats(peekStats(short));
    getStats(short).then((d) => alive && setStats(d)).catch(() => {});
    return () => { alive = false; };
  }, [short]);

  if (!found || !num(found.a.played) || !num(found.b.played)) return null;
  const best = (row) => (stats?.scorers || []).find((p) => p.team_name === row.team);
  const Scorer = ({ row }) => {
    const p = best(row);
    if (!p) return "–";
    const text = <>{p.player_name} <b>{p.goals}</b></>;
    return p.player_id && onOpenPlayer ? <button type="button" className="mp-player" onClick={() => onOpenPlayer(p.player_id)}>{text}</button> : text;
  };
  // [what, home, away, 1 when home is better, -1 when away is]
  const line = (label, of, more = true, show = of) => {
    const d = (num(of(found.a)) - num(of(found.b))) * (more ? 1 : -1);
    return [label, show(found.a), show(found.b), Math.sign(d)];
  };
  const lines = [
    line("Place", (r) => r.position, false, (r) => ordinal(r.position)),
    line("Points", (r) => r.points),
    ["Last five", <Form row={found.a} />, <Form row={found.b} />, 0],
    line("Goals a game", (r) => aGame(r.goals_for, r)),
    line("Let in a game", (r) => aGame(r.goals_against, r), false),
    (best(found.a) || best(found.b)) && ["Top scorer", <Scorer row={found.a} />, <Scorer row={found.b} />, 0],
  ].filter(Boolean);
  return (
    <section className="mp" aria-label={`This season: ${a} and ${b}`}>
      <div className="h2h-title">This season</div>
      <table>
        <thead className="sr-only"><tr><th scope="col">{a}</th><th scope="col">Compared</th><th scope="col">{b}</th></tr></thead>
        <tbody>
          {lines.map(([label, x, y, better]) => (
            <tr key={label}>
              <td className={better > 0 ? "mp-best" : ""}>{x}</td>
              <th scope="row">{label}</th>
              <td className={better < 0 ? "mp-best" : ""}>{y}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
