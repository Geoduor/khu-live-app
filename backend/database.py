"""
database.py — Persistent cache for KHU scraped data
Uses SQLite (or PostgreSQL when DATABASE_URL is set) so data survives backend restarts.
If a live scrape fails, we serve the last-known-good data
and tell the frontend how old it is (exactly how ESPN/SofaScore behave).
"""

import json
import logging
import hashlib
import secrets
import time
from datetime import datetime, timedelta
from pathlib import Path

import dbconn

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent / "khu_cache.db"


def get_connection():
    # PostgreSQL when DATABASE_URL is set (Supabase), otherwise the SQLite file.
    return dbconn.connect(DB_PATH)


def init_db():
    """Create tables if they don't exist yet. Safe to call every startup."""
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS standings_cache (
            league_key   TEXT PRIMARY KEY,
            data_json    TEXT NOT NULL,
            scraped_at   TEXT NOT NULL,
            success      INTEGER NOT NULL DEFAULT 1
        )
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS fixtures_results_cache (
            id           INTEGER PRIMARY KEY CHECK (id = 1),
            data_json    TEXT NOT NULL,
            scraped_at   TEXT NOT NULL,
            success      INTEGER NOT NULL DEFAULT 1
        )
    """)

    # ── PDF-sourced fixtures, stored SEPARATELY from the live-scrape cache. ──
    # This is the source of truth for "fixtures KHU published as PDF but
    # hasn't put on the live site yet." Every fixtures/results refresh
    # (scheduled every 15 min, or manual) re-merges this table's contents
    # into the fresh scrape output — so PDF fixtures survive indefinitely,
    # even through refresh cycles where the live site itself returns
    # nothing (e.g. during a genuine data gap on KHU's site).
    # Keyed by (league_short, home_team, away_team, date) via match_key so
    # re-uploading the same or an updated PDF just upserts, never duplicates.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS pdf_fixtures_store (
            match_key    TEXT PRIMARY KEY,
            data_json    TEXT NOT NULL,
            uploaded_at  TEXT NOT NULL,
            source_file  TEXT
        )
    """)

    # ── Manually-entered results — same "fills gaps, never overwrites
    # live data" philosophy as pdf_fixtures_store above, applied to
    # RESULTS instead of fixtures. Exists because scraping results has
    # repeatedly proven fragile (see main.py's refresh_fixtures_results
    # docstring for the full history) — this gives a human a direct way
    # to record a result KHU's site hasn't reflected yet, without
    # waiting on scraper fixes. Whichever source (manual entry or live
    # scrape) has a given match FIRST is what keeps showing — see
    # merge_manual_results_into_scraped in main.py for the exact rule.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS manual_results_store (
            match_key    TEXT PRIMARY KEY,
            data_json    TEXT NOT NULL,
            entered_at   TEXT NOT NULL
        )
    """)

    # ── Manual team-stat corrections ──
    # Unlike fixtures/results (discrete events, "fills gaps"), a team's
    # standings row always exists once any scrape has succeeded — so a
    # manual entry here represents a CORRECTION (overrides the live-
    # scraped value for whichever fields were actually provided), not a
    # gap-filler. Keyed by (league_short, team_name) — one row per team
    # per league.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS manual_team_stats_store (
            stat_key    TEXT PRIMARY KEY,
            data_json   TEXT NOT NULL,
            entered_at  TEXT NOT NULL
        )
    """)

    # ── Match corrections ──
    # KHU's own site sometimes attaches a match to the wrong team (or shows
    # a wrong score). We cannot edit their site, so a correction says "the
    # match KHU shows as <home> v <away> on <date> is really <this>". It
    # applies to what fans see in this app only, and stops applying by
    # itself once KHU's page no longer matches the description.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS match_corrections_store (
            corr_key    TEXT PRIMARY KEY,
            data_json   TEXT NOT NULL,
            entered_at  TEXT NOT NULL
        )
    """)

    # ── Leagues whose table is built from OUR match results ──
    # For a league listed here, the displayed table is computed from the
    # results the app shows (scraped + corrections + manual) so it always
    # agrees with the team pages, instead of trusting KHU's own table.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS derived_tables_store (
            league_short TEXT PRIMARY KEY,
            updated_at   TEXT NOT NULL
        )
    """)

    # ── Manual player-stat entries ──
    # KHU's site doesn't publish individual player statistics at all —
    # this isn't a scraper gap to fill, it's tracking something that
    # simply doesn't exist elsewhere. One row per (league, team, player)
    # holding season-to-date totals, directly set/corrected by an admin
    # or agent (e.g. after aggregating from matchday scorer/card sheets).
    cur.execute("""
        CREATE TABLE IF NOT EXISTS manual_player_stats_store (
            stat_key    TEXT PRIMARY KEY,
            data_json   TEXT NOT NULL,
            entered_at  TEXT NOT NULL
        )
    """)

    # ── Agents — people (besides you) allowed to add manual results. ──
    # Each has their own login, so every result can be attributed to a
    # real person instead of an anonymous shared token — useful for
    # accountability and for tracking down a mistake later. Passwords
    # are stored as salted PBKDF2-SHA256 hashes (Python's stdlib
    # hashlib/secrets — no extra dependency to install or keep pinned
    # on Render), never in plain text.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS agents (
            username      TEXT PRIMARY KEY,
            display_name  TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            password_salt TEXT NOT NULL,
            active        INTEGER NOT NULL DEFAULT 1,
            created_at    TEXT NOT NULL
        )
    """)

    # ── Agent login sessions ──
    # A logged-in agent gets an opaque session token (not a JWT — no
    # extra dependency needed) valid AGENT_SESSION_DAYS, checked against
    # this table on every write. The auth check also joins against
    # agents.active every time, so deactivating an agent takes effect
    # immediately even for someone already logged in.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS agent_sessions (
            token       TEXT PRIMARY KEY,
            username    TEXT NOT NULL,
            created_at  TEXT NOT NULL,
            expires_at  TEXT NOT NULL
        )
    """)

    # ── Circuit breaker state — survives backend restarts ──
    cur.execute("""
        CREATE TABLE IF NOT EXISTS circuit_breaker (
            id                  INTEGER PRIMARY KEY CHECK (id = 1),
            state               TEXT NOT NULL DEFAULT 'CLOSED',
            consecutive_failures INTEGER NOT NULL DEFAULT 0,
            opened_at           TEXT,
            last_manual_refresh TEXT
        )
    """)
    cur.execute("""
        INSERT OR IGNORE INTO circuit_breaker (id, state, consecutive_failures)
        VALUES (1, 'CLOSED', 0)
    """)

    conn.commit()
    conn.close()
    logger.info("Database ready (PostgreSQL)" if dbconn.backend_name() == "postgres" else f"Database ready at {DB_PATH}")
    init_tournament_tables()


def save_standings(league_key: str, data: dict, success: bool = True):
    """Save (or overwrite) standings for one league.

    A FAILED scrape (success=False) must never overwrite the
    last-known-good payload — otherwise a restart while KHU is down
    would boot into empty error payloads instead of the data users
    could still see. Failed scrapes leave the existing good row
    untouched (the in-memory cache already does the same)."""
    conn = get_connection()
    cur = conn.cursor()
    if not success:
        cur.execute("SELECT success FROM standings_cache WHERE league_key = ?", (league_key,))
        row = cur.fetchone()
        if row and row["success"]:
            conn.close()
            return
    cur.execute("""
        INSERT INTO standings_cache (league_key, data_json, scraped_at, success)
        VALUES (?, ?, ?, ?)
        ON CONFLICT(league_key) DO UPDATE SET
            data_json = excluded.data_json,
            scraped_at = excluded.scraped_at,
            success = excluded.success
    """, (league_key, json.dumps(data), datetime.now().isoformat(), int(success)))
    conn.commit()
    conn.close()


def load_standings(league_key: str):
    """Load cached standings for one league. Returns None if never cached."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM standings_cache WHERE league_key = ?", (league_key,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    data = json.loads(row["data_json"])
    data["_cache_scraped_at"] = row["scraped_at"]
    data["_cache_success"] = bool(row["success"])
    return data


def load_all_standings():
    """Load every cached league at once (used on backend startup)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM standings_cache")
    rows = cur.fetchall()
    conn.close()
    result = {}
    for row in rows:
        data = json.loads(row["data_json"])
        data["_cache_scraped_at"] = row["scraped_at"]
        data["_cache_success"] = bool(row["success"])
        result[row["league_key"]] = data
    return result


def save_fixtures_results(data: dict, success: bool = True, keep_timestamp: bool = False):
    """Save the homepage fixtures/results scrape (single row table).
    Same rule as save_standings: a failed scrape never overwrites the
    last-known-good payload, so a restart can always serve real data."""
    conn = get_connection()
    cur = conn.cursor()
    if keep_timestamp:
        # An admin edit (e.g. deleting a manual result) must not make old data look freshly
        # scraped, or the stalled-scraper monitor would stay quiet after a restart.
        cur.execute("UPDATE fixtures_results_cache SET data_json = ? WHERE id = 1", (json.dumps(data),))
        conn.commit()
        conn.close()
        return
    if not success:
        cur.execute("SELECT success FROM fixtures_results_cache WHERE id = 1")
        row = cur.fetchone()
        if row and row["success"]:
            conn.close()
            return
    cur.execute("""
        INSERT INTO fixtures_results_cache (id, data_json, scraped_at, success)
        VALUES (1, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET
            data_json = excluded.data_json,
            scraped_at = excluded.scraped_at,
            success = excluded.success
    """, (json.dumps(data), datetime.now().isoformat(), int(success)))
    conn.commit()
    conn.close()


def load_fixtures_results():
    """Load cached fixtures/results. Returns None if never cached."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM fixtures_results_cache WHERE id = 1")
    row = cur.fetchone()
    conn.close()
    if not row:
        return None
    data = json.loads(row["data_json"])
    data["_cache_scraped_at"] = row["scraped_at"]
    data["_cache_success"] = bool(row["success"])
    return data


def _pdf_match_key(match: dict) -> str:
    """Same identity rule as pdf_fixtures.merge_pdf_fixtures_into_scraped's
    sig() — league + both teams + calendar date (not kickoff time), so a
    re-uploaded/corrected PDF updates the existing row instead of duplicating."""
    date_part = (match.get("date") or "")[:10]
    return "|".join([
        match.get("league_short", "").strip().upper(),
        match.get("home_team", "").strip().lower(),
        match.get("away_team", "").strip().lower(),
        date_part,
    ])


def save_pdf_fixtures(matches: list, source_file: str = "", all_of_them: bool = False):
    """
    Upsert PDF-sourced fixtures into permanent storage (separate from the
    live-scrape cache). Uploading a new/updated PDF calls this — existing
    rows with a matching key get overwritten (e.g. a venue or time
    correction in a new PDF version), everything else is added.
    all_of_them: what this source gave before and does not have any more goes (a game KHU moved, a name put right).
    """
    conn = get_connection()
    cur = conn.cursor()
    now = datetime.now().isoformat()
    for m in matches:
        key = _pdf_match_key(m)
        cur.execute("""
            INSERT INTO pdf_fixtures_store (match_key, data_json, uploaded_at, source_file)
            VALUES (?, ?, ?, ?)
            ON CONFLICT(match_key) DO UPDATE SET
                data_json = excluded.data_json,
                uploaded_at = excluded.uploaded_at,
                source_file = excluded.source_file
            WHERE COALESCE(pdf_fixtures_store.source_file, '') <> ?
               OR excluded.source_file = ?
        """, (key, json.dumps(m), now, source_file, ADMIN_FIXTURE_SOURCE, ADMIN_FIXTURE_SOURCE))
    if all_of_them and matches:
        keep = {_pdf_match_key(m) for m in matches}
        for row in cur.execute("SELECT match_key FROM pdf_fixtures_store WHERE source_file = ?", (source_file,)).fetchall():
            if row["match_key"] not in keep:
                cur.execute("DELETE FROM pdf_fixtures_store WHERE match_key = ?", (row["match_key"],))
    conn.commit()
    conn.close()
    _forget_pdf_fixtures()


# Fixtures typed into the admin "Add a fixture" form are stored in the same table
# as the PDF ones, tagged with this source_file. A KHU PDF or the seed file can
# never overwrite a fixture you entered by hand.
ADMIN_FIXTURE_SOURCE = "admin-form"


def load_admin_fixtures() -> list:
    """Fixtures added through the admin form, as [(match_key, data), ...]."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT match_key, data_json FROM pdf_fixtures_store WHERE source_file = ?", (ADMIN_FIXTURE_SOURCE,))
    rows = cur.fetchall()
    conn.close()
    return [(r["match_key"], json.loads(r["data_json"])) for r in rows]


def delete_admin_fixture(match_key: str) -> bool:
    """Delete ONE form-added fixture. KHU PDF fixtures are never deleted here."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM pdf_fixtures_store WHERE match_key = ? AND source_file = ?",
                (match_key, ADMIN_FIXTURE_SOURCE))
    deleted = cur.rowcount > 0
    conn.commit()
    conn.close()
    _forget_pdf_fixtures()
    return deleted


def delete_archive_unplayed(key: str) -> bool:
    """Remove an archive record only while it is still an unplayed fixture."""
    _forget_archive([key])
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        cur = conn.execute("DELETE FROM match_archive WHERE match_key = ? AND played = 0", (key,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


# Every refresh and every archive pass reads all stored fixtures. They only change through the functions in this
# file, so a copy is kept in memory and dropped whenever one of them writes (and after an hour, to be safe). Reading
# the whole table each time was one of the biggest parts of the database's monthly traffic (egress).
_PDF_CACHE_SECONDS = 3600
_pdf_cache = {"at": 0.0, "rows": None, "gen": 0}


def _forget_pdf_fixtures():
    _pdf_cache.update(at=0.0, rows=None, gen=_pdf_cache["gen"] + 1)


def load_pdf_fixtures() -> list:
    """Load every PDF-sourced fixture ever uploaded. Returns [] if none."""
    rows = _pdf_cache["rows"]
    if rows is None or time.time() - _pdf_cache["at"] > _PDF_CACHE_SECONDS:
        gen = _pdf_cache["gen"]
        conn = get_connection()
        cur = conn.cursor()
        cur.execute("SELECT data_json FROM pdf_fixtures_store")
        rows = [row["data_json"] for row in cur.fetchall()]
        conn.close()
        if gen == _pdf_cache["gen"]:  # nothing was written while we read
            _pdf_cache.update(at=time.time(), rows=rows)
    return [json.loads(r) for r in rows]  # fresh dicts each call: callers may change them


def clear_pdf_fixtures():
    """Wipe all stored PDF fixtures. Useful if a bad PDF got uploaded by mistake."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM pdf_fixtures_store WHERE COALESCE(source_file, '') <> ?", (ADMIN_FIXTURE_SOURCE,))
    conn.commit()
    conn.close()
    _forget_pdf_fixtures()


def _manual_result_key(result: dict) -> str:
    """Same identity rule as _pdf_match_key — league + both teams +
    calendar date (not kickoff time) — so re-submitting a correction
    for the same match upserts instead of creating a duplicate."""
    date_part = (result.get("date") or "")[:10]
    return "|".join([
        result.get("league_short", "").strip().upper(),
        result.get("home_team", "").strip().lower(),
        result.get("away_team", "").strip().lower(),
        date_part,
    ])


def save_manual_result(result: dict) -> str:
    """Upsert one manually-entered result. Returns its match_key (used
    as the ID for later editing/deleting via the admin endpoints)."""
    conn = get_connection()
    cur = conn.cursor()
    key = _season_key(_manual_result_key(result), result)
    cur.execute("""
        INSERT INTO manual_results_store (match_key, data_json, entered_at)
        VALUES (?, ?, ?)
        ON CONFLICT(match_key) DO UPDATE SET
            data_json = excluded.data_json,
            entered_at = excluded.entered_at
    """, (key, json.dumps(result), datetime.now().isoformat()))
    conn.commit()
    conn.close()
    return key


_SEASON_STORES = ("manual_results_store", "manual_team_stats_store", "manual_player_stats_store")


def _season_key(key: str, record: dict) -> str:
    """An entry of a season that is over has its own key, so the next season's entry for the same team or player does
    not take its place."""
    return f"{key}|{record['season_over']}" if record.get("season_over") else key


def set_aside(league_short: str, season: str, back: bool = False) -> int:
    """When a league goes on to its next season, what was entered by hand for the old one (results, table corrections,
    player lines) stays stored but is not used any more: "season_over" in the entry names the season, and the loaders
    below leave it out unless asked with over=True. back=True undoes it. Returns how many entries changed."""
    conn, n = get_connection(), 0
    try:
        for table in _SEASON_STORES:
            col = "match_key" if table == "manual_results_store" else "stat_key"
            for row in conn.execute(f"SELECT {col} AS k, data_json FROM {table}").fetchall():
                r = json.loads(row["data_json"])
                if (r.get("league_short") or "").upper() != league_short.upper() or r.get("season_over", "") != (season if back else ""):
                    continue
                key = row["k"].removesuffix(f"|{season}") if back else _season_key(row["k"], {"season_over": season})
                r.pop("season_over", None)
                conn.execute(f"UPDATE {table} SET {col} = ?, data_json = ? WHERE {col} = ?",
                             (key, json.dumps(r if back else {**r, "season_over": season}), row["k"]))
                n += 1
        conn.commit()
        return n
    finally:
        conn.close()


def load_manual_results(over: bool = False) -> list:
    """Load every manually-entered result. Returns [] if none. Each
    dict includes its own match_key (added here, not stored inside
    data_json) so the admin UI can reference it for deletion.
    over: also those of seasons that are over (set_aside)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT match_key, data_json FROM manual_results_store")
    rows = cur.fetchall()
    conn.close()
    results = []
    for row in rows:
        r = json.loads(row["data_json"])
        r["match_key"] = row["match_key"]
        if over or not r.get("season_over"):
            results.append(r)
    return results


def delete_manual_result(match_key: str) -> bool:
    """Remove one manually-entered result (e.g. to fix a typo by
    re-entering it, or because it was added in error). Returns True if
    a row was actually deleted, False if that key didn't exist."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM manual_results_store WHERE match_key = ?", (match_key,))
    deleted = cur.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


# ══════════════════════════════════════════════════════
# MANUAL TEAM STATS — corrections to a team's standings row
# ══════════════════════════════════════════════════════

def _team_stat_key(league_short: str, team_name: str) -> str:
    return f"{league_short.strip().upper()}|{team_name.strip().lower()}"


def save_team_stats(league_short: str, team_name: str, stats: dict) -> str:
    """Upsert a correction for one team's standings row. `stats` holds
    only the fields being overridden (e.g. just {"points": 18} to fix
    one wrong number) — see apply_team_stat_overrides in main.py for how
    partial overrides are merged onto the live-scraped row."""
    conn = get_connection()
    cur = conn.cursor()
    key = _season_key(_team_stat_key(league_short, team_name), stats)
    record = {"league_short": league_short.strip().upper(), "team_name": team_name.strip(), **stats}
    cur.execute("""
        INSERT INTO manual_team_stats_store (stat_key, data_json, entered_at)
        VALUES (?, ?, ?)
        ON CONFLICT(stat_key) DO UPDATE SET
            data_json = excluded.data_json,
            entered_at = excluded.entered_at
    """, (key, json.dumps(record), datetime.now().isoformat()))
    conn.commit()
    conn.close()
    return key


def load_team_stats(over: bool = False) -> list:
    """Load every manual team-stat correction. Each dict includes its
    own stat_key for later deletion. over: see load_manual_results."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT stat_key, data_json FROM manual_team_stats_store")
    rows = cur.fetchall()
    conn.close()
    out = []
    for row in rows:
        r = json.loads(row["data_json"])
        r["stat_key"] = row["stat_key"]
        if over or not r.get("season_over"):
            out.append(r)
    return out


def save_match_correction(corr_key: str, data: dict) -> str:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        INSERT INTO match_corrections_store (corr_key, data_json, entered_at)
        VALUES (?, ?, ?)
        ON CONFLICT(corr_key) DO UPDATE SET
            data_json = excluded.data_json,
            entered_at = excluded.entered_at
    """, (corr_key, json.dumps(data, ensure_ascii=False), datetime.now().isoformat()))
    conn.commit()
    conn.close()
    return corr_key


def load_match_corrections() -> list:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT corr_key, data_json, entered_at FROM match_corrections_store ORDER BY entered_at")
    rows = cur.fetchall()
    conn.close()
    out = []
    for row in rows:
        r = json.loads(row["data_json"])
        r["corr_key"] = row["corr_key"]
        r["entered_at"] = row["entered_at"]
        out.append(r)
    return out


def delete_match_correction(corr_key: str) -> bool:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM match_corrections_store WHERE corr_key = ?", (corr_key,))
    deleted = cur.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


def load_derived_leagues() -> set:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT league_short FROM derived_tables_store")
    rows = cur.fetchall()
    conn.close()
    return {r["league_short"] for r in rows}


def set_derived_league(league_short: str, on: bool) -> None:
    conn = get_connection()
    cur = conn.cursor()
    if on:
        cur.execute("""
            INSERT INTO derived_tables_store (league_short, updated_at) VALUES (?, ?)
            ON CONFLICT(league_short) DO UPDATE SET updated_at = excluded.updated_at
        """, (league_short, datetime.now().isoformat()))
    else:
        cur.execute("DELETE FROM derived_tables_store WHERE league_short = ?", (league_short,))
    conn.commit()
    conn.close()


def delete_archive_match_if_manual(key: str) -> bool:
    """Remove an archive record ONLY if it is still our manual stand-in (never
    a record KHU's own scrape has since replaced). Used when an admin deletes a
    manual result, so it does not linger in History."""
    _forget_archive([key])
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        row = conn.execute("SELECT data_json FROM match_archive WHERE match_key = ?", (key,)).fetchone()
        if not row:
            return False
        try:
            src = json.loads(row["data_json"]).get("source")
        except (TypeError, ValueError):
            return False
        if src != "manual":
            return False
        conn.execute("DELETE FROM match_archive WHERE match_key = ?", (key,))
        conn.commit()
        return True
    finally:
        conn.close()


def delete_archive_matches(keys: list) -> int:
    """Remove archive records by key. Used only when a correction proves the
    record was filed under the wrong teams (it would otherwise stay in the
    permanent archive and keep showing the wrong match in History)."""
    if not keys:
        return 0
    _forget_archive(keys)
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        n = 0
        for k in keys:
            cur = conn.execute("DELETE FROM match_archive WHERE match_key = ?", (k,))
            n += cur.rowcount if cur.rowcount and cur.rowcount > 0 else 0
        conn.commit()
        return n
    finally:
        conn.close()


def set_manual_result_table_applied(match_key: str, applied: bool) -> bool:
    """Mark a manual result as having its standings effect applied (or not)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT data_json FROM manual_results_store WHERE match_key = ?", (match_key,))
    row = cur.fetchone()
    if not row:
        conn.close()
        return False
    data = json.loads(row["data_json"])
    data["table_applied"] = applied
    cur.execute("UPDATE manual_results_store SET data_json = ? WHERE match_key = ?", (json.dumps(data), match_key))
    conn.commit()
    conn.close()
    return True


def delete_team_stats(stat_key: str) -> bool:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM manual_team_stats_store WHERE stat_key = ?", (stat_key,))
    deleted = cur.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


# ══════════════════════════════════════════════════════
# MANUAL PLAYER STATS — season totals KHU's site doesn't publish
# ══════════════════════════════════════════════════════

def _player_stat_key(league_short: str, team_name: str, player_name: str) -> str:
    return f"{league_short.strip().upper()}|{team_name.strip().lower()}|{player_name.strip().lower()}"


def save_player_stats(league_short: str, team_name: str, player_name: str, stats: dict) -> str:
    """Upsert one player's season-to-date stat line."""
    conn = get_connection()
    cur = conn.cursor()
    key = _season_key(_player_stat_key(league_short, team_name, player_name), stats)
    record = {
        "league_short": league_short.strip().upper(),
        "team_name": team_name.strip(),
        "player_name": player_name.strip(),
        **stats,
    }
    cur.execute("""
        INSERT INTO manual_player_stats_store (stat_key, data_json, entered_at)
        VALUES (?, ?, ?)
        ON CONFLICT(stat_key) DO UPDATE SET
            data_json = excluded.data_json,
            entered_at = excluded.entered_at
    """, (key, json.dumps(record), datetime.now().isoformat()))
    conn.commit()
    conn.close()
    return key


def load_player_stats(over: bool = False) -> list:
    """Load every player's stat line. Each dict includes its own
    stat_key for later deletion. over: see load_manual_results."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT stat_key, data_json FROM manual_player_stats_store")
    rows = cur.fetchall()
    conn.close()
    out = []
    for row in rows:
        r = json.loads(row["data_json"])
        r["stat_key"] = row["stat_key"]
        if over or not r.get("season_over"):
            out.append(r)
    return out


def delete_player_stats(stat_key: str) -> bool:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM manual_player_stats_store WHERE stat_key = ?", (stat_key,))
    deleted = cur.rowcount > 0
    conn.commit()
    conn.close()
    return deleted


# ══════════════════════════════════════════════════════
# AGENTS — people allowed to log in and add manual results
# ══════════════════════════════════════════════════════

# Password hashing: PBKDF2-SHA256. New accounts use 600,000 iterations (OWASP
# 2023 guidance); the salt is prefixed "v2$" to mark that. Older accounts
# (plain hex salt) were made with 100,000 and are upgraded automatically the
# next time that person logs in successfully.
_PBKDF2_V2_ITERATIONS = 600_000
_PBKDF2_V1_ITERATIONS = 100_000


def _iterations_for(salt: str) -> int:
    return _PBKDF2_V2_ITERATIONS if (salt or "").startswith("v2$") else _PBKDF2_V1_ITERATIONS


def _hash_password(password: str, salt: str = None) -> tuple:
    """PBKDF2-SHA256 with a random per-user salt — stdlib only, no
    bcrypt/argon2 dependency to install and keep working on Render."""
    if salt is None:
        salt = "v2$" + secrets.token_hex(16)
    hash_hex = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), _iterations_for(salt)).hex()
    return hash_hex, salt


def create_agent(username: str, password: str, display_name: str) -> bool:
    """Create a new agent account. Returns False if that username
    already exists (never silently overwrites an existing account —
    use deactivate_agent + create_agent again if you really mean to
    replace one, so it's a deliberate two-step action)."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT 1 FROM agents WHERE username = ?", (username,))
    if cur.fetchone():
        conn.close()
        return False
    password_hash, salt = _hash_password(password)
    cur.execute("""
        INSERT INTO agents (username, display_name, password_hash, password_salt, active, created_at)
        VALUES (?, ?, ?, ?, 1, ?)
    """, (username, display_name, password_hash, salt, datetime.now().isoformat()))
    conn.commit()
    conn.close()
    return True


_DUMMY_SALT = "v2$" + "0" * 32


def _session_key(token: str) -> str:
    """Sessions are stored as a SHA-256 fingerprint, never the raw token,
    so a leaked database/backup can't be used to log in as an agent."""
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


def verify_agent_login(username: str, password: str):
    """Check a username/password pair. Returns the agent's display_name
    on success, or None if the username doesn't exist, is deactivated,
    or the password is wrong. Deliberately returns the same None for
    all three failure cases — never reveals WHICH part was wrong, so a
    login form can't be used to enumerate valid usernames."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM agents WHERE username = ? AND active = 1", (username,))
    row = cur.fetchone()
    conn.close()
    if not row:
        # Spend the same time as a real check so response speed can't be
        # used to discover which usernames exist.
        _hash_password(password, _DUMMY_SALT)
        return None
    computed_hash, _ = _hash_password(password, row["password_salt"])
    if not secrets.compare_digest(computed_hash, row["password_hash"]):
        return None
    if not (row["password_salt"] or "").startswith("v2$"):
        # Legacy hash verified — quietly re-hash with the stronger setting.
        try:
            new_hash, new_salt = _hash_password(password)
            conn = get_connection()
            conn.execute("UPDATE agents SET password_hash = ?, password_salt = ? WHERE username = ?",
                         (new_hash, new_salt, row["username"]))
            conn.commit()
            conn.close()
        except Exception:
            pass
    return row["display_name"]


def list_agents() -> list:
    """List every agent (active or not) — never includes password
    hashes, only what an admin needs to manage accounts."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT username, display_name, active, created_at FROM agents ORDER BY created_at")
    rows = cur.fetchall()
    conn.close()
    return [{"username": r["username"], "display_name": r["display_name"],
              "active": bool(r["active"]), "created_at": r["created_at"]} for r in rows]


def export_agents_raw() -> list:
    """All agent rows INCLUDING password hash + salt, for AGENTS_SEED."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT username, display_name, password_hash, password_salt, active, created_at FROM agents ORDER BY created_at")
    rows = [dict(r) for r in cur.fetchall()]
    conn.close()
    return rows


def import_agents_raw(agents: list) -> int:
    """Insert already-hashed agent rows; existing usernames are left
    untouched. Returns how many were added."""
    conn = get_connection()
    cur = conn.cursor()
    added = 0
    for a in agents:
        cur.execute("""
            INSERT OR IGNORE INTO agents (username, display_name, password_hash, password_salt, active, created_at)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (a["username"], a["display_name"], a["password_hash"], a["password_salt"],
              int(a.get("active", 1)), a.get("created_at") or datetime.now().isoformat()))
        added += cur.rowcount
    conn.commit()
    conn.close()
    return added


def set_agent_active(username: str, active: bool) -> bool:
    """Deactivate (or reactivate) an agent — takes effect immediately
    for future requests, even ones using an already-issued session
    token, since session validation always re-checks agents.active.
    Deactivating also ends the agent's sessions: a login that was
    copied would otherwise work again as soon as the agent is reactivated.
    Deactivating rather than deleting preserves their entered_by
    history on past results. Returns False if that username doesn't exist."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE agents SET active = ? WHERE username = ?", (int(active), username))
    updated = cur.rowcount > 0
    if not active:
        cur.execute("DELETE FROM agent_sessions WHERE username = ?", (username,))
    conn.commit()
    conn.close()
    return updated


AGENT_SESSION_DAYS = 3


def create_agent_session(username: str) -> str:
    """Issue a new opaque session token for an already-authenticated
    agent, valid AGENT_SESSION_DAYS (a weekend tournament). It used to be 30 days, kept in the browser's
    permanent storage on the same site as Google's ad scripts; now it lives in one tab and expires sooner."""
    conn = get_connection()
    cur = conn.cursor()
    token = secrets.token_hex(32)
    now = datetime.now()
    cur.execute("""
        INSERT INTO agent_sessions (token, username, created_at, expires_at)
        VALUES (?, ?, ?, ?)
    """, (_session_key(token), username, now.isoformat(), (now + timedelta(days=AGENT_SESSION_DAYS)).isoformat()))
    conn.commit()
    conn.close()
    return token


def revoke_agent_session(token: str) -> bool:
    """Delete one session (agent pressed Log out). Unknown tokens are ignored."""
    if not token:
        return False
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("DELETE FROM agent_sessions WHERE token = ?", (_session_key(token),))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def verify_agent_session(token: str):
    """Check a session token. Returns {"username", "display_name"} if
    valid AND the agent is still active, else None. Expired sessions
    are lazily cleaned up here rather than needing a separate cleanup job."""
    if not token:
        return None
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT s.token, s.username, s.expires_at, a.display_name, a.active
        FROM agent_sessions s JOIN agents a ON a.username = s.username
        WHERE s.token = ?
    """, (_session_key(token),))
    row = cur.fetchone()
    if not row:
        conn.close()
        return None
    if datetime.fromisoformat(row["expires_at"]) < datetime.now() or not row["active"]:
        cur.execute("DELETE FROM agent_sessions WHERE token = ?", (_session_key(token),))
        conn.commit()
        conn.close()
        return None
    conn.close()
    return {"username": row["username"], "display_name": row["display_name"]}


def cache_age_seconds(scraped_at_iso: str) -> float:
    """How many seconds old is this cached timestamp."""
    try:
        scraped_dt = datetime.fromisoformat(scraped_at_iso)
        return (datetime.now() - scraped_dt).total_seconds()
    except (ValueError, TypeError):
        return float("inf")


# ══════════════════════════════════════════════════════
# CIRCUIT BREAKER
# ══════════════════════════════════════════════════════
# States: CLOSED (normal) -> OPEN (tripped, skip requests) -> HALF_OPEN (test) -> CLOSED or OPEN
# Global breaker for kenyahockeyunion.org as a whole, since all 8 leagues
# share the same server — if one times out due to server issues, they all will.

def get_circuit_state() -> dict:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM circuit_breaker WHERE id = 1")
    row = cur.fetchone()
    conn.close()
    if not row:
        return {"state": "CLOSED", "consecutive_failures": 0, "opened_at": None, "last_manual_refresh": None}
    return dict(row)


def record_scrape_result(success: bool, failure_threshold: int = 3):
    """
    Call this after every real scrape attempt (not manual-refresh test pings).
    Trips the circuit to OPEN once `failure_threshold` consecutive failures occur.
    A single success immediately resets everything back to CLOSED.
    """
    conn = get_connection()
    cur = conn.cursor()
    current = get_circuit_state()

    if success:
        cur.execute("""
            UPDATE circuit_breaker SET state = 'CLOSED', consecutive_failures = 0, opened_at = NULL
            WHERE id = 1
        """)
    else:
        new_failures = current["consecutive_failures"] + 1
        if new_failures >= failure_threshold and current["state"] != "OPEN":
            cur.execute("""
                UPDATE circuit_breaker
                SET state = 'OPEN', consecutive_failures = ?, opened_at = ?
                WHERE id = 1
            """, (new_failures, datetime.now().isoformat()))
            logger.warning(f"🔴 Circuit breaker TRIPPED OPEN after {new_failures} consecutive failures")
        else:
            cur.execute("""
                UPDATE circuit_breaker SET consecutive_failures = ? WHERE id = 1
            """, (new_failures,))

    conn.commit()
    conn.close()


def should_attempt_scrape(cooldown_seconds: int = 300) -> bool:
    """
    Call this BEFORE attempting a scheduled (automatic) scrape.
    Returns False if the circuit is OPEN and still within cooldown —
    meaning: skip the real request entirely, serve cache instead.
    Returns True if CLOSED, or if OPEN but cooldown has elapsed
    (caller should treat this as a HALF_OPEN test attempt).
    """
    state = get_circuit_state()
    if state["state"] != "OPEN":
        return True

    if not state["opened_at"]:
        return True  # safety fallback — malformed state, allow attempt

    age = cache_age_seconds(state["opened_at"])
    if age >= cooldown_seconds:
        logger.info(f"🟡 Circuit breaker entering HALF_OPEN — cooldown elapsed ({age:.0f}s), allowing test request")
        return True

    logger.info(f"⚪ Circuit breaker OPEN — skipping scrape, {cooldown_seconds - age:.0f}s left in cooldown")
    return False


def record_manual_refresh():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("UPDATE circuit_breaker SET last_manual_refresh = ? WHERE id = 1", (datetime.now().isoformat(),))
    conn.commit()
    conn.close()


def can_manual_refresh(min_interval_seconds: int = 10) -> bool:
    """Rate-limit manual refresh so button-mashing can't hammer KHU either."""
    state = get_circuit_state()
    if not state.get("last_manual_refresh"):
        return True
    age = cache_age_seconds(state["last_manual_refresh"])
    return age >= min_interval_seconds


# ══════════════════════════════════════════════════════
# TOURNAMENTS — kept in their own tables, never mixed with league data
# ══════════════════════════════════════════════════════

def init_tournament_tables():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tournaments (
            id          TEXT PRIMARY KEY,
            name        TEXT NOT NULL,
            start_date  TEXT DEFAULT '',
            end_date    TEXT DEFAULT '',
            venue       TEXT DEFAULT '',
            description TEXT DEFAULT '',
            status      TEXT DEFAULT 'upcoming',
            created_at  TEXT NOT NULL
        )
    """)
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tournament_matches (
            match_id      TEXT PRIMARY KEY,
            tournament_id TEXT NOT NULL,
            stage         TEXT DEFAULT '',
            group_name    TEXT DEFAULT '',
            home_team     TEXT NOT NULL,
            away_team     TEXT NOT NULL,
            home_score    INTEGER,
            away_score    INTEGER,
            date          TEXT DEFAULT '',
            venue         TEXT DEFAULT '',
            entered_by    TEXT DEFAULT '',
            created_at    TEXT NOT NULL
        )
    """)
    # Match-centre details (scorers, cards, halves) per tournament game, from FIH's match centre.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tournament_match_details (
            match_id   TEXT PRIMARY KEY,
            sr_id      TEXT NOT NULL,
            data_json  TEXT DEFAULT '',
            is_final   INTEGER DEFAULT 0,
            updated_at TEXT NOT NULL
        )
    """)
    # One highlight video per tournament game (YouTube video id only — never a free URL).
    cur.execute("""
        CREATE TABLE IF NOT EXISTS tournament_highlights (
            match_id      TEXT PRIMARY KEY,
            tournament_id TEXT NOT NULL,
            youtube_id    TEXT NOT NULL,
            credit        TEXT DEFAULT '',
            added_by      TEXT DEFAULT '',
            created_at    TEXT NOT NULL
        )
    """)
    conn.commit()
    # Shoot-out score for a knockout game that was level after regulation,
    # e.g. FIH's "CHN 4 – 4 IND (SO: 1-3)" is home_so=1, away_so=3.
    for col in ("home_so", "away_so"):
        try:
            conn.execute(f"ALTER TABLE tournament_matches ADD COLUMN {col} INTEGER")
            conn.commit()
        except Exception:  # SQLite: column already there
            try:
                conn.rollback()
            except Exception:
                pass
    conn.close()


_T_FIELDS = ("id", "name", "start_date", "end_date", "venue", "description", "status")
_TM_FIELDS = ("match_id", "tournament_id", "stage", "group_name", "home_team", "away_team",
              "home_score", "away_score", "home_so", "away_so", "date", "venue", "entered_by")


def save_tournament(t: dict):
    conn = get_connection()
    conn.execute("""
        INSERT INTO tournaments (id, name, start_date, end_date, venue, description, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(id) DO UPDATE SET name=excluded.name, start_date=excluded.start_date,
            end_date=excluded.end_date, venue=excluded.venue,
            description=excluded.description, status=excluded.status
    """, (t["id"], t["name"], t.get("start_date", ""), t.get("end_date", ""), t.get("venue", ""),
          t.get("description", ""), t.get("status", "upcoming"), datetime.now().isoformat()))
    conn.commit()
    conn.close()
    _forget_tournament_matches()


def load_tournaments() -> list:
    return _kept("tournaments", "SELECT id, name, start_date, end_date, venue, description, status FROM tournaments")


def get_tournament(tournament_id: str):
    return next((t for t in load_tournaments() if t["id"] == tournament_id), None)


def delete_tournament(tournament_id: str) -> bool:
    conn = get_connection()
    conn.execute("DELETE FROM tournament_highlights WHERE tournament_id = ?", (tournament_id,))
    conn.execute("DELETE FROM tournament_match_details WHERE match_id IN (SELECT match_id FROM tournament_matches WHERE tournament_id = ?)", (tournament_id,))
    conn.execute("DELETE FROM tournament_matches WHERE tournament_id = ?", (tournament_id,))
    cur = conn.execute("DELETE FROM tournaments WHERE id = ?", (tournament_id,))
    conn.commit()
    conn.close()
    _forget_tournament_matches()
    return cur.rowcount > 0


def shootout_of(m: dict):
    """(home_so, away_so) when the game is level and both shoot-out scores are whole numbers 0-99
    that differ (a shoot-out always has a winner); otherwise (None, None)."""
    hs, as_ = m.get("home_score"), m.get("away_score")
    hso, aso = m.get("home_so"), m.get("away_so")
    ok = lambda v: isinstance(v, int) and not isinstance(v, bool) and 0 <= v <= 99
    if hs is None or hs != as_ or not (ok(hso) and ok(aso)) or hso == aso:
        return None, None
    return hso, aso


def save_tournament_match(m: dict):
    """Insert or update one game. A shoot-out score is kept only for a level game: a save that
    doesn't carry one (agent paste, FIH feed, the Cups editor) keeps the stored one while the
    score stays the same, and any change of score clears it."""
    hso, aso = shootout_of(m)
    conn = get_connection()
    conn.execute("""
        INSERT INTO tournament_matches (match_id, tournament_id, stage, group_name, home_team, away_team,
            home_score, away_score, home_so, away_so, date, venue, entered_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(match_id) DO UPDATE SET stage=excluded.stage, group_name=excluded.group_name,
            home_team=excluded.home_team, away_team=excluded.away_team, home_score=excluded.home_score,
            away_score=excluded.away_score, date=excluded.date, venue=excluded.venue,
            entered_by=excluded.entered_by,
            home_so=CASE WHEN excluded.home_so IS NOT NULL THEN excluded.home_so
                WHEN excluded.home_score = excluded.away_score AND excluded.home_score = tournament_matches.home_score
                     AND excluded.away_score = tournament_matches.away_score THEN tournament_matches.home_so END,
            away_so=CASE WHEN excluded.away_so IS NOT NULL THEN excluded.away_so
                WHEN excluded.home_score = excluded.away_score AND excluded.home_score = tournament_matches.home_score
                     AND excluded.away_score = tournament_matches.away_score THEN tournament_matches.away_so END
    """, (m["match_id"], m["tournament_id"], m.get("stage", ""), m.get("group_name", ""),
          m["home_team"], m["away_team"], m.get("home_score"), m.get("away_score"), hso, aso,
          m.get("date", ""), m.get("venue", ""), m.get("entered_by", ""), datetime.now().isoformat()))
    conn.commit()
    conn.close()
    _forget_tournament_matches()


def link_match_detail(match_id: str, sr_id: str):
    """Remember which FIH match-centre fixture belongs to our game (keeps any details already saved)."""
    conn = get_connection()
    conn.execute("""
        INSERT INTO tournament_match_details (match_id, sr_id, data_json, is_final, updated_at)
        VALUES (?, ?, '', 0, ?)
        ON CONFLICT(match_id) DO UPDATE SET sr_id=excluded.sr_id
    """, (match_id, sr_id, ""))
    conn.commit()
    conn.close()


def save_match_detail(match_id: str, data: dict, is_final: bool):
    conn = get_connection()
    conn.execute("UPDATE tournament_match_details SET data_json = ?, is_final = ?, updated_at = ? WHERE match_id = ?",
                 (json.dumps(data, ensure_ascii=False), 1 if is_final else 0, datetime.now().isoformat(), match_id))
    conn.commit()
    conn.close()


def save_sheet_scorers(match_id: str, events: list, source: str = "sheet"):
    """Goal scorers named in the organisers' sheet, or in FIH's match system (source "tms"), stored as the game's
    details. Never touches a game that is linked to FIH's match centre (those details come from there)."""
    data = json.dumps({"events": events, "source": source}, ensure_ascii=False)
    conn = get_connection()
    conn.execute("""
        INSERT INTO tournament_match_details (match_id, sr_id, data_json, is_final, updated_at)
        VALUES (?, '', ?, 0, ?)
        ON CONFLICT(match_id) DO UPDATE SET data_json=excluded.data_json, updated_at=excluded.updated_at
        WHERE tournament_match_details.sr_id = ''
    """, (match_id, data, datetime.now().isoformat()))
    conn.commit()
    conn.close()


def load_sheet_scorers(tournament_id: str) -> dict:
    """{match_id: events} for one tournament's games whose scorers came from a sheet or from FIH's match system."""
    conn = get_connection()
    rows = conn.execute("""SELECT d.match_id, d.data_json FROM tournament_match_details d
        JOIN tournament_matches m ON m.match_id = d.match_id
        WHERE m.tournament_id = ? AND d.sr_id = ''""", (tournament_id,)).fetchall()
    conn.close()
    out = {}
    for r in rows:
        try:
            data = json.loads(r["data_json"] or "{}")
        except ValueError:
            continue
        if data.get("source") in ("sheet", "tms"):
            out[r["match_id"]] = data.get("events") or []
    return out


def load_match_detail_links() -> list:
    conn = get_connection()
    rows = conn.execute("SELECT match_id, sr_id, is_final, updated_at FROM tournament_match_details").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def load_open_match_details() -> list:
    """The match centre's work list: games linked to an FIH fixture whose details are not final yet, with the
    game's teams and score. Usually empty once a tournament is over, so the 30-second job reads next to nothing
    (it used to read every game and every link on each run, a steady part of the database's monthly traffic)."""
    conn = get_connection()
    rows = conn.execute("""SELECT d.match_id, d.sr_id, d.is_final, d.updated_at, m.home_team, m.away_team, m.home_score, m.away_score
                           FROM tournament_match_details d JOIN tournament_matches m ON m.match_id = d.match_id
                           WHERE d.is_final = 0 AND COALESCE(d.sr_id, '') <> ''""").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def load_match_detail(match_id: str):
    conn = get_connection()
    r = conn.execute("SELECT data_json, is_final, updated_at FROM tournament_match_details WHERE match_id = ?", (match_id,)).fetchone()
    conn.close()
    if not r or not r["data_json"]:
        return None
    try:
        return {**json.loads(r["data_json"]), "final": bool(r["is_final"]), "updated_at": r["updated_at"]}
    except ValueError:
        return None


def save_highlight(h: dict):
    conn = get_connection()
    conn.execute("""
        INSERT INTO tournament_highlights (match_id, tournament_id, youtube_id, credit, added_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(match_id) DO UPDATE SET tournament_id=excluded.tournament_id, youtube_id=excluded.youtube_id,
            credit=excluded.credit, added_by=excluded.added_by
    """, (h["match_id"], h["tournament_id"], h["youtube_id"], h.get("credit", ""), h.get("added_by", ""), datetime.now().isoformat()))
    conn.commit()
    conn.close()


def delete_highlight(match_id: str) -> bool:
    conn = get_connection()
    cur = conn.execute("DELETE FROM tournament_highlights WHERE match_id = ?", (match_id,))
    conn.commit()
    conn.close()
    return cur.rowcount > 0


def load_highlights(tournament_id: str = None) -> list:
    conn = get_connection()
    q = "SELECT match_id, tournament_id, youtube_id, credit, added_by FROM tournament_highlights"
    rows = conn.execute(q + (" WHERE tournament_id = ?" if tournament_id else ""),
                        (tournament_id,) if tournament_id else ()).fetchall()
    conn.close()
    return [dict(r) for r in rows]


# Every tournament and all of their games, kept in memory: the tournaments page, search pages and the live feeds read
# them many times a minute, and reading the whole tables each time was a large, steady part of the database's monthly
# traffic (egress). The functions in this file that write them drop the copy; it is also re-read every
# 10 minutes, so a change made straight in the database shows within 10 minutes.
_TM_CACHE_SECONDS = 600
_tm_cache = {"gen": 0, "tournaments": (0.0, None), "games": (0.0, None)}  # when each was read, and its rows


def _forget_tournament_matches():
    _tm_cache.update(tournaments=(0.0, None), games=(0.0, None), gen=_tm_cache["gen"] + 1)


def _kept(table: str, query: str) -> list:
    at, rows = _tm_cache[table]
    if rows is None or time.time() - at > _TM_CACHE_SECONDS:
        gen = _tm_cache["gen"]
        conn = get_connection()
        rows = [dict(r) for r in conn.execute(query).fetchall()]
        conn.close()
        if gen == _tm_cache["gen"]:  # nothing was written while we read
            _tm_cache[table] = (time.time(), rows)
    return [dict(r) for r in rows]  # copies: callers may change them


def load_tournament_matches(tournament_id: str = None) -> list:
    rows = _kept("games", "SELECT match_id, tournament_id, stage, group_name, home_team, away_team, home_score, away_score, "
                          "home_so, away_so, date, venue, entered_by FROM tournament_matches")
    return [r for r in rows if not tournament_id or r["tournament_id"] == tournament_id]


def delete_tournament_match(match_id: str) -> bool:
    conn = get_connection()
    conn.execute("DELETE FROM tournament_highlights WHERE match_id = ?", (match_id,))
    conn.execute("DELETE FROM tournament_match_details WHERE match_id = ?", (match_id,))
    cur = conn.execute("DELETE FROM tournament_matches WHERE match_id = ?", (match_id,))
    conn.commit()
    conn.close()
    _forget_tournament_matches()
    return cur.rowcount > 0


def import_tournaments_seed(tournaments: list, matches: list, retired_ids: list = None) -> int:
    """Insert seed rows that don't exist yet (never overwrites live edits).
    retired_ids: tournaments that were renamed/re-keyed; removed only when no
    score has been entered in them, so real results are never deleted."""
    init_tournament_tables()
    conn = get_connection()
    for rid in (retired_ids or []):
        scored = conn.execute("SELECT 1 FROM tournament_matches WHERE tournament_id = ? AND home_score IS NOT NULL LIMIT 1", (rid,)).fetchone()
        if not scored:
            conn.execute("DELETE FROM tournament_matches WHERE tournament_id = ?", (rid,))
            conn.execute("DELETE FROM tournaments WHERE id = ?", (rid,))
    added = 0
    for t in tournaments:
        cur = conn.execute("""INSERT OR IGNORE INTO tournaments (id, name, start_date, end_date, venue, description, status, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)""", (t["id"], t["name"], t.get("start_date", ""), t.get("end_date", ""),
            t.get("venue", ""), t.get("description", ""), t.get("status", "upcoming"), datetime.now().isoformat()))
        added += cur.rowcount
    for m in matches:
        # Updated fixture sheet: refresh a seeded match ONLY if nobody has touched it
        # (still entered_by 'poster' and no score). Admin edits and agent scores win.
        # A seed that carries a score (e.g. from the results sheet) fills ONLY a game that is
        # still unscored and untouched; agent/admin entries are never overwritten.
        conn.execute("""UPDATE tournament_matches SET stage=?, group_name=?, home_team=?, away_team=?, date=?, venue=?,
            home_score=?, away_score=?, entered_by=?
            WHERE match_id=? AND entered_by='poster' AND home_score IS NULL AND away_score IS NULL""",
            (m.get("stage", ""), m.get("group_name", ""), m["home_team"], m["away_team"], m.get("date", ""),
             m.get("venue", ""), m.get("home_score"), m.get("away_score"),
             (m.get("entered_by") or "poster") if m.get("home_score") is not None else "poster", m["match_id"]))
        conn.execute("""INSERT OR IGNORE INTO tournament_matches (match_id, tournament_id, stage, group_name, home_team, away_team,
            home_score, away_score, date, venue, entered_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (m["match_id"], m["tournament_id"], m.get("stage", ""), m.get("group_name", ""), m["home_team"], m["away_team"],
             m.get("home_score"), m.get("away_score"), m.get("date", ""), m.get("venue", ""), m.get("entered_by", ""),
             datetime.now().isoformat()))
    conn.commit()
    conn.close()
    _forget_tournament_matches()
    return added


# ══════════════════════════════════════════════════════
# SEASON SNAPSHOTS — frozen history, append-only
# ══════════════════════════════════════════════════════
# A finished season is copied here once and never edited or overwritten by
# the app: saving a label that already exists is refused. Deleting needs a
# deliberate direct database action, not an API call.

def _ensure_home_video_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS home_videos (
            youtube_id TEXT PRIMARY KEY,
            title      TEXT DEFAULT '',
            subtitle   TEXT DEFAULT '',
            credit     TEXT DEFAULT '',
            hidden     INTEGER DEFAULT 0,
            added_by   TEXT DEFAULT '',
            created_at TEXT NOT NULL
        )
    """)


def _ensure_channel_video_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS home_channel_videos (
            youtube_id TEXT PRIMARY KEY,
            title      TEXT DEFAULT '',
            subtitle   TEXT DEFAULT '',
            credit     TEXT DEFAULT '',
            published  TEXT DEFAULT '',
            saved_at   TEXT NOT NULL
        )
    """)


def save_channel_videos(videos: list) -> int:
    """Keep Kenyan games' videos found on a permitted channel, so they still show after they drop off
    its feed. Re-saving refreshes the title. Returns how many were new."""
    conn = get_connection()
    try:
        _ensure_channel_video_table(conn)
        now = datetime.now().isoformat(timespec="seconds")
        new = 0
        for v in videos:
            vid = str(v.get("youtube_id") or "")
            if len(vid) != 11:
                continue
            row = conn.execute("SELECT youtube_id FROM home_channel_videos WHERE youtube_id = ?", (vid,)).fetchone()
            vals = (str(v.get("title") or "")[:200], str(v.get("subtitle") or "")[:120], str(v.get("credit") or "")[:120],
                    str(v.get("published") or "")[:40])
            if row is None:
                conn.execute("INSERT INTO home_channel_videos (youtube_id, title, subtitle, credit, published, saved_at) VALUES (?,?,?,?,?,?)",
                             (vid, *vals, now))
                new += 1
            else:
                conn.execute("UPDATE home_channel_videos SET title = ?, subtitle = ?, credit = ?, published = ? WHERE youtube_id = ?",
                             (*vals, vid))
        conn.commit()
        return new
    finally:
        conn.close()


def list_channel_videos() -> list:
    conn = get_connection()
    try:
        _ensure_channel_video_table(conn)
        rows = conn.execute("SELECT * FROM home_channel_videos ORDER BY published DESC LIMIT 500").fetchall()
        return [{"youtube_id": r["youtube_id"], "title": r["title"], "subtitle": r["subtitle"] or "YouTube",
                 "credit": r["credit"] or "", "published": r["published"], "source": "channel"} for r in rows]
    finally:
        conn.close()


def list_home_videos() -> list:
    """Videos the admin added for the home screen, and ones they hid (hidden=1)."""
    conn = get_connection()
    try:
        _ensure_home_video_table(conn)
        rows = conn.execute("SELECT * FROM home_videos ORDER BY created_at DESC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def save_home_video(youtube_id: str, title: str = "", subtitle: str = "", credit: str = "", hidden: bool = False,
                    added_by: str = "admin") -> None:
    """Add a video for the home screen (or mark one hidden). Re-adding a hidden video shows it again."""
    conn = get_connection()
    try:
        _ensure_home_video_table(conn)
        row = conn.execute("SELECT youtube_id FROM home_videos WHERE youtube_id = ?", (youtube_id,)).fetchone()
        now = datetime.now().isoformat(timespec="seconds")
        if row is None:
            conn.execute("INSERT INTO home_videos (youtube_id, title, subtitle, credit, hidden, added_by, created_at) VALUES (?,?,?,?,?,?,?)",
                         (youtube_id, title, subtitle, credit, 1 if hidden else 0, added_by, now))
        elif hidden:
            conn.execute("UPDATE home_videos SET hidden = 1 WHERE youtube_id = ?", (youtube_id,))
        else:
            conn.execute("UPDATE home_videos SET hidden = 0, title = ?, subtitle = ?, credit = ?, created_at = ? WHERE youtube_id = ?",
                         (title, subtitle, credit, now, youtube_id))
        conn.commit()
    finally:
        conn.close()


def delete_home_video(youtube_id: str) -> bool:
    """Forget an added or hidden video (a hidden automatic video shows again)."""
    conn = get_connection()
    try:
        _ensure_home_video_table(conn)
        cur = conn.execute("DELETE FROM home_videos WHERE youtube_id = ?", (youtube_id,))
        conn.commit()
        return cur.rowcount > 0
    finally:
        conn.close()


def _ensure_indexnow_table(conn):
    conn.execute("CREATE TABLE IF NOT EXISTS indexnow_sent (path TEXT PRIMARY KEY, lastmod TEXT NOT NULL, sent_at TEXT NOT NULL)")


def indexnow_sent() -> dict:
    """path -> the date it carried when Bing was last told about it (indexnow.py)."""
    conn = get_connection()
    try:
        _ensure_indexnow_table(conn)
        return {r["path"]: r["lastmod"] for r in conn.execute("SELECT path, lastmod FROM indexnow_sent").fetchall()}
    finally:
        conn.close()


def save_indexnow_sent(rows: list) -> None:
    """rows: [(path, day)]."""
    conn = get_connection()
    try:
        _ensure_indexnow_table(conn)
        now = datetime.now().isoformat()
        for path, day in rows:
            conn.execute("INSERT INTO indexnow_sent (path, lastmod, sent_at) VALUES (?, ?, ?) "
                         "ON CONFLICT(path) DO UPDATE SET lastmod = excluded.lastmod, sent_at = excluded.sent_at", (path, day, now))
        conn.commit()
    finally:
        conn.close()


def _ensure_roundup_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS roundups (
            slug         TEXT PRIMARY KEY,
            week_start   TEXT NOT NULL,
            status       TEXT NOT NULL,
            data_json    TEXT NOT NULL,
            edit_json    TEXT NOT NULL,
            created_at   TEXT NOT NULL,
            published_at TEXT DEFAULT ''
        )
    """)


def _roundup_row(row) -> dict:
    if not row:
        return None
    return {"slug": row["slug"], "week_start": row["week_start"], "status": row["status"],
            "data": json.loads(row["data_json"]), "edit": json.loads(row["edit_json"] or "{}"),
            "created_at": row["created_at"], "published_at": row["published_at"] or ""}


def save_roundup_draft(data: dict) -> str:
    """Store a freshly written round-up. A new week becomes a draft; a draft is
    rewritten with the new numbers but keeps the admin's own words; a published
    or hidden round-up is never changed. Returns 'created' | 'updated' | 'kept'."""
    conn = get_connection()
    try:
        _ensure_roundup_table(conn)
        row = conn.execute("SELECT status FROM roundups WHERE slug = ?", (data["slug"],)).fetchone()
        if row is None:
            conn.execute("INSERT INTO roundups (slug, week_start, status, data_json, edit_json, created_at, published_at) "
                         "VALUES (?, ?, 'draft', ?, '{}', ?, '')",
                         (data["slug"], data["week_start"], json.dumps(data, ensure_ascii=False), datetime.now().isoformat()))
            conn.commit()
            return "created"
        if row["status"] != "draft":
            return "kept"
        conn.execute("UPDATE roundups SET data_json = ? WHERE slug = ?", (json.dumps(data, ensure_ascii=False), data["slug"]))
        conn.commit()
        return "updated"
    finally:
        conn.close()


def restore_roundup(r: dict):
    """Put back a round-up from a backup, with its status and the admin's words. One that is still here stays as it is."""
    if r["status"] not in ("draft", "published", "hidden") or not isinstance(r["data"], dict):
        raise ValueError("invalid round-up")
    conn = get_connection()
    try:
        _ensure_roundup_table(conn)
        conn.execute("INSERT INTO roundups (slug, week_start, status, data_json, edit_json, created_at, published_at) VALUES (?, ?, ?, ?, ?, ?, ?) ON CONFLICT(slug) DO NOTHING",
                     (str(r["slug"])[:80], str(r["week_start"])[:10], r["status"], json.dumps(r["data"], ensure_ascii=False), json.dumps(r.get("edit") or {}, ensure_ascii=False),
                      str(r["created_at"])[:40], str(r.get("published_at") or "")[:40]))
        conn.commit()
    finally:
        conn.close()


def get_roundup(slug: str):
    conn = get_connection()
    try:
        _ensure_roundup_table(conn)
        return _roundup_row(conn.execute("SELECT * FROM roundups WHERE slug = ?", (slug,)).fetchone())
    finally:
        conn.close()


def list_roundups(published_only: bool = True, limit: int = 60) -> list:
    conn = get_connection()
    try:
        _ensure_roundup_table(conn)
        q = "SELECT * FROM roundups" + (" WHERE status = 'published'" if published_only else "") + \
            " ORDER BY week_start DESC LIMIT ?"
        return [_roundup_row(r) for r in conn.execute(q, (int(limit),)).fetchall()]
    finally:
        conn.close()


def update_roundup(slug: str, edit: dict = None, status: str = None) -> bool:
    """Save the admin's words and/or change status (draft | published | hidden)."""
    conn = get_connection()
    try:
        _ensure_roundup_table(conn)
        row = conn.execute("SELECT status, published_at FROM roundups WHERE slug = ?", (slug,)).fetchone()
        if row is None:
            return False
        if edit is not None:
            conn.execute("UPDATE roundups SET edit_json = ? WHERE slug = ?", (json.dumps(edit, ensure_ascii=False), slug))
        if status:
            published_at = row["published_at"] or ""
            if status == "published" and not published_at:
                published_at = datetime.now().isoformat()
            conn.execute("UPDATE roundups SET status = ?, published_at = ? WHERE slug = ?", (status, published_at, slug))
        conn.commit()
        return True
    finally:
        conn.close()


def publish_due_roundups(hours: float) -> list:
    """Publish drafts older than `hours` that the admin did not hold back."""
    if hours <= 0:
        return []
    cutoff = (datetime.now() - timedelta(hours=hours)).isoformat()
    done = []
    for r in list_roundups(published_only=False, limit=20):
        if r["status"] == "draft" and not r["edit"].get("hold") and r["created_at"] <= cutoff:
            update_roundup(r["slug"], status="published")
            done.append(r["slug"])
    return done


def _ensure_season_table(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS season_snapshots (
            label      TEXT PRIMARY KEY,
            title      TEXT NOT NULL,
            source     TEXT DEFAULT '',
            data_json  TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
    """)


def save_season_snapshot(label: str, title: str, data: dict, source: str = "") -> bool:
    """Store a season once. Returns False (and changes nothing) if the label already exists."""
    conn = get_connection()
    try:
        _ensure_season_table(conn)
        if conn.execute("SELECT 1 FROM season_snapshots WHERE label = ?", (label,)).fetchone():
            return False
        conn.execute(
            "INSERT INTO season_snapshots (label, title, source, data_json, created_at) VALUES (?, ?, ?, ?, ?)",
            (label, title, source, json.dumps(data, ensure_ascii=False), datetime.now().isoformat()),
        )
        conn.commit()
        return True
    finally:
        conn.close()


_LEAGUE_ORDER = ["PLM", "PLW", "NLW", "SLM", "SLW", "NLM", "NLM-PO", "NLM-A", "NLM-B", "NLM-EZ", "NLM-CZ", "NLM-WZ", "NLM-SZ"]


def add_imported_league(label: str, title: str, entry: dict, source: str = "khu-import") -> str:
    """Put one league read from KHU's site into a past season, creating the
    season if it is new. A league already in that season is replaced only if
    the importer put it there itself; tables saved by the end-of-season
    snapshot or a season file are never changed. Returns 'added' |
    'replaced' | 'kept'."""
    entry = {**entry, "imported": True}
    conn = get_connection()
    try:
        _ensure_season_table(conn)
        row = conn.execute("SELECT data_json FROM season_snapshots WHERE label = ?", (label,)).fetchone()
        if row is None:
            conn.execute(
                "INSERT INTO season_snapshots (label, title, source, data_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (label, title, source, json.dumps({"leagues": [entry], "results": []}, ensure_ascii=False),
                 datetime.now().isoformat()))
            conn.commit()
            return "added"
        data = json.loads(row["data_json"])
        leagues = data.get("leagues") or []
        short = lambda lg: (lg.get("short") or "").upper()
        same_league = [i for i, lg in enumerate(leagues) if short(lg) == short(entry)]
        if any(not leagues[i].get("imported") for i in same_league):
            return "kept"
        same_sid = next((i for i in same_league if int(leagues[i].get("sid") or 0) == int(entry.get("sid") or 0)), None)
        if same_sid is not None:
            leagues[same_sid] = entry
            result = "replaced"
        else:
            leagues.append(entry)
            result = "added"
        rank = lambda lg: (_LEAGUE_ORDER.index(lg.get("short")) if lg.get("short") in _LEAGUE_ORDER else 99)
        data["leagues"] = sorted(leagues, key=rank)
        conn.execute("UPDATE season_snapshots SET data_json = ? WHERE label = ?",
                     (json.dumps(data, ensure_ascii=False), label))
        conn.commit()
        return result
    finally:
        conn.close()


def list_season_snapshots() -> list:
    conn = get_connection()
    try:
        _ensure_season_table(conn)
        rows = conn.execute("SELECT label, title, source, created_at FROM season_snapshots ORDER BY label DESC").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_season_snapshot(label: str):
    conn = get_connection()
    try:
        _ensure_season_table(conn)
        row = conn.execute("SELECT label, title, source, data_json, created_at FROM season_snapshots WHERE label = ?",
                           (label,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["data"] = json.loads(d.pop("data_json"))
        return d
    finally:
        conn.close()


def load_season_snapshots() -> list:
    """Everything, for backups."""
    conn = get_connection()
    try:
        _ensure_season_table(conn)
        rows = conn.execute("SELECT label, title, source, data_json, created_at FROM season_snapshots ORDER BY label").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["data"] = json.loads(d.pop("data_json"))
            out.append(d)
        return out
    finally:
        conn.close()


# ══════════════════════════════════════════════════════
# MATCH ARCHIVE — every fixture/result ever seen, never deleted
# ══════════════════════════════════════════════════════
# The live cache only holds the current picture (and upcoming fixtures vanish
# once played). The archive is the permanent record behind "past fixtures":
# every refresh upserts what it sees; nothing is ever removed by the app.

_archive_ready = False
_archive_lock = __import__("threading").Lock()


def _ensure_archive_tables(conn):
    """Create/upgrade the archive tables. Done once per server run: repeating
    schema changes on every request would lock the table needlessly."""
    global _archive_ready
    if _archive_ready:
        return
    with _archive_lock:
        if not _archive_ready:
            _ensure_archive_tables_once(conn)
            _archive_ready = True


def _ensure_archive_tables_once(conn):
    conn.execute("""
        CREATE TABLE IF NOT EXISTS match_archive (
            match_key    TEXT PRIMARY KEY,
            league_short TEXT DEFAULT '',
            season       TEXT DEFAULT '',
            match_date   TEXT DEFAULT '',
            home_team    TEXT DEFAULT '',
            away_team    TEXT DEFAULT '',
            data_json    TEXT NOT NULL,
            first_seen   TEXT NOT NULL,
            last_seen    TEXT NOT NULL
        )
    """)
    try:
        conn.execute("ALTER TABLE match_archive ADD COLUMN played INTEGER")
        conn.commit()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
    # one-time backfill for rows archived before this column existed
    for r in conn.execute("SELECT match_key, data_json FROM match_archive WHERE played IS NULL").fetchall():
        conn.execute("UPDATE match_archive SET played = ? WHERE match_key = ?",
                     (1 if _HAS_SCORE(json.loads(r["data_json"])) else 0, r["match_key"]))
    conn.commit()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS match_status (
            match_key  TEXT PRIMARY KEY,
            status     TEXT NOT NULL,
            reason     TEXT DEFAULT '',
            new_date   TEXT DEFAULT '',
            minute     INTEGER,
            home_score INTEGER,
            away_score INTEGER,
            note       TEXT DEFAULT '',
            updated_at TEXT NOT NULL,
            updated_by TEXT DEFAULT ''
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS match_status_log (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            match_key  TEXT NOT NULL,
            status     TEXT NOT NULL,
            detail_json TEXT DEFAULT '',
            at         TEXT NOT NULL,
            by         TEXT DEFAULT ''
        )
    """)
    conn.commit()  # on Postgres the tables vanish with a connection that closes without committing


_HAS_SCORE = lambda m: m.get("home_score") is not None and m.get("away_score") is not None


# What archive_matches last saw in (or wrote to) each archive row, so a refresh does not read every row back from
# the database just to find that nothing changed. That read-back ran for every match on every refresh and was the
# largest part of the database's monthly traffic (egress). Anything else that writes the archive calls
# _forget_archive(); the copy is also dropped once a day so a hand edit in the database is picked up.
_ARCHIVE_KNOWN_SECONDS = 24 * 3600
_archive_known = {"at": 0.0, "rows": {}}


def _forget_archive(keys=None):
    """Drop the copy of these rows (all rows when no keys are given)."""
    if keys is None:
        _archive_known.update(at=0.0, rows={})
    else:
        for k in keys:
            _archive_known["rows"].pop(k, None)


def archive_matches(items: list) -> int:
    """items = [(match_key, match_dict)]. Upsert; a score once archived is never
    replaced by a score-less copy of the same match. A match's "season" says
    which season it is filed under (a season can end in the next year); without
    one it is the year of its date. Returns rows written."""
    if not items:
        return 0
    if time.time() - _archive_known["at"] > _ARCHIVE_KNOWN_SECONDS:
        _archive_known.update(at=time.time(), rows={})
    known = _archive_known["rows"]
    seen = {}  # written to `known` only after the commit
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        now = datetime.now().isoformat()
        n = 0
        for key, m in items:
            data = json.loads(json.dumps(m, ensure_ascii=False))  # the same shape a read-back would give
            old = seen.get(key, known.get(key))
            if old is None:
                row = conn.execute("SELECT data_json FROM match_archive WHERE match_key = ?", (key,)).fetchone()
                old = json.loads(row["data_json"]) if row else None
            if old is not None:
                if _HAS_SCORE(old) and not _HAS_SCORE(data):
                    data = {**data, **{k: old.get(k) for k in ("home_score", "away_score", "scorers", "cards", "state") if old.get(k) is not None}}
                if old == data:
                    cur = conn.execute("UPDATE match_archive SET last_seen = ? WHERE match_key = ?", (now, key))
                    if cur.rowcount != 0:  # 0 only when the row has gone since we saw it: add it again below
                        seen[key] = old
                        continue
                else:
                    cur = conn.execute("""UPDATE match_archive SET league_short=?, season=?, match_date=?, home_team=?, away_team=?,
                                    data_json=?, last_seen=?, played=? WHERE match_key=?""",
                                 (m.get("league_short", ""), str(m.get("season") or key.rsplit("|", 1)[1])[:4], key.rsplit("|", 1)[1],
                                  m.get("home_team", ""), m.get("away_team", ""), json.dumps(data, ensure_ascii=False), now,
                                  1 if _HAS_SCORE(data) else 0, key))
                    if cur.rowcount != 0:
                        seen[key] = data
                        n += 1
                        continue
            conn.execute("""INSERT INTO match_archive (match_key, league_short, season, match_date, home_team, away_team,
                            data_json, first_seen, last_seen, played) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                         (key, m.get("league_short", ""), str(m.get("season") or key.rsplit("|", 1)[1])[:4], key.rsplit("|", 1)[1],
                          m.get("home_team", ""), m.get("away_team", ""), json.dumps(data, ensure_ascii=False), now, now,
                          1 if _HAS_SCORE(data) else 0))
            seen[key] = data
            n += 1
        conn.commit()
        known.update(seen)
        return n
    finally:
        conn.close()


def _shown(data_json: str) -> dict:
    """A match of the archive for the app's pages: without the name of the agent who typed it in."""
    m = json.loads(data_json)
    m.pop("entered_by", None)
    return m


def query_match_archive(league="", team="", date_from="", date_to="", season="", limit=50, offset=0, kind="", today="") -> dict:
    """season: a year, or {league: year} for a different one in each league."""
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        where, args = [], []
        if league:
            where.append("league_short = ?"); args.append(league.upper())
        if isinstance(season, dict):
            where.append("(" + " OR ".join(["(league_short = ? AND season = ?)"] * len(season)) + ")")
            args += [x for pair in season.items() for x in pair]
        elif season:
            where.append("season = ?"); args.append(season)
        if date_from:
            where.append("match_date >= ?"); args.append(date_from)
        if date_to:
            where.append("match_date <= ?"); args.append(date_to)
        if kind == "results":
            where.append("played = 1")
        elif kind == "fixtures":
            # never-played matches whose date has passed (postponed, cancelled, unrecorded)
            where.append("played = 0")
            if today:
                where.append("match_date < ?"); args.append(today)
        if team:
            where.append("(LOWER(home_team) LIKE ? OR LOWER(away_team) LIKE ?)")
            like = "%" + team.lower().replace("%", "").replace("_", "") + "%"
            args += [like, like]
        w = (" WHERE " + " AND ".join(where)) if where else ""
        total = conn.execute("SELECT COUNT(*) FROM match_archive" + w, tuple(args)).fetchone()[0]
        rows = conn.execute(
            "SELECT match_key, data_json FROM match_archive" + w + " ORDER BY match_date DESC, match_key LIMIT ? OFFSET ?",
            tuple(args) + (int(limit), int(offset))).fetchall()
        return {"total": total, "matches": [{**_shown(r["data_json"]), "match_key": r["match_key"]} for r in rows]}
    finally:
        conn.close()


def count_played_archive() -> int:
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        return conn.execute("SELECT COUNT(*) FROM match_archive WHERE played = 1").fetchone()[0]
    finally:
        conn.close()


def load_played_archive(since: str = "") -> list:
    """Archived matches that have a score: [(match_key, season, league_short, match_date, data, last_seen)], all of
    them or only those written since a last_seen. Read into memory by team_history.py for team pages and head-to-head."""
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        rows = conn.execute("""SELECT match_key, season, league_short, match_date, data_json, last_seen FROM match_archive
                               WHERE played = 1 AND last_seen >= ?""", (since,)).fetchall()
        return [(r["match_key"], r["season"], r["league_short"], r["match_date"], json.loads(r["data_json"]), r["last_seen"]) for r in rows]
    finally:
        conn.close()


def archive_seasons() -> list:
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        rows = conn.execute("SELECT season, COUNT(*) AS n FROM match_archive WHERE season <> '' GROUP BY season ORDER BY season DESC").fetchall()
        return [{"season": r["season"], "matches": r["n"]} for r in rows]
    finally:
        conn.close()


def archive_counts() -> dict:
    """{(season, league code): results we hold}, for the season picker."""
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        rows = conn.execute("SELECT season, league_short, COUNT(*) AS n FROM match_archive WHERE played = 1 GROUP BY season, league_short").fetchall()
        return {(r["season"], r["league_short"]): r["n"] for r in rows}
    finally:
        conn.close()


def load_match_archive() -> list:
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        rows = conn.execute("SELECT match_key, data_json, first_seen FROM match_archive ORDER BY match_key").fetchall()
        return [{"match_key": r["match_key"], "data": json.loads(r["data_json"]), "first_seen": r["first_seen"]} for r in rows]
    finally:
        conn.close()


# ── Match status (postponed / abandoned / ...) ──

MATCH_STATUSES = ("postponed", "rescheduled", "suspended", "abandoned", "cancelled", "awarded")


def set_match_status(match_key: str, status: str, reason="", new_date="", minute=None,
                     home_score=None, away_score=None, note="", by="") -> None:
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        now = datetime.now().isoformat()
        detail = {"reason": reason, "new_date": new_date, "minute": minute,
                  "home_score": home_score, "away_score": away_score, "note": note}
        conn.execute("""
            INSERT INTO match_status (match_key, status, reason, new_date, minute, home_score, away_score, note, updated_at, updated_by)
            VALUES (?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(match_key) DO UPDATE SET status=excluded.status, reason=excluded.reason, new_date=excluded.new_date,
              minute=excluded.minute, home_score=excluded.home_score, away_score=excluded.away_score, note=excluded.note,
              updated_at=excluded.updated_at, updated_by=excluded.updated_by
        """, (match_key, status, reason, new_date, minute, home_score, away_score, note, now, by))
        conn.execute("INSERT INTO match_status_log (match_key, status, detail_json, at, by) VALUES (?,?,?,?,?)",
                     (match_key, status, json.dumps(detail), now, by))
        conn.commit()
    finally:
        conn.close()


def clear_match_status(match_key: str, by="") -> bool:
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        cur = conn.execute("DELETE FROM match_status WHERE match_key = ?", (match_key,))
        if cur.rowcount:
            conn.execute("INSERT INTO match_status_log (match_key, status, detail_json, at, by) VALUES (?,?,?,?,?)",
                         (match_key, "cleared", "", datetime.now().isoformat(), by))
        conn.commit()
        return bool(cur.rowcount)
    finally:
        conn.close()


def load_match_statuses() -> dict:
    """{match_key: {status, reason, new_date, minute, home_score, away_score, note, updated_at, updated_by}}"""
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        rows = conn.execute("SELECT * FROM match_status").fetchall()
        return {r["match_key"]: {k: r[k] for k in ("status", "reason", "new_date", "minute", "home_score", "away_score",
                                                  "note", "updated_at", "updated_by")} for r in rows}
    finally:
        conn.close()


def get_archived_match(match_key: str):
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        row = conn.execute("SELECT data_json FROM match_archive WHERE match_key = ?", (match_key,)).fetchone()
        return _shown(row["data_json"]) if row else None
    finally:
        conn.close()


def import_past_matches(items: list) -> dict:
    """Matches read from a finished KHU season (past_seasons.py). items =
    [(match_key, match)]. A match the archive does not have is added, filed
    under match["season"]. A match it already has keeps its score, teams and
    date; only blank details (venue, matchday, KHU link) are filled in.
    Returns {"added", "completed", "unchanged"}."""
    out = {"added": 0, "completed": 0, "unchanged": 0}
    if not items:
        return out
    _forget_archive()
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        now = datetime.now().isoformat()
        for key, m in items:
            date_key = key.rsplit("|", 1)[1]
            season = str(m.get("season") or date_key[:4])[:4]
            row = conn.execute("SELECT data_json FROM match_archive WHERE match_key = ?", (key,)).fetchone()
            if row is None:
                conn.execute("""INSERT INTO match_archive (match_key, league_short, season, match_date, home_team, away_team,
                                data_json, first_seen, last_seen, played) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                             (key, m.get("league_short", ""), season, date_key, m.get("home_team", ""),
                              m.get("away_team", ""), json.dumps(m, ensure_ascii=False), now, now,
                              1 if _HAS_SCORE(m) else 0))
                out["added"] += 1
                continue
            old = json.loads(row["data_json"])
            fill = {k: m[k] for k in ("venue", "matchday", "match_url", "khu_sid", "score_note")
                    if m.get(k) not in (None, "") and old.get(k) in (None, "")}
            if not fill:
                out["unchanged"] += 1
                continue
            old.update(fill)
            conn.execute("UPDATE match_archive SET data_json = ?, last_seen = ? WHERE match_key = ?",
                         (json.dumps(old, ensure_ascii=False), now, key))
            out["completed"] += 1
        conn.commit()
        return out
    finally:
        conn.close()


def sync_past_matches(season: str, items: list) -> int:
    """Bring the archive in step with one season kept in the repository (past_data.py). items = [(match_key, match)].
    Adds the matches it does not have, and updates or removes only rows those files brought earlier ("source":
    "past-data"), so correcting a file corrects the app. Rows from KHU's site or entered by hand keep everything but
    their season: KHU lists a few games of 2024 under 2023 as well. Returns how many rows changed."""
    want, changed = dict(items), 0
    _forget_archive()
    conn = get_connection()
    try:
        _ensure_archive_tables(conn)
        have = {r["match_key"]: json.loads(r["data_json"]) for r in
                conn.execute("SELECT match_key, data_json FROM match_archive WHERE season = ?", (season,)).fetchall()}
        ours = {k: m for k, m in have.items() if m.get("source") == "past-data"}
        missing = [k for k in want if k not in have]
        for i in range(0, len(missing), 200):
            some = missing[i:i + 200]
            for r in conn.execute(f"SELECT match_key FROM match_archive WHERE match_key IN ({','.join('?' * len(some))})", tuple(some)).fetchall():
                conn.execute("UPDATE match_archive SET season = ? WHERE match_key = ?", (season, r["match_key"]))
                have[r["match_key"]] = None
                changed += 1
        for key in ours.keys() - want.keys():
            conn.execute("DELETE FROM match_archive WHERE match_key = ?", (key,))
            changed += 1
        now = datetime.now().isoformat()
        for key, m in want.items():
            if key in have and (key not in ours or have[key] == m):
                continue
            if key in ours:
                conn.execute("DELETE FROM match_archive WHERE match_key = ?", (key,))
            conn.execute("""INSERT INTO match_archive (match_key, league_short, season, match_date, home_team, away_team,
                            data_json, first_seen, last_seen, played) VALUES (?,?,?,?,?,?,?,?,?,?)""",
                         (key, m["league_short"], season, key.rsplit("|", 1)[1], m["home_team"], m["away_team"],
                          json.dumps(m, ensure_ascii=False), now, now, 1 if _HAS_SCORE(m) else 0))
            changed += 1
        conn.commit()
        return changed
    finally:
        conn.close()


def import_match_archive(items: list) -> int:
    """For restores: items = [{match_key, data}]. Merged like a normal refresh."""
    return archive_matches([(i["match_key"], i["data"]) for i in items if i.get("match_key") and isinstance(i.get("data"), dict)])


def import_match_statuses(items: dict) -> int:
    n = 0
    for k, v in (items or {}).items():
        if isinstance(v, dict) and v.get("status") in MATCH_STATUSES:
            set_match_status(k, v["status"], v.get("reason", ""), v.get("new_date", ""), v.get("minute"),
                             v.get("home_score"), v.get("away_score"), v.get("note", ""), v.get("updated_by", "restore"))
            n += 1
    return n
