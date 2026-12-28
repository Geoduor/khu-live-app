import { ordinal } from "../utils/ordinal";
import { shortDate } from "../utils/khuDate";
import { TrophyIcon } from "./Icons";

const month = (day) => shortDate(day).split(" ").slice(1).join(" "); // "9 Apr 2023" -> "Apr 2023"

/** A club's titles and records (backend: club_records.py), over its seasons. A game opens every meeting with that club. */
export default function ClubHonours({ teamName, data, league, onOpenVersus }) {
  const { titles = [], best_finish: best, records, africa } = data;
  if (!records) return null; // an answer from before this was added
  const topTier = titles.length ? titles[0].tier : 9;
  const game = (label, g) => g && {
    label, value: `${g.goals_for}–${g.goals_against}`, sub: `${g.home ? "v" : "at"} ${g.opponent}, ${shortDate(g.date)}`,
    open: () => onOpenVersus && onOpenVersus({ a: teamName, b: g.opponent, league: g.league_short || league }),
  };
  const run = (label, r) => r && { label, value: `${r.value} games`, sub: `${month(r.first)} to ${r.on ? "now" : month(r.last)}` };
  const { biggest_win: win, biggest_defeat: defeat, most_goals: most } = records;
  const same = (g) => g && g.date === most?.date && g.opponent === most.opponent;
  const rows = [game("Biggest win", win), game("Biggest defeat", defeat), !same(win) && !same(defeat) && game("Most goals", most),
    run("Unbeaten", records.unbeaten), run("Wins in a row", records.winning)].filter(Boolean);
  const medals = [["2nd in Africa", africa?.second], ["3rd in Africa", africa?.third]].filter(([, years]) => years?.length);
  if (!titles.length && !best && !rows.length && !africa?.cup) return null;
  return (
    <section className="cr" aria-label="Honours and records">
      <div className="cr-h">Honours and records</div>
      {africa?.titles?.length > 0 && (
        <div className="cr-title">
          <TrophyIcon size={20} className="sn-cup" />
          <span><b>Champions of Africa</b><small>{africa.cup}: {africa.titles.join(", ")}{africa.as.length > 0 && `. As ${[...africa.as].reverse().join(" and ")}`}</small></span>
          <b className="cr-n">{africa.titles.length}<small>×</small></b>
        </div>
      )}
      {titles.map((t) => (
        <div key={`${t.short}|${t.club}`} className="cr-title">
          <TrophyIcon size={20} className="sn-cup" />
          <span><b>{t.league}</b><small>{t.years.join(", ")}{t.club !== teamName && ` as ${t.club}`}</small></span>
          <b className="cr-n">{t.years.length}<small>×</small></b>
        </div>
      ))}
      {medals.map(([label, years]) => <div key={label} className="cr-row"><span>{label}</span><b>{years.length}×</b><small>{years.join(", ")}</small></div>)}
      {best && best.tier < topTier && <div className="cr-row"><span>Best finish</span><b>{ordinal(best.position)}</b><small>{best.league}, {best.years.join(", ")}</small></div>}
      {rows.map((r) => {
        const inner = <><span>{r.label}</span><b>{r.value}</b><small>{r.sub}</small></>;
        return r.open ? <button key={r.label} type="button" className="cr-row" onClick={r.open}>{inner}</button> : <div key={r.label} className="cr-row">{inner}</div>;
      })}
    </section>
  );
}
