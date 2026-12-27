import React, { useState, useEffect } from "react";
import { getAllTeamsFlat, peekAllTeamsFlat } from "../api";

/**
 * OnboardingPicker — "Which teams do you follow?"
 *
 * Opens when someone taps "Follow your club" on the home screen. It used to cover the screen on a first
 * visit; it no longer opens by itself, so a new visitor sees the scores first (see App.jsx).
 * Closes with "Not now", the Escape key, or a tap outside the card.
 */
export default function OnboardingPicker({ onComplete }) {
  const [teams, setTeams] = useState(() => peekAllTeamsFlat()?.teams || []);
  const [selected, setSelected] = useState([]); // array of team_url
  const [loading, setLoading] = useState(() => teams.length === 0);
  const [failed, setFailed] = useState(false);
  const [search, setSearch] = useState("");

  useEffect(() => {
    getAllTeamsFlat()
      .then((data) => setTeams(data.teams || []))
      .catch(() => setFailed(true))
      .finally(() => setLoading(false));
  }, []);
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onComplete([]); };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [onComplete]);

  const toggle = (team) => {
    const key = team.team_url || team.name;
    setSelected((prev) => (prev.includes(key) ? prev.filter((k) => k !== key) : [...prev, key]));
  };

  const filtered = teams.filter((t) => t.name.toLowerCase().includes(search.toLowerCase()));

  const handleContinue = () => {
    // Pass full {team_url, team_name} pairs up, not just keys, so the
    // parent can seed useFavorites with proper display names too.
    const chosen = teams
      .filter((t) => selected.includes(t.team_url || t.name))
      .map((t) => ({ team_url: t.team_url || t.name, team_name: t.name }));
    onComplete(chosen);
  };

  return (
    <div className="onboarding-overlay" onClick={(e) => { if (e.target === e.currentTarget) onComplete([]); }}>
      <div className="onboarding-card" role="dialog" aria-modal="true" aria-label="Which teams do you follow?">
        <div className="onboarding-header">
          <img src="/khu-crest-small.png" alt="KHU" className="onboarding-logo-img" />
          <div className="onboarding-title">Which teams do you follow?</div>
          <div className="onboarding-sub">
            Pick your favorites — we'll show their matches first and can alert you only about them.
          </div>
        </div>

        {loading ? (
          <div style={{ textAlign: "center", padding: "30px 0", color: "var(--muted)" }}>Loading teams...</div>
        ) : (
          <>
            <input
              className="onboarding-search"
              placeholder="Search teams..."
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
            <div className="onboarding-team-list">
              {filtered.map((t) => {
                const key = t.team_url || t.name;
                return (
                  <div
                    key={key}
                    className={`onboarding-team-row ${selected.includes(key) ? "selected" : ""}`}
                    onClick={() => toggle(t)}
                  >
                    <div>
                      <div className="onboarding-team-name">{t.name}</div>
                      <div className="onboarding-team-league">{t.league}</div>
                    </div>
                    <div className="onboarding-checkbox">{selected.includes(key) ? "✓" : ""}</div>
                  </div>
                );
              })}
              {filtered.length === 0 && (
                <div style={{ textAlign: "center", padding: "20px", color: "var(--muted)", fontSize: "var(--fs-sm)" }}>
                  {teams.length ? `No teams match "${search}"` : failed ? "Couldn't load the teams. Check your connection and try again." : "No teams yet."}
                </div>
              )}
            </div>
          </>
        )}

        <div className="onboarding-actions">
          <button className="onboarding-skip" onClick={() => onComplete([])}>
            Not now
          </button>
          <button
            className="onboarding-continue"
            onClick={handleContinue}
            disabled={selected.length === 0}
          >
            {selected.length > 0 ? `Follow ${selected.length} team${selected.length > 1 ? "s" : ""}` : "Select a team"}
          </button>
        </div>
      </div>
    </div>
  );
}
