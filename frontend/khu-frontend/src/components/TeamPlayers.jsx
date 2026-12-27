import EmptyState from "./EmptyState";
import { PlayerAvatar } from "./PlayerProfile";

/** "Last listed in 2025 · now at Sikh Union Nairobi". KHU's lists are not complete, so never "left". */
const lastSeen = (p) => [p.season && `Last listed in ${p.season}`, p.now_at && `now at ${p.now_at}`].filter(Boolean).join(" · ") || "Earlier season";

/** A club's players: this season's as cards, then those KHU listed for it before. A tap opens the player's page. */
export default function TeamPlayers({ now, before = [], onOpenPlayer }) {
  if (!now.length && !before.length) {
    return <EmptyState title="No players listed yet" message="They appear here once KHU publishes this club's list." />;
  }
  return (
    <>
      <div className="tp-squad">
        {now.map((p) => (
          <button key={p.player_id} type="button" className="tp-player" onClick={() => onOpenPlayer && onOpenPlayer(p.player_id)} disabled={!onOpenPlayer}>
            <PlayerAvatar id={p.player_id} name={p.player_name} hasPhoto={p.has_photo} size={52} />
            <span className="tp-player-name">
              {p.player_name}
              {p.captain && <span className="pl-captain" title="Captain">C</span>}
            </span>
            <span className="tp-player-sub">{[p.jersey != null ? `#${p.jersey}` : "", p.position].filter(Boolean).join(" · ") || "Player"}</span>
            {p.from && <span className="tp-player-from">New, from {p.from}</span>}
            {p.goals > 0 && <span className="tp-player-goals">{p.goals} {p.goals === 1 ? "goal" : "goals"}</span>}
          </button>
        ))}
      </div>
      {before.length > 0 && (
        <details className="tp-before" open={!now.length}>
          <summary>Players of earlier seasons ({before.length})</summary>
          <div className="tp-list">
            {before.map((p) => (
              <button key={p.player_id} type="button" className="tp-was" onClick={() => onOpenPlayer && onOpenPlayer(p.player_id)} disabled={!onOpenPlayer}>
                <b>{p.player_name}</b>
                <span>{lastSeen(p)}</span>
              </button>
            ))}
          </div>
        </details>
      )}
      <p className="tp-note">From the player lists on KHU&apos;s website. For some clubs KHU names only those who scored or got a card.</p>
    </>
  );
}
