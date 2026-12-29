import { useContext } from "react";
import { OpenPageContext } from "../utils/navContext";
import { buildHash } from "../utils/tabHash";
import AppLink from "./AppLink";
import { ChartIcon, TargetIcon, TeamIcon } from "./Icons";

/** The row that opens the page to pick an eleven (Eleven.jsx): from a club's players, or Kenya's (side: "women"). */
export function ElevenLink({ children, ...what }) {
  const openPage = useContext(OpenPageContext);
  return openPage ? (
    <button type="button" className="rv-open" onClick={() => openPage({ type: "eleven", ...what })}>
      <TeamIcon size={20} /><span>{children}</span><span className="rv-chev" aria-hidden="true">›</span>
    </button>
  ) : null;
}

/** The row that opens the score predictions (Predict.jsx). at: the game to show first: its page, or its id in a tournament. */
export function PredictLink({ at = "", children = "Predict the scores" }) {
  const openPage = useContext(OpenPageContext);
  const page = { type: "predict", view: "games", at };
  return openPage ? (
    <AppLink className="rv-open" href={buildHash({ overlay: page })} onOpen={() => openPage(page)}>
      <TargetIcon size={20} /><span>{children}</span><span className="rv-chev" aria-hidden="true">›</span>
    </AppLink>
  ) : null;
}

/** The row that opens a season in numbers (SeasonReview.jsx): a club's, or the league's without a club; season "": this one. */
export default function ReviewLink({ club = "", league, season = "", children }) {
  const openPage = useContext(OpenPageContext);
  return openPage && league ? (
    <button type="button" className="rv-open" onClick={() => openPage({ type: "review", club, league, season })}>
      <ChartIcon size={20} /><span>{children}</span><span className="rv-chev" aria-hidden="true">›</span>
    </button>
  ) : null;
}
