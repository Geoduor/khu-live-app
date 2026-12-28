import { useEffect, useState } from "react";
import { getKenyaUmpires, peekKenyaUmpires } from "../api";
import { dayText } from "../utils/days";
import { KENYA } from "../utils/kenya";
import ErrorState from "./ErrorState";
import Flag from "./Flag";
import { Card, plural } from "./KenyaParts";
import LoadingState from "./LoadingState";

const MONTH = { month: "long", year: "numeric" };
const what = (p) => (p.panel ? `Umpire on FIH's ${p.panel}` : p.umpire ? "Umpire" : "Official");

/** One umpire or official: how many games, and every tournament they worked at. */
function Person({ p, onBack }) {
  const facts = [[p.caps, "Internationals"], [p.umpired > p.caps && p.umpired - p.caps, "Other games"], [p.judge, "As a judge"], [p.officer, "Tech. officer"], [p.events.length, p.events.length === 1 ? "Tournament" : "Tournaments"]].filter(([n]) => n);
  return (
    <>
      <button className="back-btn" onClick={onBack}>← Back</button>
      <header className="tn-hero">
        <div className="tn-status tn-status-completed">{what(p)}</div>
        <h2 className="tn-name ke-name"><Flag name={KENYA} />{p.name}</h2>
        <dl className="tn-facts ku-facts">{facts.map(([n, label]) => <div key={label}><dt>{label}</dt><dd>{n}</dd></div>)}</dl>
      </header>
      <Card title="Tournaments" rows={p.events.map((e) => ({ key: `${e.name}|${e.place}`, title: e.name, sub: <>{e.place}, {dayText(e.start, MONTH)}<br />{e.did}</> }))}
        note={p.umpire ? `Internationals are games between two senior teams, as FIH counts them.${p.umpired > p.caps ? " The other games are of younger teams or in Hockey5s." : ""}${p.video ? ` Also the video umpire of ${plural(p.video, "game")}.` : ""}` : undefined} />
    </>
  );
}

/** Kenya's umpires and officials at international tournaments (backend: officials.py). id: opens one of them. */
export default function KenyaUmpires({ id, onPerson, onBack }) {
  const [data, setData] = useState(() => peekKenyaUmpires());
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    getKenyaUmpires().then((d) => alive && setData(d)).catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, []);
  const people = data?.people;
  const one = id && people?.find((p) => String(p.id) === String(id));
  if (one) return <Person p={one} onBack={onBack} />;
  const row = (value, note) => (p) => ({ key: p.id, title: p.name, sub: p.panel ? `${p.panel}, since ${p.since}` : `Last at the ${p.events[0].name}`, value: value(p), note: note(p), onOpen: () => onPerson(String(p.id)) });
  const games = row((p) => p.caps || p.umpired, (p) => (p.caps ? (p.caps === 1 ? "international" : "internationals") : `${p.umpired === 1 ? "game" : "games"}, juniors or 5s`));
  const listed = people?.filter((p) => p.panel) || [], others = people?.filter((p) => p.umpire && !p.panel) || [], officials = people?.filter((p) => !p.umpire) || [];
  return (
    <>
      <button className="back-btn" onClick={onBack}>← Back</button>
      {!people ? (failed ? <ErrorState title="Could not load the umpires" message="Check your internet connection and try again." /> : <LoadingState message="Loading the umpires..." />) : (
        <>
          <header className="tn-hero">
            <div className="tn-status tn-status-completed">Kenya at international tournaments</div>
            <h2 className="tn-name ke-name"><Flag name={KENYA} />Umpires abroad</h2>
            <dl className="tn-facts">
              <div><dt>On FIH&apos;s list</dt><dd>{listed.length}</dd></div>
              <div><dt>Umpires and officials</dt><dd>{people.length}</dd></div>
              <div><dt>Tournaments</dt><dd>{new Set(people.flatMap((p) => p.events.map((e) => e.name))).size}</dd></div>
            </dl>
          </header>
          <Card title="On FIH's list of umpires" rows={listed.map(games)} note={`FIH's list of active umpires of ${dayText(data.panel, { day: "numeric", ...MONTH })}. An international is a game between two senior teams.`} />
          <Card title="Other umpires" rows={others.map(games)} />
          <Card title="Judges, managers and other officials" rows={officials.map(row((p) => p.events.length, (p) => (p.events.length === 1 ? "tournament" : "tournaments")))} />
          <p className="tn-key ke-source">From <a href={data.source} target="_blank" rel="noopener noreferrer">FIH, the world hockey federation</a>. It has African tournaments since 2013. Tap a name for the tournaments.</p>
        </>
      )}
    </>
  );
}
