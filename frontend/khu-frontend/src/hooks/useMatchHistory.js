import { useCallback, useEffect, useRef, useState } from "react";
import { getMatchHistory, peekMatchHistory } from "../api";

const PAGE = 40;

/**
 * Old matches from the archive, a page at a time. filters: {kind, season, league, team}. A new filter starts again
 * from the first page (with this phone's last copy, if any); a slow answer to an earlier filter is ignored.
 */
export function useMatchHistory({ kind = "results", season = "", league = "", team = "" }) {
  const kept = () => peekMatchHistory({ kind, season, league, team, limit: PAGE, offset: 0 });
  const [state, setState] = useState(() => ({ rows: kept()?.matches || [], total: kept()?.total || 0, loading: !kept(), failed: false }));
  const ticket = useRef(0);

  const load = useCallback((offset) => {
    const mine = ++ticket.current;
    setState((s) => ({ ...s, loading: true, failed: false }));
    getMatchHistory({ kind, season, league, team, limit: PAGE, offset })
      .then((d) => { if (mine === ticket.current) setState((s) => ({ rows: offset ? [...s.rows, ...d.matches] : d.matches, total: d.total, loading: false, failed: false })); })
      .catch(() => { if (mine === ticket.current) setState((s) => ({ ...s, loading: false, failed: true })); });
  }, [kind, season, league, team]);

  useEffect(() => {
    const copy = peekMatchHistory({ kind, season, league, team, limit: PAGE, offset: 0 });
    setState({ rows: copy?.matches || [], total: copy?.total || 0, loading: true, failed: false });
    load(0);
    return () => { ticket.current++; };
  }, [load, kind, season, league, team]);

  return { ...state, more: () => load(state.rows.length), retry: () => load(0) };
}
