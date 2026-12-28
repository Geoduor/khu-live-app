import { createContext } from "react";

/** Opens the head-to-head page for two teams: ({ a, b, league }) => void. Null where it isn't offered. */
export const OpenVersusContext = createContext(null);

/** Following matches and players, and the alerts about them (App.jsx). Null where it isn't offered. */
export const FollowContext = createContext(null);
