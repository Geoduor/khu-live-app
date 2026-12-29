import { kickoff } from "../utils/khuDate";
import { SKY_ICONS } from "./Icons";

const Source = ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}</a>;

/** The weather at the ground when a game starts (backend: weather.py). MET Norway's licence asks for its name, and for a link to it. */
export default function MatchWeather({ weather, date }) {
  if (!weather) return null;
  const Icon = SKY_ICONS[weather.icon];
  return (
    <section className="mw" aria-label="Weather at the ground">
      {Icon && <Icon size={32} />}
      <div>
        <p><b>{[`${weather.temp}°`, weather.sky].filter(Boolean).join(", ")}</b> when it starts at {kickoff(date)}, wind {weather.wind} km/h</p>
        <small>Based on data from <Source href="https://www.met.no/en">MET Norway</Source>, <Source href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</Source></small>
      </div>
    </section>
  );
}
