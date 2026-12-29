import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, within, waitFor } from "@testing-library/react";
import { useState } from "react";

vi.mock("../api", () => ({
  apiLink: (p) => `https://api.test${p}`, teamLogoUrl: (u) => u, playerPhotoUrl: (id) => id, peekAllStandings: () => null,
  getAllStandings: () => Promise.resolve({ standings: { a: { short: "PLW", league: "Premier League Women", standings: [{ team: "Kisumu Queens", team_url: "" }] } } }),
}));
import { FollowContext } from "../utils/navContext";
import FollowingView from "./FollowingView";
import MatchActions from "./MatchActions";
import TopicSwitch from "./TopicSwitch";

const M = "https://www.kenyahockeyunion.org/joomsport_match/a-b/";
const alerts = (o) => ({ supported: true, permission: "default", on: false, busy: false, turnOn: vi.fn(() => Promise.resolve(true)), turnOff: vi.fn(), ...o });
const device = (ua) => vi.spyOn(window.navigator, "userAgent", "get").mockReturnValue(ua);
afterEach(() => vi.restoreAllMocks());

describe("the page behind the bell", () => {
  let last;
  const Page = ({ start = {}, teams = [], ...props }) => {
    const [f, setF] = useState({ players: {}, matches: {}, nations: {}, news: {}, off: {}, teams: Object.fromEntries(teams.map((t) => [t, t])), only: false, ...start });
    last = f;
    const follow = { ...f, alerts: start.alerts || alerts(), hearAll: start.hearAll, open: () => {},
      tellKind: (kind, on) => setF((p) => { const n = { ...p.off }; if (on) delete n[kind]; else n[kind] = true; return { ...p, off: n }; }),
      tellNews: (topic, on) => setF((p) => ({ ...p, news: on ? { ...p.news, [topic]: true } : {} })),
      toggle: (kind, key, info) => setF((p) => { const n = { ...p[kind] }; if (key in n) delete n[key]; else n[key] = info; return { ...p, [kind]: n }; }) };
    return <FollowContext.Provider value={follow}><FollowingView teams={Object.entries(f.teams).map(([team_url, team_name]) => ({ team_url, team_name }))} onBack={() => {}} {...props} /></FollowContext.Provider>;
  };
  const region = (name) => within(screen.getByRole("region", { name }));

  it("lists clubs, players and matches; each opens, and a star tapped by mistake can be tapped again", async () => {
    const openTeam = vi.fn(), openPlayer = vi.fn(), openMatch = vi.fn();
    render(<Page teams={["Kisumu Queens"]} start={{ players: { a1: { name: "Festus Onyango", team: "Butali Warriors" } }, matches: { [M]: { home: "A", away: "B", date: "16-01-2099 14:00", league: "SLM" } } }}
      onOpenTeam={openTeam} onOpenPlayer={openPlayer} onOpenMatch={openMatch} />);
    expect(await screen.findByText("Premier League Women")).toBeInTheDocument();
    fireEvent.click(screen.getByText("Kisumu Queens")); fireEvent.click(screen.getByText("Festus Onyango")); fireEvent.click(screen.getByText("A v B"));
    expect([openTeam.mock.calls, openPlayer.mock.calls, openMatch.mock.calls]).toEqual([[["Kisumu Queens", "Kisumu Queens", "PLW"]], [["a1"]], [[M]]]);
    expect(region("Matches").getByRole("listitem")).toHaveTextContent("Fri 16 Jan 2099, 14:00, Super Men");
    fireEvent.click(screen.getByRole("button", { name: "Stop following Festus Onyango" }));
    expect(last.players).toEqual({});
    fireEvent.click(screen.getByRole("button", { name: "Follow Festus Onyango" })); // still on the page
    expect(last.players).toEqual({ a1: { name: "Festus Onyango", team: "Butali Warriors" } });
  });
  it("Kenya's teams are always there to follow, or to open", () => {
    const openKenya = vi.fn();
    render(<Page start={{ alerts: alerts({ on: true }) }} onOpenKenya={openKenya} />);
    expect(screen.getByText(/You follow nothing yet/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Follow Kenya" }));
    expect(last.nations).toEqual({ Kenya: "Kenya" });
    expect(screen.queryByText(/You follow nothing/)).toBeNull();
    fireEvent.click(region("National teams").getByText("Kenya"));
    expect(openKenya).toHaveBeenCalled();
  });
  it("news alerts: each topic has its switch, which turns the phone's alerts on when they are off", async () => {
    const off = alerts({ turnOn: vi.fn(() => Promise.resolve(false)) });
    const { unmount } = render(<Page start={{ alerts: off }} />);
    expect(region("News alerts").getAllByRole("switch").map((b) => b.getAttribute("aria-label"))).toEqual(["Weekend round-up", "News from KHU", "New highlights", "Players at new clubs", "Games to predict"]);
    fireEvent.click(screen.getByRole("switch", { name: "Weekend round-up" }));
    expect(await screen.findByText(/^Alerts could not be turned on/)).toBeInTheDocument();
    expect(last.news).toEqual({});
    unmount();
    const on = alerts({ on: true });
    render(<Page start={{ alerts: on }} />);
    fireEvent.click(screen.getByRole("switch", { name: "New highlights" }));
    expect(screen.getByRole("switch", { name: "New highlights" })).toBeChecked();
    expect([last.news, on.turnOn.mock.calls.length]).toEqual([{ videos: true }, 0]);
    fireEvent.click(screen.getByRole("switch", { name: "New highlights" }));
    expect(last.news).toEqual({});
  });
  it("alerts about games: one switch for each kind, all on at first and only there while the alerts are on", () => {
    const { unmount } = render(<Page teams={["Kisumu Queens"]} />);
    expect(screen.queryByRole("region", { name: "Game alerts" })).toBeNull();
    unmount();
    render(<Page teams={["Kisumu Queens"]} start={{ alerts: alerts({ on: true }) }} />);
    const all = region("Game alerts").getAllByRole("switch");
    expect(all.map((b) => [b.getAttribute("aria-label"), b.getAttribute("aria-checked")])).toEqual(["Starting soon", "Live now", "Goals", "Full time", "Your players' goals"].map((x) => [x, "true"]));
    fireEvent.click(all[2]);
    expect(all[2]).not.toBeChecked();
    expect(last.off).toEqual({ goal: true });
    expect(screen.queryByText(/you hear nothing about them/)).toBeNull();
    [0, 1, 3].forEach((i) => fireEvent.click(all[i]));
    expect(screen.getByText(/you hear nothing about them/)).toBeInTheDocument();
    fireEvent.click(all[2]);
    expect(last.off).toEqual({ kickoff: true, live: true, ft: true });
    expect(screen.queryByText(/you hear nothing about them/)).toBeNull();
  });
  it("nothing followed and the live alerts off: it does not promise any", () => {
    render(<Page start={{ alerts: alerts({ on: true }), off: { live: true } }} />);
    expect(screen.queryByText(/you hear when any match goes live/)).toBeNull();
    expect(screen.getByRole("button", { name: "Tell me when any match goes live" })).toBeInTheDocument();
  });
  it("on a phone that cannot get alerts the topics cannot be chosen, and a single one is not there at all", () => {
    render(<Page start={{ alerts: alerts({ permission: "denied" }) }} />);
    expect(screen.getByRole("switch", { name: "News from KHU" })).toBeDisabled();
    const follow = { news: {}, tellNews: () => {}, alerts: alerts({ supported: false }) };
    const { container } = render(<FollowContext.Provider value={follow}><TopicSwitch topic="khu" title="Alert me" alone /></FollowContext.Provider>);
    expect(container.innerHTML).toBe("");
  });
  it("turns alerts on and off, and says when that failed", async () => {
    const a = alerts({ turnOn: vi.fn(() => Promise.resolve(false)) });
    const { unmount } = render(<Page start={{ alerts: a }} />);
    fireEvent.click(screen.getByRole("switch", { name: "Alerts" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("could not be turned on");
    unmount();
    const on = alerts({ on: true });
    render(<Page teams={["Kisumu Queens"]} start={{ alerts: on }} />);
    expect(screen.getByRole("switch", { name: "Alerts" })).toBeChecked();
    fireEvent.click(screen.getByRole("switch", { name: "Alerts" }));
    expect(on.turnOff).toHaveBeenCalled();
  });
  it("explains what stands in the way: blocked, an iPhone's browser, another browser", () => {
    const { unmount } = render(<Page start={{ alerts: alerts({ permission: "denied" }) }} />);
    expect(screen.getByText(/Alerts are blocked/)).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Alerts" })).toBeDisabled();
    unmount();
    const other = render(<Page start={{ alerts: alerts({ supported: false }) }} />);
    expect(screen.getByText(/This browser cannot show alerts/)).toBeInTheDocument();
    other.unmount();
    device("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1");
    render(<Page start={{ alerts: alerts({ supported: false }) }} />);
    expect(screen.getByText(/tap Share, then Add to Home Screen/)).toBeInTheDocument();
  });
  it("with alerts on and nothing followed: every match, or none at all after following something", () => {
    const { unmount } = render(<Page start={{ alerts: alerts({ on: true }) }} />);
    expect(screen.getByText(/you hear when any match goes live/)).toBeInTheDocument();
    unmount();
    const hearAll = vi.fn();
    render(<Page start={{ alerts: alerts({ on: true }), only: true, hearAll }} />);
    fireEvent.click(screen.getByRole("button", { name: "Tell me when any match goes live" }));
    expect(hearAll).toHaveBeenCalled();
  });
});

describe("a match to come: alerts, calendar, directions", () => {
  const match = { match_url: M, home_team: "A", away_team: "B", date: "16-01-2099 14:00", league_short: "SLM",
    calendar: { google: "https://calendar.google.com/x", file: "/api/calendar.ics?match=1" }, ground: { place: "Sikh Union Club", sure: true, url: "https://www.google.com/maps/dir/x" } };
  let follow;
  beforeEach(() => { follow = { matches: {}, toggle: vi.fn(), open: vi.fn(), alerts: alerts() }; });
  const show = (m = match) => render(<FollowContext.Provider value={follow}><MatchActions match={m} /></FollowContext.Provider>);

  it("one tap follows the match and turns the alerts on", async () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Alert me" }));
    expect(follow.toggle).toHaveBeenCalledWith("matches", M, { home: "A", away: "B", date: "16-01-2099 14:00", league: "SLM" });
    expect(follow.alerts.turnOn).toHaveBeenCalled();
    await waitFor(() => expect(screen.getByRole("button", { name: "Alert me" })).toBeEnabled());
    expect(follow.open).not.toHaveBeenCalled();
  });
  it("where alerts cannot be turned on, the Following page says why", async () => {
    follow.alerts = alerts({ turnOn: () => Promise.resolve(false) });
    show();
    fireEvent.click(screen.getByRole("button", { name: "Alert me" }));
    await waitFor(() => expect(follow.open).toHaveBeenCalled());
  });
  it("has one main button, and none once the match is followed", () => {
    const { container, unmount } = show();
    const main = () => [...container.querySelectorAll(".ma-main:not(.on):not(.ma-later)")].map((x) => x.textContent);
    expect(main()).toEqual(["Alert me"]);
    unmount();
    follow.matches = { [M]: {} };
    const again = show().container;
    expect(again.querySelectorAll(".ma-main:not(.on):not(.ma-later)")).toHaveLength(0);
  });
  it("a second tap stops it and asks for nothing", () => {
    follow.matches = { [M]: {} };
    show();
    fireEvent.click(screen.getByRole("button", { name: "Following" }));
    expect(follow.toggle).toHaveBeenCalled();
    expect(follow.alerts.turnOn).not.toHaveBeenCalled();
  });
  it("Google Calendar on Android and computers, a calendar file on an iPhone", () => {
    const { unmount } = show();
    expect(screen.getByRole("link", { name: "Calendar" })).toHaveAttribute("href", "https://calendar.google.com/x");
    expect(screen.getByRole("link", { name: "Directions" })).toHaveAttribute("href", "https://www.google.com/maps/dir/x");
    unmount();
    device("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) Safari/604.1");
    show();
    expect(screen.getByRole("link", { name: "Calendar" })).toHaveAttribute("href", "https://api.test/api/calendar.ics?match=1");
  });
  it("a ground we are not sure of is a search on the map; without a ground or a date there is no button", () => {
    const { container, unmount } = show({ ...match, calendar: undefined, ground: { ...match.ground, sure: false } });
    expect([...container.querySelectorAll(".ma button, .ma a")].map((x) => x.textContent)).toEqual(["Alert me", "Find on map"]);
    unmount();
    follow = null;
    expect(show({ ...match, calendar: undefined, ground: null }).container.innerHTML).toBe("");
  });
});
