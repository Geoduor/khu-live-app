import { useContext } from "react";
import { OpenPageContext } from "../utils/navContext";
import { ChartIcon } from "./Icons";

/** The row that opens a season in numbers (SeasonReview.jsx): a club's, or the league's without a club; season "": this one. */
export default function ReviewLink({ club = "", league, season = "", children }) {
  const openPage = useContext(OpenPageContext);
  return openPage && league ? (
    <button type="button" className="rv-open" onClick={() => openPage({ type: "review", club, league, season })}>
      <ChartIcon size={20} /><span>{children}</span><span className="rv-chev" aria-hidden="true">›</span>
    </button>
  ) : null;
}
