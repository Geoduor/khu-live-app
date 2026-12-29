import { useContext } from "react";
import { OpenPageContext } from "../utils/navContext";
import { buildHash } from "../utils/tabHash";
import AppLink from "./AppLink";
import { ChartIcon } from "./Icons";
import TeamLogo from "./TeamLogo";

const TOP = ["PLM", "PLW"];
/** All but a game or two are played (everybody plays everybody twice). */
const over = (rows) => { const n = rows.filter((r) => Number(r.played) > 0).length; return n > 3 && rows.reduce((s, r) => s + Number(r.played), 0) / 2 >= 0.95 * n * (n - 1); };

/**
 * Home, between two seasons: the Premier Leagues' clubs, each opening its season in numbers. It comes when a league is
 * played out and goes when its next season starts. tables: /api/standings/all; mine(row): a club this fan follows.
 */
export default function HomeSeason({ tables, mine }) {
  const openPage = useContext(OpenPageContext);
  const leagues = Object.values(tables?.standings || {}).filter((b) => TOP.includes(b.short) && over(b.standings || [])).sort((a, b) => TOP.indexOf(a.short) - TOP.indexOf(b.short));
  if (!openPage || !leagues.length) return null;
  const link = (league, club = "") => {
    const page = { type: "review", club, league, season: "" };
    return { href: buildHash({ tab: "home", overlay: page }), onOpen: () => openPage(page) };
  };
  const clubs = leagues.flatMap((b) => b.standings.filter((r) => Number(r.played) >= 5).map((r) => ({ ...r, league: b.short })));
  clubs.sort((a, b) => Boolean(mine(b)) - Boolean(mine(a)));
  return (
    <section className="hm-block" aria-label={`Season ${leagues[0].season} in numbers`}>
      <div className="hm-shead"><h2 className="hm-h">Season {leagues[0].season} in numbers<small>Your club&apos;s year, as pictures to share</small></h2></div>
      <div className="hm-rail rv-tiles">
        {leagues.map((b) => <AppLink key={b.short} className="rv-tile" {...link(b.short)}><span className="rv-tile-ic"><ChartIcon size={28} /></span>{b.league.replace(" League", "")}</AppLink>)}
        {clubs.map((r) => <AppLink key={`${r.league}|${r.team}`} className="rv-tile" {...link(r.league, r.team)}><TeamLogo src={r.team_logo_url} name={r.team} className="rv-tile-crest" />{r.team}</AppLink>)}
      </div>
    </section>
  );
}
