import { useEffect, useState } from "react";
import { getKenya, peekKenya } from "../api";
import { dayText, inDays, todayKey, weekdayRange } from "../utils/days";
import { KENYA, liveScore, soon, together } from "../utils/kenya";
import AppLink from "./AppLink";
import Flag from "./Flag";

/** What to show: a row for each team's next game, and one for a tournament of which the fixtures are not out yet. */
function rowsOf(teams) {
  const rows = teams.filter((t) => t.next.game).map(({ key, short, next: { game: g } }) => ({
    team: key, flag: g.opp, title: g.away ? `${g.opp} v ${KENYA}` : `${KENYA} v ${g.opp}`, sub: `${short}, ${g.stage}`, live: Boolean(g.live),
    big: g.live ? liveScore(g) : g.time || dayText(g.date), small: g.live ? "Live" : inDays(g.date),
  }));
  const waiting = teams.filter((t) => !t.next.out);
  for (const tid of new Set(waiting.map((t) => t.next.tid))) {
    const those = waiting.filter((t) => t.next.tid === tid), { next } = those[0];
    rows.push({ team: those[0].key, flag: KENYA, title: next.name, sub: `${together(those.map((t) => t.short))}, ${next.place}`, big: dayText(next.start), small: inDays(next.start) });
  }
  return rows;
}

/** Home: Kenya's next games, from a month before a tournament until it is over. Nothing in between. */
export default function HomeKenya({ onOpen }) {
  const [front, setFront] = useState(() => peekKenya());
  const teams = soon(front), rows = rowsOf(teams);
  const matchday = teams.some((t) => t.next.game?.date <= todayKey());
  useEffect(() => {
    let alive = true;
    const load = () => getKenya().then((d) => alive && setFront(d)).catch(() => {});
    load();
    const again = matchday ? setInterval(() => { if (document.visibilityState === "visible") load(); }, 60000) : null;
    return () => { alive = false; clearInterval(again); };
  }, [matchday]);
  if (!rows.length) return null;
  const { next } = teams[0];
  return (
    <section className="hm-block" aria-label="Kenya's national teams">
      <div className="hm-shead">
        <h2 className="hm-h">Kenya{next.out && <small>{next.name}, {weekdayRange({ start_date: next.start, end_date: next.end })}</small>}</h2>
        <AppLink className="hm-link" href="/kenya/" onOpen={() => onOpen(null)}>National teams</AppLink>
      </div>
      <div className="hm-leagues">
        {rows.map((r) => (
          <AppLink key={`${r.team}|${r.title}`} className="hm-league hm-ke" href={`/kenya/${r.team}`} onOpen={() => onOpen(r.team)}>
            <Flag name={r.flag} />
            <span className="hm-league-txt"><span className="hm-ke-title">{r.title}</span><span className="hm-ke-sub">{r.sub}</span></span>
            <span className={`hm-ke-when${r.live ? " on" : ""}`}><b>{r.big}</b><small>{r.small}</small></span>
          </AppLink>
        ))}
      </div>
    </section>
  );
}
