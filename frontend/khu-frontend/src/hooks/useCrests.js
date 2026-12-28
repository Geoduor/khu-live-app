import { useEffect, useMemo, useState } from "react";
import { getAllStandings, peekAllStandings } from "../api";

const plain = (name) => String(name || "").trim().toLowerCase();

/** The clubs' crests out of this season's tables (this phone's copy, or fetched once): name -> address, "" when unknown. */
export function useCrests() {
  const [tables, setTables] = useState(() => peekAllStandings());
  useEffect(() => {
    if (tables) return undefined;
    let alive = true;
    getAllStandings().then((d) => alive && setTables(d)).catch(() => {});
    return () => { alive = false; };
  }, [tables]);
  return useMemo(() => {
    const at = new Map();
    Object.values(tables?.standings || {}).forEach((b) => (b?.standings || []).forEach((r) => r.team_logo_url && at.set(plain(r.team), r.team_logo_url)));
    return (name) => at.get(plain(name)) || "";
  }, [tables]);
}
