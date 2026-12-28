import { inDays, todayKey, weekdayRange } from "../utils/days";
import { ordinal } from "../utils/ordinal";

const WORD = { through: "Qualified", next: "Through to the next step", out: "Not reached", done: "Over", off: "" };

/** "In 25 days", "On now", "Qualified" … for one step. */
function stateOf(s, reached, today) {
  if (s.goal) return reached ? "Kenya will be there" : "";
  if (s.state !== "open") return s.pos ? `${WORD[s.state]}: Kenya finished ${ordinal(s.pos)}` : WORD[s.state];
  const when = s.start > today ? inDays(s.start, today) : "on now";
  return when.charAt(0).toUpperCase() + when.slice(1);
}

/** What Kenya must win to reach the Olympic Games or the Junior World Cup, step by step (backend: kenya_road.py). */
export default function KenyaRoad({ road }) {
  if (!road?.steps?.length) return null;
  const today = todayKey(), now = road.steps.find((s) => s.state === "open" && !s.goal);
  return (
    <section className="mr-lg st-card" aria-label={road.title}>
      <div className="mr-lgh st-head"><b>{road.title}</b></div>
      <ol className="rd">
        {road.steps.map((s) => {
          const state = stateOf(s, road.reached, today);
          return (
            <li key={s.name} className={`rd-step rd-${s.state}${s === now ? " rd-now" : ""}${s.goal ? " rd-goal" : ""}`}>
              <b>{s.name}</b>
              <small>{s.start ? weekdayRange({ start_date: s.start, end_date: s.end }) : s.when}, {s.place}</small>
              {state && (s === now || s.state !== "open" || s.goal) && <span className="rd-state">{state}</span>}
              <p>{s.text}</p>
            </li>
          );
        })}
      </ol>
      <p className="ke-note ke-source">The rules are FIH&apos;s. <a href={road.source} target="_blank" rel="noopener noreferrer">Read them at FIH</a>.</p>
    </section>
  );
}
