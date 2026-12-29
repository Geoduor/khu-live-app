import { useContext } from "react";
import { OpenPageContext } from "../utils/navContext";
import { ChartIcon } from "./Icons";

/** The row that opens What if? (WhatIf.jsx) from a league's table, from its first game until none are left. */
export default function WhatIfLink({ league, rows }) {
  const openPage = useContext(OpenPageContext), clubs = rows.length;
  const played = rows.map((r) => Number(r.played));
  return openPage && clubs > 2 && Math.max(...played) > 0 && Math.min(...played) < 2 * (clubs - 1) ? (
    <button type="button" className="rv-open" onClick={() => openPage({ type: "whatif", league })}>
      <ChartIcon size={20} /><span>What if? Pick the results that are left</span><span className="rv-chev" aria-hidden="true">›</span>
    </button>
  ) : null;
}
