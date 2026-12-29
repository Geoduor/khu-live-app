"""
push.py — Web Push notification system for the KHU app, with
per-device Favorites/My Teams scoping.

Uses the standard Web Push Protocol (VAPID) — the same mechanism
used by real production PWAs (no native app store needed).

Flow:
  1. Frontend asks user for notification permission
  2. Browser generates a push subscription (endpoint + keys)
  3. Frontend sends that subscription to our backend -> stored in SQLite
  4. User taps stars next to the teams, players and matches they follow ->
     the list is attached to that SAME subscription (no login needed — this
     is the same pattern FotMob/SofaScore used before they added accounts)
  5. An alert goes only to subscriptions that follow one of the two teams,
     the match itself or the player it is about — not a global blast
"""

import json
import logging
import os
import sqlite3
from concurrent.futures import ThreadPoolExecutor

import dbconn
from pathlib import Path
from pywebpush import webpush, WebPushException
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

DB_PATH = Path(__file__).parent / "khu_cache.db"

# ══════════════════════════════════════════════════════
# VAPID KEYS — loaded from environment variables, never hardcoded
# ══════════════════════════════════════════════════════
# IMPORTANT — key format (this bit everyone the first time):
#
# py_vapid's Vapid02.from_string() does NOT accept a PEM-armored key
# (the "-----BEGIN PRIVATE KEY-----" block). It expects the RAW private
# key bytes, base64url-encoded, with no headers at all. Passing a PEM
# string produces a confusing "ASN.1 parsing error: invalid length"
# deep inside cryptography's DER parser — it looks like a corrupted
# key, but it's actually just the wrong format being handed in.
#
# VAPID_PRIVATE_KEY_RAW_B64URL should be exactly that: the 32-byte
# private key value, base64url-encoded, no padding, no PEM headers,
# no newlines. Generate a correct one with:
#
#   python -c "
#   from py_vapid import Vapid02
#   import base64
#   v = Vapid02(); v.generate_keys()
#   raw = v.private_key.private_numbers().private_value.to_bytes(32, 'big')
#   print(base64.urlsafe_b64encode(raw).decode().rstrip('='))
#   "

# Prefer the correctly named var; fall back to the historical Render name
# VAPID_PRIVATE_KEY_PEM (which still holds raw base64url, NOT a PEM block —
# see AGENT.md). Never pass a "-----BEGIN..." PEM string into py_vapid.
VAPID_PRIVATE_KEY_RAW_B64URL = (
    os.environ.get("VAPID_PRIVATE_KEY_RAW_B64URL", "").strip()
    or os.environ.get("VAPID_PRIVATE_KEY_PEM", "").strip()
)
VAPID_PUBLIC_KEY_B64URL = os.environ.get("VAPID_PUBLIC_KEY_B64URL", "").strip()
VAPID_CLAIMS = {
    "sub": f"mailto:{os.environ.get('VAPID_CONTACT_EMAIL', 'khu-app@example.com')}"
}

if VAPID_PRIVATE_KEY_RAW_B64URL.startswith("-----BEGIN"):
    logger.error(
        "VAPID private key looks like PEM. py_vapid needs raw base64url only — "
        "push notifications will fail until the key is regenerated in the correct format."
    )
    VAPID_PRIVATE_KEY_RAW_B64URL = ""

if not VAPID_PRIVATE_KEY_RAW_B64URL or not VAPID_PUBLIC_KEY_B64URL:
    logger.warning(
        "⚠️ VAPID keys not found in environment. Push notifications will not work. "
        "Copy env.example to .env and fill in real keys (VAPID_PRIVATE_KEY_RAW_B64URL)."
    )


def get_connection():
    return dbconn.connect(DB_PATH)


def init_push_table():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS push_subscriptions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            endpoint TEXT UNIQUE NOT NULL,
            subscription_json TEXT NOT NULL,
            favorite_teams_json TEXT NOT NULL DEFAULT '[]',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    # Migration safety: add the column if this is an existing DB from before
    # favorites were introduced (won't error if it already exists)
    try:
        cur.execute("ALTER TABLE push_subscriptions ADD COLUMN favorite_teams_json TEXT NOT NULL DEFAULT '[]'")
    except sqlite3.OperationalError:
        pass  # column already exists
    # Players and matches a device follows: {"players": [ids], "matches": [KHU match pages], "only": true once the
    # device follows, or has followed, anything (then it never falls back to alerts about every match),
    # "news": [topics of news_push.py]}.
    try:
        cur.execute("ALTER TABLE push_subscriptions ADD COLUMN follows_json TEXT NOT NULL DEFAULT '{}'")
    except sqlite3.OperationalError:
        pass  # column already exists
    # One row per match-day alert already sent (see matchday_push.py), so a
    # restart, the 2-minute quick look and the 15-minute refresh can
    # never send the same alert twice.
    cur.execute("""
        CREATE TABLE IF NOT EXISTS push_events (
            event_key TEXT PRIMARY KEY,
            sent_at TEXT DEFAULT CURRENT_TIMESTAMP
        )
    """)
    conn.commit()
    conn.close()
    logger.info("Push subscriptions table ready (with favorites support).")


def claim_event(event_key: str) -> bool:
    """Record that an alert is being sent. True only for the first caller:
    an alert already recorded returns False and must not be sent again."""
    conn = get_connection()
    try:
        cur = conn.cursor()
        cur.execute("INSERT OR IGNORE INTO push_events (event_key) VALUES (?)", (event_key[:500],))
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()


def was_claimed(event_key: str) -> bool:
    """Has this alert been sent?"""
    conn = get_connection()
    try:
        return conn.execute("SELECT 1 FROM push_events WHERE event_key = ?", (event_key[:500],)).fetchone() is not None
    finally:
        conn.close()


# Hard cap so nobody can fill the table (and make every live-match alert fan
# out to thousands of fake endpoints).
MAX_SUBSCRIPTIONS = 5000


def count_subscriptions() -> int:
    conn = get_connection()
    try:
        return conn.execute("SELECT COUNT(*) FROM push_subscriptions").fetchone()[0]
    finally:
        conn.close()


def has_subscription(endpoint: str) -> bool:
    conn = get_connection()
    try:
        return conn.execute("SELECT 1 FROM push_subscriptions WHERE endpoint = ?", (endpoint,)).fetchone() is not None
    finally:
        conn.close()


def save_subscription(subscription: dict, favorite_teams: list = None, follows: dict = None):
    """
    Store a browser's push subscription so we can notify it later.
    If favorite_teams is provided at subscribe time, the subscriber is
    immediately scoped to only those teams (Tier 2). Otherwise they
    default to receiving alerts for every KHU match (Tier 1 — broad),
    until they set favorites later via update_favorite_teams().
    follows: the players and matches they follow; None (an older app) leaves what is stored.
    """
    conn = get_connection()
    cur = conn.cursor()
    endpoint = subscription.get("endpoint")
    favorites_json = json.dumps(favorite_teams or [])
    try:
        cur.execute(
            """INSERT INTO push_subscriptions (endpoint, subscription_json, favorite_teams_json)
               VALUES (?, ?, ?)
               ON CONFLICT(endpoint) DO UPDATE SET
                 subscription_json = excluded.subscription_json,
                 favorite_teams_json = excluded.favorite_teams_json""",
            (endpoint, json.dumps(subscription), favorites_json),
        )
        if follows is not None:
            cur.execute("UPDATE push_subscriptions SET follows_json = ? WHERE endpoint = ?", (json.dumps(follows), endpoint))
        conn.commit()
        logger.info(f"Saved push subscription: {endpoint[:50]}... ({len(favorite_teams or [])} favorites)")
        return True
    finally:
        conn.close()


def remove_subscription(endpoint: str):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("DELETE FROM push_subscriptions WHERE endpoint = ?", (endpoint,))
    conn.commit()
    conn.close()


def get_all_subscriptions():
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM push_subscriptions")
    rows = cur.fetchall()
    conn.close()
    return [json.loads(row["subscription_json"]) for row in rows]


def update_favorite_teams(endpoint: str, team_urls: list, follows: dict = None):
    """
    Update the list of favorited team URLs for a given push subscription.
    team_urls is a list of real kenyahockeyunion.org team page URLs —
    the same team_url values already present in standings/match data —
    or the club's name where KHU gives it no page (20 clubs in 2026).
    Called whenever the user changes their favorites in the app UI.
    follows: see save_subscription.
    """
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(
        "UPDATE push_subscriptions SET favorite_teams_json = ? WHERE endpoint = ?",
        (json.dumps(team_urls), endpoint),
    )
    rows_affected = cur.rowcount
    if follows is not None:
        cur.execute("UPDATE push_subscriptions SET follows_json = ? WHERE endpoint = ?", (json.dumps(follows), endpoint))
    conn.commit()
    conn.close()
    return rows_affected > 0


def get_favorite_teams(endpoint: str) -> list:
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT favorite_teams_json FROM push_subscriptions WHERE endpoint = ?", (endpoint,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return []
    return json.loads(row["favorite_teams_json"])


HOUR = 3600


def send_notification_to_all(title: str, body: str, url: str = "/"):
    """
    Push a notification to EVERY subscribed browser, regardless of favorites.
    Used for global announcements only (e.g. "KHU season starts tomorrow").
    For match-specific alerts, use send_notification_to_favoriters instead.
    """
    subscriptions = get_all_subscriptions()
    return _send_to_subscription_list(subscriptions, title, body, url)


def follow_key(what: str) -> str:
    """One way of writing what is followed: a KHU page without the season part, or the name of a club without a page."""
    t = (what or "").strip().lower()
    return t.split("?")[0].rstrip("/").replace("://www.", "://") if t.startswith("http") else " ".join(t.split())


def _follows(row) -> dict:
    try:
        f = json.loads(row["follows_json"] or "{}")
        return f if isinstance(f, dict) else {}
    except (ValueError, TypeError):
        return {}


def followed_players() -> set:
    """Every player somebody follows, so that nothing is worked out for the others."""
    conn = get_connection()
    try:
        rows = conn.execute("SELECT follows_json FROM push_subscriptions WHERE follows_json <> '{}'").fetchall()
    finally:
        conn.close()
    return {p for r in rows for p in _follows(r).get("players") or []}


def send_notification_to_favoriters(team_urls: list, title: str, body: str, url: str = "/",
                                    tag: str = None, include_unscoped: bool = True, match=(), players=(),
                                    keep: int = HOUR, urgent: bool = True):
    """
    Push a notification ONLY to devices that have favorited one of the
    given teams. This is the scoped alert path used when a specific
    match goes LIVE — a Strathmore fan is not bothered by a National
    League SZ match involving teams they don't follow.
    team_urls: KHU team pages, or names of clubs without one. match: what the match is known by
    (KHU's page, our own page), for the devices that follow just that match. players: ids of one player's pages, for those who follow them.

    If a subscription has NO favorites set at all, we treat that as
    "notify me about everything" (matches the old global behavior for
    users who haven't picked favorites yet — avoids silently going quiet
    on users who just enabled push and haven't set up favorites).
    include_unscoped=False limits it to followers only (used for goal,
    full-time and kick-off alerts, which would be noise for everyone else).

    `tag` lets a later alert for the same match replace the earlier one on
    the device (e.g. the 2-1 goal alert replaces the 1-1 one).
    keep, urgent: see _send_to_subscription_list.
    """
    teams, match, players = {follow_key(t) for t in team_urls if t}, {follow_key(x) for x in match if x}, set(players)
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT * FROM push_subscriptions")
    rows = cur.fetchall()
    conn.close()

    targeted = []
    for row in rows:
        favorites, more = json.loads(row["favorite_teams_json"]), _follows(row)
        nothing = not (favorites or more.get("only") or more.get("players") or more.get("matches"))
        if ((nothing and include_unscoped) or any(follow_key(fav) in teams for fav in favorites)
                or any(follow_key(m) in match for m in more.get("matches") or []) or players & set(more.get("players") or [])):
            targeted.append(json.loads(row["subscription_json"]))

    return _send_to_subscription_list(targeted, title, body, url, tag=tag, keep=keep, urgent=urgent)


def send_to_topic(topic: str, title: str, body: str, url: str = "/", keep: int = 24 * HOUR):
    """An alert that is about no game (news_push.py), to the devices that asked for this topic. A later one replaces it."""
    conn = get_connection()
    try:
        rows = conn.execute("SELECT subscription_json, follows_json FROM push_subscriptions WHERE follows_json <> '{}'").fetchall()
    finally:
        conn.close()
    return _send_to_subscription_list([json.loads(r["subscription_json"]) for r in rows if topic in (_follows(r).get("news") or [])], title, body, url, tag=f"news-{topic}", keep=keep)


def is_known(endpoint: str) -> bool:
    conn = get_connection()
    try:
        return bool(conn.execute("SELECT 1 FROM push_subscriptions WHERE endpoint = ?", (endpoint,)).fetchone())
    finally:
        conn.close()


def send_to(endpoints: list, title: str, body: str, url: str, tag: str):
    """An alert to these devices only."""
    conn = get_connection()
    try:
        rows = [conn.execute("SELECT subscription_json FROM push_subscriptions WHERE endpoint = ?", (e,)).fetchone() for e in endpoints]
    finally:
        conn.close()
    return _send_to_subscription_list([json.loads(r["subscription_json"]) for r in rows if r], title, body, url, tag=tag)


def _send_one(sub: dict, payload: str, keep: int, headers: dict) -> str:
    """'sent', 'gone' (the device no longer has this subscription) or 'failed'."""
    try:
        webpush(subscription_info=sub, data=payload, vapid_private_key=VAPID_PRIVATE_KEY_RAW_B64URL, vapid_claims=dict(VAPID_CLAIMS),
                ttl=keep, headers=headers, timeout=10)
        return "sent"
    except WebPushException as e:
        logger.warning(f"Push failed for {sub.get('endpoint','?')[:50]}: {e}")
        return "gone" if e.response is not None and e.response.status_code in (404, 410) else "failed"
    except Exception as e:  # noqa: BLE001 - e.g. a push service that does not answer: the other devices still get theirs
        logger.warning(f"Push failed for {sub.get('endpoint','?')[:50]}: {type(e).__name__}")
        return "failed"


def _send_to_subscription_list(subscriptions: list, title: str, body: str, url: str, tag: str = None, keep: int = 24 * HOUR, urgent: bool = False):
    """keep: for how many seconds a phone that is asleep or offline should still get it. Without it the push services
    drop an alert that cannot be delivered at that very moment. urgent: wake a sleeping phone for it."""
    if not subscriptions:
        logger.info("No matching push subscriptions — skipping notification.")
        return {"sent": 0, "failed": 0}

    message = {"title": title, "body": body, "url": url}
    if tag:
        message["tag"] = tag
    payload = json.dumps(message)
    # Topic: of several alerts about one match that wait for a phone, only the last is delivered.
    headers = {"Urgency": "high" if urgent else "normal", **({"Topic": tag[:32]} if tag else {})}
    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda sub: _send_one(sub, payload, keep, headers), subscriptions))
    for sub, result in zip(subscriptions, results):
        if result == "gone":
            remove_subscription(sub.get("endpoint"))
    sent, failed = results.count("sent"), len(results) - results.count("sent")

    logger.info(f"Push notification sent: {sent} succeeded, {failed} failed")
    return {"sent": sent, "failed": failed}
