import { useEffect, useMemo, useState } from "react";
import { FANTASY_LEAGUE, fullLogoUrl, getFantasyLeagues, teamLogoUrl } from "../api";
import { useFantasy } from "../hooks/useFantasy";
import { dayText, weekdayRange } from "../utils/days";
import { SHAPES, spots } from "../utils/eleven";
import { elevenCard } from "../utils/elevenCard";
import { WORDS, costOf, freeChanges, fresh, fill, hindrance, idsOf, many, money, played, put, reshape, same, signed, teamOf } from "../utils/fantasy";
import { ordinal } from "../utils/ordinal";
import { becomePlayer, playerNumber } from "../utils/predict";
import { khuCrestUrl } from "../utils/shareCard";
import { buildHash } from "../utils/tabHash";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import FantasyPitch from "./FantasyPitch";
import { Group, Groups, Kinds, LEAGUE_WORDS, Moved, MyPhone, Pages } from "./Friends";
import LoadingState from "./LoadingState";
import PictureSet from "./PictureSet";
import PlayerPoints from "./PlayerPoints";
import PlayerSheet from "./PlayerSheet";
import TeamLogo from "./TeamLogo";

/*
 * Fantasy hockey: three pages (my team, my points, the groups of friends), and the page of one group (Friends.jsx). The groups
 * and the player's number are those of the predictions. For fun: nothing here may look like a bet.
 */
const VIEWS = [["team", "My team"], ["points", "Points"], ["groups", "Groups"]];
const NEXT = { GK: "a goalkeeper", DEF: "a defender", MID: "a midfielder", FWD: "a forward" };
const range = ([first, last]) => weekdayRange({ start_date: first, end_date: last }).replace(/ \d{4}$/, "");

/** What gives points. */
function Rules({ rules, open }) {
  const rows = [["Win", () => rules.win], ["Draw", () => rules.draw], ["Clean sheet", (p) => rules.clean[p]], ["Goal", (p) => rules.goal[p]],
    ["Green card", () => rules.card.green], ["Yellow card", () => rules.card.yellow], ["Red card", () => rules.card.red]];
  return (
    <details className="mr-lg fa-rules" open={open}>
      <summary>How the points work</summary>
      <table>
        <thead><tr><th scope="col"><span className="sr-only">What</span></th>{Object.keys(WORDS).map((p) => <th key={p} scope="col">{p}</th>)}</tr></thead>
        <tbody>{rows.map(([what, worth]) => <tr key={what}><th scope="row">{what}</th>{Object.keys(WORDS).map((p) => <td key={p}>{worth(p) ? signed(worth(p)) : "–"}</td>)}</tr>)}</tbody>
      </table>
      <ul>
        <li>Your captain&apos;s points count double.</li>
        <li>KHU does not say who played, so every player of a club gets the points of its result. A goal or a card counts when KHU&apos;s match sheet or one of our agents names the player.</li>
        <li>Your team is fixed when the first game of a week starts. For each week you can take {many(rules.changes, "new player")}.</li>
        <li>A game that was awarded, not played, gives no points.</li>
        <li>For fun only, never for money.</li>
      </ul>
    </details>
  );
}

/** The list for one place on the pitch: who fits, then who is too dear, then who is of a club that has its players already. */
function Picker({ all, at, onPick, onClose }) {
  const { game, by, team, most, change } = all, { rules, clubs } = game;
  const [club, setClub] = useState(-1);
  const { role, code } = spots(team.shape)[at], now = by[team.places[at]], begun = Boolean(game.locked);
  const games = useMemo(() => (game.next?.games || []).flat().reduce((sum, x) => (Number.isInteger(x) ? { ...sum, [x]: (sum[x] || 0) + 1 } : sum), {}), [game]);
  const free = game.players.filter((p) => p.pos === code && !p.out && !team.places.includes(p.n));
  const row = (p) => ({
    ...p, words: `${p.name} ${clubs[p.club].name}`, why: hindrance(p, team, at, by, rules, most), sub: `${clubs[p.club].name}${game.next ? `, ${games[p.club] ? many(games[p.club], "game") : "no game"}` : ""}`, crest: clubs[p.club].logo || "",
    value: money(p.price), more: begun ? `${signed(p.points)} pts` : p.last == null ? "" : `${signed(p.last)} pts in ${game.season - 1}`,
  });
  const rows = free.filter((p) => club < 0 || p.club === club).map(row);
  const groups = [["You can choose", ""], ["Too dear for the money left", "dear"], [`${rules.club} of the club are in your team`, "club"]].map(([name, why]) => [name, rows.filter((p) => p.why === why).map((p) => ({ ...p, off: Boolean(why) }))]);
  const some = [...new Set(free.map((p) => p.club))].sort((a, b) => a - b);
  return (
    <PlayerSheet title={role} listed groups={groups.filter(([, list]) => list.length)} none={`Nobody else plays as ${NEXT[code]} here.`} onPick={onPick} onClose={onClose}>
      {now && (
        <div className="el-now">
          <TeamLogo src={clubs[now.club].logo} name={clubs[now.club].name} className="fa-crest" />
          <b>{now.name}</b>
          <button type="button" className={now.n === team.captain ? "on" : ""} aria-pressed={now.n === team.captain} onClick={() => { change({ ...team, captain: now.n }); onClose(); }}>Captain</button>
          <button type="button" onClick={() => onPick(null)}>Take out</button>
        </div>
      )}
      <p className="fa-money">{money(most - costOf(idsOf(team), by) + (now?.price || 0))} for this place{game.next ? `. Next games: ${range(game.next.days)}` : ""}</p>
      <div className="fa-clubs" role="group" aria-label="Club">
        <button type="button" className={club < 0 ? "on" : ""} aria-pressed={club < 0} onClick={() => setClub(-1)}>All</button>
        {some.map((i) => <button key={i} type="button" className={club === i ? "on" : ""} aria-pressed={club === i} aria-label={clubs[i].name} onClick={() => setClub(i)}><TeamLogo src={clubs[i].logo} name={clubs[i].name} className="fa-crest" /></button>)}
      </div>
    </PlayerSheet>
  );
}

function Team({ all, onShow }) {
  const { game, me, team, by, most, problem, state, change } = all, { rules } = game;
  const [at, setAt] = useState(null), [undo, setUndo] = useState(null), [told, setTold] = useState(""), [card, setCard] = useState(false);
  const ns = idsOf(team), full = ns.length === 11, saved = same(team, me.team), free = me.base && freeChanges(me.base, by, rules);
  const act = (next, back = null, text = "") => { change(next); setUndo(back); setTold(text); };
  const pick = (p) => { act(put(team, at, p ? p.n : 0, by)); setAt(null); };
  const shape = (s) => {
    const { team: next, out } = reshape(team, s, by);
    act(next, out.length ? team : null, out.length ? `No room in ${s} for ${out.map((n) => by[n].name).join(" and ")}.` : "");
  };
  const fillUp = () => {
    const next = fill(team, game.players, by, rules, most);
    if (next) act(next, team); else setTold("There is not enough money left for that. Take somebody out first.");
  };
  const when = game.next ? `You can change it until ${dayText(game.next.days[0], { weekday: "short", day: "numeric", month: "short" })}, ${new Date(game.next.closes * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: "Africa/Nairobi" })}.`
    : game.locked ? "It counts from the next week with games." : `Points start with the first game of the ${game.season} league.`;
  const line = state === "wait" ? "Saving..." : state === "off" ? "Not saved yet: no connection. It goes out by itself." : state || (problem ? `${problem}${me.team && !saved ? " Until then the team you saved counts." : ""}` : saved ? `Saved. ${when}` : "");
  const cards = useMemo(() => (card ? [elevenCard({
    team: { shape: team.shape, places: team.places.map((n) => ({ id: String(n), name: by[n].name, crest: game.clubs[by[n].club].logo })), bench: [], captain: String(team.captain) }, title: "My fantasy team", name: "Fantasy hockey",
    about: `${game.league}, ${game.season}`, crest: khuCrestUrl(), picture: (p) => (p.crest ? [fullLogoUrl(p.crest), teamLogoUrl(p.crest)] : ""),
  })] : []), [card]); // eslint-disable-line react-hooks/exhaustive-deps
  if (card) {
    return (
      <>
        <button className="back-btn" onClick={() => setCard(false)}>← My team</button>
        <PictureSet cards={cards} file="fantasy-hockey" text="My fantasy hockey team" link={["Pick yours", buildHash({ overlay: { type: "fantasy", league: game.short } })]} />
      </>
    );
  }
  return (
    <>
      {!ns.length && <p className="ch-lead">Pick eleven players of the {game.league}. They score points for you in the real games.</p>}
      <div className="st-kinds el-shapes" role="group" aria-label="Formation">
        {SHAPES.map((s) => <button key={s} type="button" className={team.shape === s ? "on" : ""} aria-pressed={team.shape === s} onClick={() => shape(s)}>{s}</button>)}
      </div>
      <div className="fa-board">
        <dl className="fa-bar">
          <div><dt>Money left</dt><dd>{money(Math.max(0, most - costOf(ns, by)))}</dd></div>
          <div><dt>Players</dt><dd>{ns.length} of 11</dd></div>
          {me.base && <div><dt>New players</dt><dd>{fresh(team, me.base)} of {free}</dd></div>}
        </dl>
        <FantasyPitch team={team} by={by} clubs={game.clubs} under={(p) => money(p.price)} say={(p) => `${money(p.price)}. Change`} onTap={setAt} />
      </div>
      <p className={`fa-line${problem && full ? " fa-wrong" : ""}`} role="status">{[told, line].filter(Boolean).join(" ")}</p>
      {!full ? <button type="button" className="btn-main pd-wide" onClick={() => setAt(team.places.indexOf(0))}>Choose {NEXT[spots(team.shape)[team.places.indexOf(0)].code]}</button>
        : saved && !me.groups.length && <button type="button" className="btn-main pd-wide" onClick={() => onShow({ view: "groups" })}>Play against your friends</button>}
      {!full && <button type="button" className="btn-quiet pd-wide" onClick={fillUp}>Fill it up for me</button>}
      {undo ? <button type="button" className="btn-quiet pd-wide" onClick={() => act(undo)}>Undo</button>
        : me.team && !saved && state !== "wait" && <button type="button" className="btn-quiet pd-wide" onClick={() => act(teamOf(me.team, by))}>Back to the team I saved</button>}
      {full && saved && <button type="button" className="btn-quiet pd-wide" onClick={() => { setCard(true); window.scrollTo(0, 0); }}>Share my team</button>}
      <Rules rules={rules} />
      {at !== null && <Picker all={all} at={at} onPick={pick} onClose={() => setAt(null)} />}
    </>
  );
}

function Points({ all, onForgotten, onOpenPlayer }) {
  const { me, game, by } = all;
  const [i, setI] = useState(0), [who, setWho] = useState(null);
  if (!me.team) return <><EmptyState title="No points yet" message="Pick your team first. Your points show here when the games are over." />{playerNumber() && <MyPhone game="fantasy" onForgotten={onForgotten} />}</>;
  const w = me.weeks[Math.min(i, me.weeks.length - 1)], points = Object.fromEntries(w?.players || []), team = w && played({ players: w.players.map(([n]) => n), captain: w.captain }, by);
  const worth = (p) => points[p.n] * (p.n === w.captain ? 2 : 1);
  return (
    <>
      <div className="mh pd-sum">
        {[["week", "This week"], ["season", `Season ${game.season}`]].map(([k, label]) => (
          <div key={k}>
            <small>{label}</small>
            <b>{me[k].points}</b>
            <span>{me[k].points === 1 ? "point" : "points"}</span>
            {me[k].games > 0 && me[k].of > 1 && <span>{ordinal(me[k].place)} of {me[k].of} fans</span>}
          </div>
        ))}
      </div>
      {w ? (
        <>
          <div className="fa-week">
            <button type="button" aria-label="The week before" disabled={i >= me.weeks.length - 1} onClick={() => setI(i + 1)}>‹</button>
            <h3>{range(w.days)}<small>{many(w.points, "point")}</small></h3>
            <button type="button" aria-label="The week after" disabled={i <= 0} onClick={() => setI(i - 1)}>›</button>
          </div>
          <div className="fa-board"><FantasyPitch team={team} by={by} clubs={game.clubs} under={(p) => signed(worth(p))} say={(p) => `${many(worth(p), "point")}. Why?`} onTap={(k) => setWho(by[team.places[k]] || null)} /></div>
          <p className="fa-line">Tap a player to see where the points come from.</p>
        </>
      ) : <p className="pd-note">{game.locked ? "Your team counts from the next week with games." : `Points start with the first game of the ${game.season} league.`}</p>}
      <Rules rules={game.rules} open={!w} />
      <MyPhone game="fantasy" onForgotten={onForgotten} />
      {who && <PlayerPoints player={who} league={game.short} club={game.clubs[who.club].name} onOpenPlayer={onOpenPlayer} onClose={() => setWho(null)} />}
    </>
  );
}

/** The leagues whose game is open, to switch between; nothing while only one is. */
function Leagues({ league, onPick }) {
  const [open, setOpen] = useState([]);
  useEffect(() => {
    let alive = true;
    getFantasyLeagues().then((d) => { if (alive) setOpen(d.leagues.filter((x) => x.open || x.short === league).map((x) => x.short)); }).catch(() => {});
    return () => { alive = false; };
  }, [league]);
  if (open.length < 2) return null;
  return <Kinds list={open.map((k) => [k, LEAGUE_WORDS[k] || k])} value={league} onPick={onPick} label="League" />;
}

function Views({ league, view, onShow, onForgotten, onOpenPlayer }) {
  const all = useFantasy(league), { game, me, team, failed } = all;
  if (!game) return failed ? <ErrorState title="Could not load the game" message="Check your internet connection and try again." /> : <LoadingState message="Loading the game..." />;
  if (!game.open) {
    return (
      <>
        <EmptyState title="Opens soon" message={`Pick eleven players of the ${game.league} for ${money(game.rules.budget)}, and they score points for you in the real games of ${game.season}.`} />
        <Rules rules={game.rules} open />
      </>
    );
  }
  return (
    <>
      <Pages list={VIEWS} value={view} onPick={(k) => { if (k !== "team") all.load(); onShow({ view: k }); }} label="Fantasy hockey" />
      {view === "groups" ? <Groups me={me} game="fantasy" onShow={onShow} />
        : me?.off && (view === "points" || !team) ? <ErrorState title="Could not load your team" message="Check your internet connection and try again." />
          : !me || (view === "team" && !team) ? <LoadingState message="Loading your team..." />
            : view === "points" ? <Points all={all} onForgotten={onForgotten} onOpenPlayer={onOpenPlayer} /> : <Team all={all} onShow={onShow} />}
    </>
  );
}

/** view: "team", "points" or "groups"; league: whose game (PLM, the men's Premier League, when none); code: a group's page
 * instead; me: the number out of a personal link; onShow({view} or {code} or {league}): another of these pages. */
export default function Fantasy({ view = "team", league = FANTASY_LEAGUE, code = "", me = "", onShow, onOpenPlayer, onBack }) {
  const [round, setRound] = useState(0); // another player: everything is read again
  const show = (p) => onShow(league === FANTASY_LEAGUE || p.league ? p : { league, ...p }); // the pages of the same league, unless another is picked
  if (code) return <Group key={code} code={code} game="fantasy" league={league} onBack={() => show({ view: "groups" })} />;
  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <div className="sec-head"><h2 className="sec-title">Fantasy hockey</h2></div>
      {!me && <Leagues league={league} onPick={(k) => show({ league: k, view })} />}
      {me ? <Moved number={me} onDone={() => { setRound((n) => n + 1); show({ view: "team" }); }} />
        : <Views key={`${round} ${league}`} league={league} view={view} onShow={show} onOpenPlayer={onOpenPlayer} onForgotten={() => { becomePlayer(""); setRound((n) => n + 1); }} />}
    </div>
  );
}
