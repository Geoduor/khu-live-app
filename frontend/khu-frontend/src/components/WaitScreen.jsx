/**
 * Shown when there are no scores to show yet: while the server isn't answering, when it can't be reached, and
 * inside the page itself before the app has loaded if the server couldn't draw the scores (docs/HOME_PAGE.md).
 * It always says what this is and links to the pages that still work, for people and for search engines.
 */
export const PAGES = [
  ["/leagues/", "League tables"],
  ["/results/", "Latest results"],
  ["/fixtures/", "Fixtures"],
  ["/tournaments/", "Tournaments"],
  ["/kenya/", "Kenya national teams"],
  ["/news/", "Weekend round-ups"],
  ["/teams/", "Teams"],
  ["/seasons/", "Past seasons"],
];

export default function WaitScreen({ error = "", quiet = false }) {
  return (
    <div className="App">
      <div className="flag-stripe">
        <div className="s1" /><div className="s2" /><div className="s3" /><div className="s4" />
      </div>
      <main className="wait">
        <img src="/icon-192.png" alt="KHU Live" width="64" height="64" className="wait-logo" />
        <h1 className="wait-h">Kenya hockey scores, fixtures and league tables</h1>
        {error ? (
          <div className="wait-status" role="alert">
            <p><b>Can’t connect right now</b>{error}</p>
            <button type="button" className="retry-btn" onClick={() => window.location.reload()}>Try again</button>
          </div>
        ) : !quiet && (
          <div className="wait-status" role="status">
            <span className="spinner" aria-hidden="true" />
            <p><b>Getting the latest scores…</b>This is taking longer than usual. No need to refresh.</p>
          </div>
        )}
        <nav className="wait-links" aria-label="KHU Live pages">
          {PAGES.map(([href, label]) => <a key={href} href={href}>{label}</a>)}
        </nav>
        <p className="wait-note">
          Results, fixtures and tables for the Premier League, Super League and National League, men and women.
          KHU Live is a free fan app. It is unofficial and not run by the Kenya Hockey Union.
        </p>
      </main>
    </div>
  );
}
