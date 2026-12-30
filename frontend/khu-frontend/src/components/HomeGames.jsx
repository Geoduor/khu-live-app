import { useContext } from "react";
import { OpenPageContext } from "../utils/navContext";
import { spots } from "../utils/eleven";
import { buildHash } from "../utils/tabHash";
import AppLink from "./AppLink";

/** Eleven dots on a pitch that is played from left to right. */
const PITCH = (
  <svg viewBox="0 0 160 80" aria-hidden="true">
    <path d="M4 4H156V76H4zM80 4V76M4 18A22 22 0 0 1 26 40A22 22 0 0 1 4 62M156 18A22 22 0 0 0 134 40A22 22 0 0 0 156 62" />
    {spots("4-3-3").map((s, i) => <circle key={i} cx={16 + (0.875 - s.y) * 168} cy={8 + s.x * 64} r="5" className={i ? "" : "on"} />)}
  </svg>
);

/** Home: the two games a fan can play for points, side by side: fantasy hockey (Fantasy.jsx) and score predictions (Predict.jsx). */
export default function HomeGames() {
  const openPage = useContext(OpenPageContext);
  if (!openPage) return null;
  const games = [
    [{ type: "fantasy", view: "team" }, "Fantasy hockey", "Pick eleven Premier League players. They score for you.", PITCH],
    [{ type: "predict", view: "games" }, "Predictions", "Say how the next games end, before they start.", <><i>2</i><i>1</i></>],
  ];
  return (
    <section className="hm-block" aria-label="All fun and games">
      <div className="hm-shead"><h2 className="hm-h">All fun and games<small>For points, against your friends</small></h2></div>
      <div className="hm-games">
        {games.map(([page, name, about, picture]) => (
          <AppLink key={name} className="hm-play" href={buildHash({ overlay: page })} onOpen={() => openPage(page)}>
            <span className="hm-play-pic" aria-hidden="true">{picture}</span>
            <b>{name}</b>
            <span className="hm-sub">{about}</span>
            <span className="hm-tfoot"><span className="hm-go">Play</span></span>
          </AppLink>
        ))}
      </div>
    </section>
  );
}
