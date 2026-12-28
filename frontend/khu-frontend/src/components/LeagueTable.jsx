import { useDiffedStandings } from "../hooks/useDiffedStandings";
import { teamKey } from "../hooks/useFavorites";
import TeamLogo from "./TeamLogo";

/** The columns of each view; "team" stretches. */
const VIEWS = {
  short: ["played", "gd", "points"],
  full: ["played", "won", "drawn", "lost", "gd", "points"],
  form: ["form", "points"],
};
const HEAD = { played: "P", won: "W", drawn: "D", lost: "L", gd: "GD", points: "Pts", form: "Last 5" };
const SPOKEN = { played: "played", won: "won", drawn: "drawn", lost: "lost", gd: "goal difference", points: "points", form: "last five results" };

const NAMES = { short: "Short", full: "Full", form: "Form" };
/** Short / Full / Form: which columns the table shows. */
export function ColumnPicker({ value, onChange, options }) {
  return (
    <div className="lt-views" role="tablist" aria-label="Columns">
      {options.map((k) => (
        <button key={k} type="button" role="tab" aria-selected={value === k} className={value === k ? "on" : ""} onClick={() => onChange(k)}>{NAMES[k]}</button>
      ))}
    </div>
  );
}

/** What the coloured places of a table lead to. zones: [{from, to, kind: "up" | "down", label}] (backend: club_records.py). */
export function ZoneKey({ zones }) {
  if (!zones?.length) return null;
  return (
    <ul className="lt-key">
      {zones.map((z) => <li key={z.label}><i className={`lt-z-${z.kind}`} aria-hidden="true" />{z.from === z.to ? z.from : `${z.from}–${z.to}`} {z.label}</li>)}
    </ul>
  );
}

/**
 * The league table. One line per team (no wrapping names): Short shows P, GD
 * and points; Full adds W, D, L; Form shows the last five results. The leader's
 * position is red, followed teams are tinted with a star, a team that moved
 * shows an arrow and fresh points flash. Tap a team for its page. zones: see ZoneKey.
 */
export default function LeagueTable({ data, view = "short", leagueShort = "", onOpenTeam, isFavorite, zones = [] }) {
  const rows = useDiffedStandings(data);
  const cols = VIEWS[view] || VIEWS.short;

  return (
    <table className={`lt lt-${view}`}>
      <colgroup>
        <col className="lt-c-pos" />
        <col />
        {cols.map((c) => <col key={c} className={`lt-c-${c}`} />)}
      </colgroup>
      <thead>
        <tr>
          <th scope="col" className="lt-pos"><span aria-hidden="true">#</span><span className="sr-only">Position</span></th>
          <th scope="col" className="lt-team-h">Team</th>
          {cols.map((c) => (
            <th key={c} scope="col" className={`lt-${c}`}><abbr title={SPOKEN[c]}>{HEAD[c]}</abbr></th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((t, i) => {
          const gd = parseInt(t.goal_diff, 10);
          const gdText = Number.isNaN(gd) ? (t.goal_diff ?? "") : gd > 0 ? `+${gd}` : `${gd}`;
          const followed = Boolean(isFavorite && isFavorite(teamKey(t.team_url, t.team)));
          const clickable = Boolean(t.team_url && onOpenTeam);
          const open = () => clickable && onOpenTeam(t.team_url, t.team, leagueShort);
          const lead = String(t.position) === "1" && !t.is_placeholder;
          const zone = zones.find((z) => t.position >= z.from && t.position <= z.to);
          return (
            <tr
              key={`${t.team}|${i}`}
              className={[t._flash ? "row-flash" : "", t.is_placeholder ? "lt-placeholder" : "", followed ? "lt-followed" : "", lead ? "lt-lead" : "", zone ? `lt-z-${zone.kind}` : ""].filter(Boolean).join(" ")}
              onClick={clickable ? open : undefined}
            >
              <td className="lt-pos">
                <span className="lt-posn">{t.position}</span>
                {t._rankDelta > 0 && <span className="lt-move up" aria-label="moved up">▲</span>}
                {t._rankDelta < 0 && <span className="lt-move down" aria-label="moved down">▼</span>}
              </td>
              <td className="lt-teamcell">
                {clickable ? (
                  <button type="button" className="lt-team" onClick={(e) => { e.stopPropagation(); open(); }}>
                    <TeamLogo src={t.team_logo_url} name={t.team} className="lt-logo" />
                    <span className="lt-name">{t.team}</span>
                    {followed && <span className="lt-star" title="You follow this team" aria-label="followed">★</span>}
                  </button>
                ) : (
                  <span className="lt-team">
                    <TeamLogo src={t.team_logo_url} name={t.team} className="lt-logo" />
                    <span className="lt-name">{t.team}</span>
                  </span>
                )}
                {t.is_placeholder && <span className="lt-yet">Yet to play</span>}
              </td>
              {cols.map((c) => {
                if (c === "gd") return <td key={c} className={`lt-gd ${gd > 0 ? "pos" : gd < 0 ? "neg" : ""}`}>{gdText}</td>;
                if (c === "points") {
                  return (
                    <td key={c} className="lt-points">
                      {t.points}
                      {t._pointsDelta > 0 && <span className="lt-gain">+{t._pointsDelta}</span>}
                    </td>
                  );
                }
                if (c === "form") {
                  const f = t.is_placeholder ? [] : (t.form || []);
                  return (
                    <td key={c} className="lt-form">
                      {f.length ? (
                        <span className="lt-formrow" aria-label={`Last results: ${f.join(" ")}`}>
                          {f.map((x, fi) => <i key={fi} className={`lt-f lt-f-${x === "?" ? "u" : x}`} aria-hidden="true">{x}</i>)}
                        </span>
                      ) : "—"}
                    </td>
                  );
                }
                return <td key={c} className={`lt-${c}`}>{t[c]}</td>;
              })}
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}
