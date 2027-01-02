"""
KHU Backend — main.py
FastAPI server serving real Kenya Hockey Union data.

Strategy (matches how ESPN/SofaScore/FotMob handle unreliable upstream sources):
  1. On startup: load whatever is cached in SQLite INSTANTLY (no blank screen)
  2. Kick off a live scrape in the background
  3. If the scrape succeeds: update cache, serve fresh data
  4. If the scrape fails: keep serving the last-known-good cache,
     and tell the frontend exactly how stale it is
"""

from fastapi import FastAPI, HTTPException, UploadFile, File, Header, Query, Response, Request, BackgroundTasks
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from typing import Optional, List
from apscheduler.schedulers.background import BackgroundScheduler
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
import asyncio
import collections
import difflib
import functools
import ipaddress
import logging
import os
import json
import re
import secrets
import hmac
import hashlib
import tempfile
import copy
import time
import threading
from concurrent.futures import ThreadPoolExecutor

from scraper import (
    scrape_league_calendar,
    scrape_standings,
    scrape_match_detail,
    scrape_league_results_via_teams,
    correct_team_name,
    _parse_match_date,
    _group_and_sort_matches,
    match_calendar_date_key,
    team_loose_key,
    polite_delay,
    get_last_challenge_info,
    safe_get,
    is_allowed_khu_url,
    khu_session,
    where_to,
    LEAGUES,
    LEAGUE_DISPLAY_ORDER,
    HEADERS as SCRAPER_HEADERS,
)
from pdf_fixtures import _correct_pdf_team_name, parse_pdf_fixtures, merge_pdf_fixtures_into_scraped
import database as db
import dbconn
import tournaments as tn
import tournament_ingest as ti
import fih_feed
import fan_votes
import predictions as _pred
import fantasy as _fantasy
import news_push
import weather as _weather
import ground as _ground
import playoffs as _po
import africa_clubs
import kenya as _kenya
import sheet_feed
import officials
import rankings
import tms_feed
import tms_games
import tms_new
import tms_pages
import yt_highlights
import league_seasons as _lseasons
import match_centre
import push
import matchday_push
import pictures

# league_short (e.g. "PLM") -> that league's full LEAGUES entry —
# built once here since several places (manual results, admin
# endpoints) need to go from a short code back to the full league
# name/key, and LEAGUES itself is keyed the other way around.
LEAGUES_BY_SHORT = {league["short"]: {**league, "key": key} for key, league in LEAGUES.items()}


def _year_of(league_short: str) -> str:
    """The year of the season a league shows. Leagues go on to the next one separately (league_seasons.py)."""
    if (league_short or "").upper() == _po.SHORT:
        return _playoff_season()
    return (LEAGUES_BY_SHORT.get((league_short or "").upper()) or {}).get("year") or _seo.current_year(LEAGUES)


def _started(rows: list) -> bool:
    """Has anybody played in this table? A new season begins with a table of zeros, in which nobody leads."""
    return any(str(r.get(k) or "0") != "0" for r in rows for k in ("played", "points"))


def _season_of(m: dict) -> str:
    """The season a game is filed under: the one its league shows, or for a game from before that one began, the one
    before. A season can end in the next year, so it is not always the year of the game; it is never a later one."""
    short, day = (m.get("league_short") or "").upper(), match_calendar_date_key(m.get("date", ""))
    lg = LEAGUES_BY_SHORT.get(short) or {}
    if short == _po.SHORT and _po.season_of(day):
        return _po.season_of(day)
    if not lg or not day:
        return lg.get("year") or day[:4]
    return min(lg["before"] if day < (lg.get("since") or "") else lg["year"], day[:4])

# Session for fetching pictures and news from kenyahockeyunion.org
_KHU_SCRAPER = khu_session()

# Shared-secret gate for the PDF-upload admin endpoint. Set this in
# your .env / Render environment — never hardcode a real value here.
# If unset, the endpoint refuses all requests (fails closed, not open).
ADMIN_TOKEN = os.environ.get("ADMIN_TOKEN", "")
# Human-memorable credentials for POST /api/admin/login — separate from
# ADMIN_TOKEN itself. The token is long/random and meant for machines
# (API calls, curl); these are what a person actually types into the
# admin.html login screen. On success, login hands back the real
# ADMIN_TOKEN for the browser to use on every subsequent request —
# every existing x_admin_token check below is completely unchanged,
# this just adds a human-friendly way to obtain that token instead of
# copy-pasting the raw secret into a visible input field.
ADMIN_USERNAME = os.environ.get("ADMIN_USERNAME", "")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "")


ADMIN_SESSION_TTL_SECONDS = 8 * 60 * 60  # browser admin sessions last 8 hours


def _sign_admin_session(expires_at: int) -> str:
    return hmac.new(ADMIN_TOKEN.encode("utf-8"), f"admin-session|{expires_at}".encode("utf-8"),
                    hashlib.sha256).hexdigest()


def _make_admin_session() -> str:
    """Short-lived signed token for the admin web page. The browser only ever
    holds THIS, never the permanent master ADMIN_TOKEN, so a stolen browser
    token stops working after 8 hours (or the moment ADMIN_TOKEN is changed)."""
    exp = int(time.time()) + ADMIN_SESSION_TTL_SECONDS
    return f"s1.{exp}.{_sign_admin_session(exp)}"


def _valid_admin_session(token: str) -> bool:
    try:
        ver, exp_s, sig = (token or "").split(".", 2)
        exp = int(exp_s)
    except ValueError:
        return False
    if ver != "s1" or exp < time.time() or not ADMIN_TOKEN:
        return False
    return secrets.compare_digest(sig.encode("utf-8"), _sign_admin_session(exp).encode("utf-8"))


def _is_admin(x_admin_token: str) -> bool:
    """Constant-time check of the master token OR a valid signed admin
    session (fails closed if ADMIN_TOKEN is unset)."""
    if not ADMIN_TOKEN:
        return False
    tok = x_admin_token or ""
    return secrets.compare_digest(tok.encode("utf-8"), ADMIN_TOKEN.encode("utf-8")) or _valid_admin_session(tok)


# ── Login brute-force throttle (in-memory, per client IP) ──
_LOGIN_MAX_FAILS = 5
_LOGIN_WINDOW_SECONDS = 15 * 60
_login_failures: dict = {}


# How many reverse proxies sit in front of this app (Render adds one). The
# client-supplied part of X-Forwarded-For is everything LEFT of the entries our
# own proxies appended, so we take the entry that many hops from the RIGHT —
# taking the first one (as before) let an attacker dodge every lockout by
# sending a made-up "X-Forwarded-For: <random>" header with each request.
TRUSTED_PROXY_HOPS = int(os.environ.get("TRUSTED_PROXY_HOPS", "1"))


EDGE_KEY = os.environ.get("EDGE_KEY", "")


def _from_edge(request: Request) -> bool:
    """True when the request carries our Cloudflare Worker's secret key (only the Worker knows it)."""
    return bool(EDGE_KEY) and secrets.compare_digest((request.headers.get("x-edge-key", "")).encode("utf-8"), EDGE_KEY.encode("utf-8"))


def _ip_bucket(ip: str) -> str:
    """One key per connection owner. A single home or attacker connection is handed a whole IPv6 /64 (billions of
    addresses); counting each address separately let one person dodge every lockout and rate limit by rotating
    addresses. So an IPv6 address is reduced to its /64, and IPv4-mapped IPv6 to the plain IPv4 address."""
    try:
        a = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return ip
    if a.version == 6:
        if a.ipv4_mapped:
            return str(a.ipv4_mapped)
        return str(ipaddress.ip_network(f"{a}/64", strict=False))
    return str(a)


def _client_ip(request: Request) -> str:
    if _from_edge(request):  # the Worker saw the real visitor address; nobody else can set this header
        try:
            return _ip_bucket(str(ipaddress.ip_address(request.headers.get("x-edge-client-ip", "").strip())))
        except ValueError:
            pass
    fwd = request.headers.get("x-forwarded-for", "")
    if fwd:
        parts = [p.strip() for p in fwd.split(",") if p.strip()]
        if parts:
            return _ip_bucket(parts[-min(TRUSTED_PROXY_HOPS, len(parts))])
    return _ip_bucket(request.client.host) if request.client else "unknown"


# ── Generic per-IP rate limiter (in-memory, fixed sliding window) ──
_rate_hits: dict = {}
_RATE_MAX_KEYS = 20000
# Whoever comes through the website (khulive.co.ke/api/...) shares one of Vercel's few addresses; the Worker says so and
# lets no more than 300 requests a minute of such an address through. A limit meant for one visitor is this much higher then.
SHARED_TIMES = 3


def _rate_limit(request: Request, bucket: str, limit: int, window_seconds: int = 60, count: bool = True):
    """Raise 429 if this client already made `limit` calls to `bucket` in the window. count False: this call is not one of them."""
    if _from_edge(request) and request.headers.get("x-edge-shared") == "1":
        limit *= SHARED_TIMES
    now = time.time()
    key = (bucket, window_seconds, _client_ip(request))
    hits = [t for t in _rate_hits.get(key, []) if now - t < window_seconds]
    if len(hits) >= limit:
        _rate_hits[key] = hits
        raise HTTPException(status_code=429, detail="Too many requests — slow down and try again shortly.",
                            headers={"Retry-After": str(window_seconds)})
    if not count:
        return
    hits.append(now)
    _rate_hits[key] = hits
    if len(_rate_hits) > _RATE_MAX_KEYS:  # never grow without bound. Each counter goes when its own window is over
        for k in [k for k, v in list(_rate_hits.items()) if not v or now - v[-1] > k[1]][:5000]:
            _rate_hits.pop(k, None)
        while len(_rate_hits) > _RATE_MAX_KEYS:
            _rate_hits.pop(next(iter(_rate_hits)))


def _login_check_allowed(ip: str, extra_key: str = "", extra_max: int = 0):
    now = time.time()
    fails = [t for t in _login_failures.get(ip, []) if now - t < _LOGIN_WINDOW_SECONDS]
    _login_store(ip, fails)
    if extra_key:  # per-account / global cap so a botnet can't brute-force across many IPs
        efails = [t for t in _login_failures.get(extra_key, []) if now - t < _LOGIN_WINDOW_SECONDS]
        _login_store(extra_key, efails)
        if len(efails) >= extra_max:
            raise HTTPException(status_code=429, detail="Too many failed login attempts. Try again in 15 minutes.")
    if len(fails) >= _LOGIN_MAX_FAILS:
        raise HTTPException(status_code=429, detail="Too many failed login attempts. Try again in 15 minutes.")


def _login_store(key: str, fails: list):
    """Keep a key only while it has live failures: merely *checking* an address must not add a table entry
    (otherwise junk addresses fill the table and push real lockout counters out of it)."""
    if fails:
        _login_failures[key] = fails
    else:
        _login_failures.pop(key, None)


_LOGIN_MAX_KEYS = 20000
_LOGIN_PROTECTED_PREFIXES = ("admin:", "agent:")


def _login_record_failure(ip: str, *extra_keys: str):
    for k in (ip,) + extra_keys:
        _login_failures.setdefault(k, []).append(time.time())
    if len(_login_failures) > _LOGIN_MAX_KEYS:
        now = time.time()
        for k in [k for k, v in _login_failures.items() if not v or now - v[-1] > _LOGIN_WINDOW_SECONDS]:
            _login_failures.pop(k, None)  # expired entries go first
        # Still full: drop address entries before account entries, oldest first, and never the admin counter.
        # (The old code dropped the oldest key of any kind, which an attacker could arrange to be the admin lockout.)
        for protected in (False, True):
            while len(_login_failures) > _LOGIN_MAX_KEYS:
                victim = next((k for k in _login_failures
                               if k != "admin:global" and k.startswith(_LOGIN_PROTECTED_PREFIXES) == protected), None)
                if victim is None:
                    break
                _login_failures.pop(victim, None)


def _authorize_writer(x_admin_token: str = "", x_agent_token: str = "") -> str:
    """
    Shared auth check for anything that adds/edits a manual result:
    accepts EITHER the master ADMIN_TOKEN (that's you) OR a valid,
    still-active agent session token. Returns a display name to
    attribute the write to ("Admin", or the agent's real name) — never
    raises silently, always either returns a name or raises 401.
    Checked fresh on every request (via db.verify_agent_session), so
    deactivating an agent takes effect immediately, not just for their
    next login.
    """
    if _is_admin(x_admin_token):
        return "Admin"
    if x_agent_token:
        session = db.verify_agent_session(x_agent_token)
        if session:
            return session["display_name"]
    raise HTTPException(status_code=401, detail="Missing or invalid admin token / agent session.")


class PushKeys(BaseModel):
    p256dh: str
    auth: str


class ScorerInput(BaseModel):
    """One goal, attributed to a player on either side of a manually-
    entered result. 'team' is "home" or "away" — matching whichever
    side that player's team occupies in THIS match, not a fixed team
    identity, since the same team can be home in one match and away in
    another."""
    team: str = Field(max_length=10)  # "home" | "away"
    player_name: str = Field(max_length=80)
    minute: Optional[int] = Field(default=None, ge=0, le=200)


class CardInput(BaseModel):
    """One disciplinary card in a manually-entered result. Field hockey
    uses three card colors (unlike football's two) — green (temporary
    warning), yellow (temporary suspension), and red (permanent
    ejection) — validated against exactly these three, never guessed
    at a fourth."""
    team: str = Field(max_length=10)  # "home" | "away"
    player_name: str = Field(max_length=80)
    card_type: str = Field(max_length=10)  # "green" | "yellow" | "red"
    minute: Optional[int] = Field(default=None, ge=0, le=200)


class ManualResultInput(BaseModel):
    """
    A human-entered match result — fills a gap the live scraper hasn't
    (or can't) confirm yet. league_short must be one of the real KHU
    league codes (PLM, PLW, SLM, SLW, NLM-EZ, NLM-CZ, NLM-WZ, NLM-SZ) —
    validated against LEAGUES below, never guessed. date should be
    "YYYY-MM-DD HH:MM" to match every other date format already used
    across this app. scorers/cards are optional. team_url fields are
    sent by admin/agent so the backend can find the exact cached team
    row by URL first (more reliable than name matching alone).
    """
    league_short: str = Field(max_length=20)
    home_team: str = Field(max_length=120)
    away_team: str = Field(max_length=120)
    home_team_url: Optional[str] = Field(default="", max_length=500)
    away_team_url: Optional[str] = Field(default="", max_length=500)
    home_score: int = Field(ge=0, le=99)
    away_score: int = Field(ge=0, le=99)
    walkover: str = Field(default="", pattern="^(home|away)?$")  # who was given the win: always 5-0. Scorers and cards of a game that began can go along
    date: str = Field(max_length=32)
    venue: Optional[str] = Field(default="", max_length=120)
    scorers: Optional[List[ScorerInput]] = Field(default=[], max_length=40)
    cards: Optional[List[CardInput]] = Field(default=[], max_length=40)
    replace: bool = False  # yes, take the place of what somebody has entered for this game before


class AgentCreateInput(BaseModel):
    username: str = Field(max_length=40)
    password: str = Field(max_length=128)
    display_name: str = Field(max_length=60)


class AgentLoginInput(BaseModel):
    username: str = Field(max_length=80)
    password: str = Field(max_length=128)


class TeamStatsInput(BaseModel):
    """
    A correction to one team's standings row. Every field is optional —
    submit only the ones you're actually correcting (e.g. just `points`
    to fix one wrong number); anything left as None keeps the live-
    scraped value untouched. `form` is a list of 'W'/'D'/'L' strings,
    most recent last, matching the format already used everywhere else
    (see scraper.py's parse_standings_table).
    """
    league_short: str = Field(max_length=20)
    team_name: str = Field(max_length=120)
    played: Optional[int] = None
    won: Optional[int] = None
    drawn: Optional[int] = None
    lost: Optional[int] = None
    goals_for: Optional[int] = None
    goals_against: Optional[int] = None
    goal_diff: Optional[int] = None
    points: Optional[int] = None
    form: Optional[List[str]] = Field(default=None, max_length=12)


class PlayerStatsInput(BaseModel):
    """
    A player's season-to-date stat line. KHU's site doesn't publish
    individual player statistics at all, so this isn't correcting a
    scraper gap — it's tracking something that only exists here.
    Resubmitting the same league/team/player upserts (replaces the
    whole line), so send the new total each time, not a delta.
    """
    league_short: str = Field(max_length=20)
    team_name: str = Field(max_length=120)
    player_name: str = Field(max_length=80)
    goals: Optional[int] = 0
    appearances: Optional[int] = 0
    yellow_cards: Optional[int] = 0
    red_cards: Optional[int] = 0
    green_cards: Optional[int] = 0


class PushSubscription(BaseModel):
    endpoint: str
    keys: PushKeys
    expirationTime: Optional[float] = None

import playerprofiles as _pp
import khusquads as _khusquads
import shop as _shop
import mpesa as _mpesa

logging.basicConfig(level=logging.INFO)
logging.getLogger("apscheduler.executors.default").setLevel(logging.WARNING)  # two lines for every job, and one runs every 5 seconds
logger = logging.getLogger(__name__)

_DOCS_ON = os.environ.get("KHU_ENABLE_DOCS") == "1"
app = FastAPI(
    title="Kenya Hockey Union API",
    description="Real-time data from kenyahockeyunion.org, with persistent local caching",
    version="1.1.0",
    # Interactive docs list every admin route — off unless explicitly enabled.
    docs_url="/docs" if _DOCS_ON else None,
    redoc_url="/redoc" if _DOCS_ON else None,
    openapi_url="/openapi.json" if _DOCS_ON else None,
)


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    # When the Cloudflare Worker is switched on (EDGE_KEY set), only it may reach the API: this stops anyone
    # bypassing its flood and password-guessing protection by calling the Render address directly. Safaricom's
    # secret-URL callback and the health check stay open as a fallback.
    if EDGE_KEY and request.url.path.startswith("/api/") and request.method != "OPTIONS" \
            and not request.url.path.startswith("/api/shop/mpesa/callback/") and request.url.path != "/api/health" and not _from_edge(request):
        return JSONResponse(status_code=403, content={"detail": "Use the official app address."}, headers={"X-Content-Type-Options": "nosniff"})
    resp = await call_next(request)
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if request.url.path.startswith(("/api/admin", "/api/ground")) or request.headers.get("x-player") or request.url.path.endswith("login"):
        resp.headers["Cache-Control"] = "no-store"
    if request.method not in ("GET", "HEAD", "OPTIONS") and request.url.path.startswith("/api/admin") and resp.status_code < 400:
        pictures.clear()  # a photo or a product may just have been changed, hidden or taken away
    return resp

# ── Request size limits (before anything is read into memory) ──
# Without these, anyone could POST a gigabyte to a public address and exhaust the server's memory or CPU.
PUBLIC_BODY_LIMIT = 128 * 1024             # fans: orders, votes, analytics, push sign-ups (the longest lists of teams and matches are about 50 KB)
STAFF_BODY_LIMIT = 1 * 1024 * 1024         # agents: results, player photos (at most 420,000 characters)
ADMIN_BODY_LIMIT = 30 * 1024 * 1024        # a signed-in admin: backups, PDFs


def _body_limit(scope) -> int:
    """How much this request may carry. The address alone used to decide, so a stranger could send 30 MB to any
    /api/admin/ address, and all of it was read and parsed before anybody looked at the login."""
    if not scope.get("path", "").startswith("/api/admin"):
        return PUBLIC_BODY_LIMIT
    token = next((v.decode("latin-1") for k, v in scope.get("headers", []) if k == b"x-admin-token"), "")
    return ADMIN_BODY_LIMIT if _is_admin(token) else STAFF_BODY_LIMIT


class _BodyLimitMiddleware:
    """Pure ASGI wrapper: refuses oversize bodies by Content-Length, and also counts bytes for chunked uploads
    (reading stops the moment the limit is passed, so memory stays bounded; the visitor gets a clean 413)."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS"):
            return await self.app(scope, receive, send)
        limit = _body_limit(scope)

        async def refuse():
            body = b'{"detail":"That request is too large."}'
            await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()), (b"x-content-type-options", b"nosniff")]})
            await send({"type": "http.response.body", "body": body})

        for k, v in scope.get("headers", []):
            if k == b"content-length":
                try:
                    if int(v) > limit:
                        return await refuse()
                except ValueError:
                    return await refuse()
        state = {"seen": 0, "over": False}

        async def limited_receive():
            if state["over"]:
                return {"type": "http.disconnect"}
            msg = await receive()
            if msg["type"] == "http.request":
                state["seen"] += len(msg.get("body", b""))
                if state["seen"] > limit:
                    state["over"] = True
                    return {"type": "http.disconnect"}
            return msg

        async def guarded_send(msg):
            if not state["over"]:  # once over the limit, whatever the app says is replaced by our 413
                await send(msg)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except Exception:
            if not state["over"]:
                raise  # a genuine error: leave it to the normal handlers
        finally:
            if state["over"]:
                await refuse()


app.add_middleware(_BodyLimitMiddleware)


@app.exception_handler(RequestValidationError)
async def _refused_request(request: Request, exc: RequestValidationError):
    """422: what is wrong with a request, without repeating it. FastAPI's own answer repeats the whole request once for
    every mistake in it, and works on that where everybody's requests are served: a single 0.9 MB of junk, with no
    login, stopped the whole app for 10 to 19 seconds."""
    return JSONResponse(status_code=422, content={"detail": [{"type": x["type"], "loc": list(x["loc"]), "msg": x["msg"]} for x in exc.errors()[:20]]})

# CORS origins: locally we allow everything for convenience. In production
# (Render), set ALLOWED_ORIGINS to your real Vercel URL(s), comma-separated,
# e.g. "https://khulive.co.ke,https://www.khulive.co.ke,https://khu-live-app.vercel.app"
_allowed_origins_env = os.environ.get("ALLOWED_ORIGINS", "")
allowed_origins = (
    [o.strip() for o in _allowed_origins_env.split(",") if o.strip()]
    if _allowed_origins_env
    else (
        # On Render (it sets RENDER=true) never fall back to "any website":
        # a forgotten variable must fail closed, not open.
        ["https://khulive.co.ke", "https://www.khulive.co.ke", "https://khu-live-app.vercel.app"] if os.environ.get("RENDER")
        else ["*"]  # local dev fallback only
    )
)

if "*" in allowed_origins:
    logger.warning("ALLOWED_ORIGINS is not set — CORS is open to every website. Set it in production.")
if os.environ.get("RENDER") and not os.environ.get("EDGE_KEY"):
    # Without EDGE_KEY anyone can call this server directly and skip the Worker's flood and password-guess limits.
    logger.warning("EDGE_KEY is not set on Render — the API accepts direct traffic and the Cloudflare Worker's protection can be bypassed.")
app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_credentials=False,  # auth uses headers, never cookies
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "x-admin-token", "x-agent-token", "x-turnstile-token", "x-score-key", "x-player"],
)

# ── In-memory mirror of the DB cache, for fast reads ──
cache = {
    "standings": {},           # league_key -> data dict
    "fixtures_results": None,
    "last_refresh_attempt": None,
    "last_refresh_success": None,
    "status": "starting",
}

STALE_THRESHOLD_SECONDS = 60 * 30  # 30 minutes

# How often the background refresh runs. Env-tunable
# (KHU_REFRESH_INTERVAL_MINUTES) so the scrape cadence can be slowed —
# e.g. while KHU's host is serving bot-verification interstitials, or on
# a day its server is struggling — without a code change.
REFRESH_INTERVAL_MINUTES = int(os.environ.get("KHU_REFRESH_INTERVAL_MINUTES", "15"))

# Path to the git-committed PDF fixtures seed — see export_pdf_seed
# endpoint and seed_pdf_fixtures_from_file() below for the full story.
PDF_SEED_PATH = os.path.join(os.path.dirname(__file__), "pdf_fixtures_seed.json")


def seed_pdf_fixtures_from_file():
    """
    Reload PDF-sourced fixtures from backend/pdf_fixtures_seed.json (if
    it exists) into pdf_fixtures_store on every startup.

    WHY: Render's free tier wipes the local SQLite file on every cold
    start after inactivity (ephemeral filesystem — confirmed in Render's
    own docs). Without this, every spin-down/spin-up cycle would silently
    lose all PDF-uploaded fixtures, forcing a re-upload via curl every
    single time. This file, by contrast, is part of the deployed CODE
    (checked into git), so it survives every restart/redeploy — this
    function just re-populates the (freshly wiped) database from it on
    boot. Safe to call even if the file doesn't exist yet (first-ever
    deploy, or before any PDF has been uploaded) — it just does nothing.
    """
    if not os.path.exists(PDF_SEED_PATH):
        logger.info("No pdf_fixtures_seed.json found — skipping PDF fixture seed (none uploaded yet, or not exported).")
        return

    try:
        with open(PDF_SEED_PATH, "r") as f:
            seed_data = json.load(f)
        matches = seed_data.get("matches", [])
        if matches:
            db.save_pdf_fixtures(matches, source_file="pdf_fixtures_seed.json", all_of_them=True)
            logger.info(f"Re-seeded {len(matches)} PDF fixture(s) from pdf_fixtures_seed.json (survives Render's ephemeral filesystem)")
    except Exception as e:
        logger.error(f"Failed to load pdf_fixtures_seed.json: {e}")


# Same git-committed-seed pattern as PDF fixtures, for manually-entered
# results — see MANUAL_RESULTS_SEED_PATH's loader docstring below.
MANUAL_RESULTS_SEED_PATH = os.path.join(os.path.dirname(__file__), "manual_results_seed.json")


def seed_manual_results_from_file():
    """
    Reload manually-entered results from backend/manual_results_seed.json
    (if it exists) into manual_results_store on every startup — same
    reasoning as seed_pdf_fixtures_from_file(): Render's free tier wipes
    local SQLite on every cold start, so anything that should survive
    permanently needs to also live in a git-committed file, not just
    the database. Run the admin export endpoint after adding/editing
    results, save its output over this file, and commit it, to make
    manual entries durable across every future restart.
    """
    if not os.path.exists(MANUAL_RESULTS_SEED_PATH):
        logger.info("No manual_results_seed.json found — skipping manual results seed (none entered yet, or not exported).")
        return

    try:
        with open(MANUAL_RESULTS_SEED_PATH, "r") as f:
            seed_data = json.load(f)
        results = seed_data.get("results", [])
        for r in results:
            db.save_manual_result(r)
        if results:
            logger.info(f"Re-seeded {len(results)} manual result(s) from manual_results_seed.json")
    except Exception as e:
        logger.error(f"Failed to load manual_results_seed.json: {e}")


def seed_agents_from_env():
    """
    Restore agent accounts after a Render cold start (the SQLite file —
    and with it the agents table — is wiped). The accounts are stored as
    already-hashed records in the AGENTS_SEED environment variable (set it
    in the Render dashboard; get the value from GET /api/admin/agents/
    export-seed). Deliberately an env var, NOT a file in git: this repo is
    public and these are password hashes. Existing usernames are never
    overwritten, so a live account always wins over the seed.
    """
    raw = os.environ.get("AGENTS_SEED", "").strip()
    if not raw:
        logger.info("No AGENTS_SEED env var — agent accounts are not restored on cold start.")
        return
    try:
        agents = json.loads(raw)
        added = db.import_agents_raw(agents)
        logger.info(f"Restored {added} agent account(s) from AGENTS_SEED")
    except Exception as e:
        logger.error(f"Failed to load AGENTS_SEED: {e}")


TOURNAMENTS_SEED_PATH = os.path.join(os.path.dirname(__file__), "tournaments_seed.json")


def seed_tournaments_from_file():
    """Reload tournaments + their matches from backend/tournaments_seed.json
    after a Render cold start (same pattern as the other seed files).
    Existing rows are never overwritten."""
    db.init_tournament_tables()
    if not os.path.exists(TOURNAMENTS_SEED_PATH):
        logger.info("No tournaments_seed.json found — skipping (none created yet, or not exported).")
        return
    try:
        with open(TOURNAMENTS_SEED_PATH, "r") as f:
            seed = json.load(f)
        added = db.import_tournaments_seed(seed.get("tournaments", []), seed.get("matches", []), seed.get("retired_tournament_ids", []))
        logger.info(f"Re-seeded {added} tournament(s) from tournaments_seed.json")
    except Exception as e:
        logger.error(f"Failed to load tournaments_seed.json: {e}")


def add_past_data():
    """Bring the older seasons kept in backend/past_data/ into the database (past_data.py)."""
    try:
        done = _pdata.apply(db)
        if done["tables"] or done["matches"]:
            logger.info(f"Past seasons: {done['tables']} league table(s) and {done['matches']} result(s) added or corrected")
            _season_index["at"] = 0
            _th.refresh(db.load_played_archive)
    except Exception as e:  # noqa: BLE001 — older seasons must never stop the server
        logger.error(f"Past seasons could not be added: {type(e).__name__}: {e}")


TEAM_STATS_SEED_PATH = os.path.join(os.path.dirname(__file__), "team_stats_seed.json")
PLAYER_STATS_SEED_PATH = os.path.join(os.path.dirname(__file__), "player_stats_seed.json")


def seed_team_stats_from_file():
    """Same git-committed-seed pattern as manual results, for team-stat
    corrections — see seed_manual_results_from_file's docstring."""
    if not os.path.exists(TEAM_STATS_SEED_PATH):
        logger.info("No team_stats_seed.json found — skipping (none entered yet, or not exported).")
        return
    try:
        with open(TEAM_STATS_SEED_PATH, "r") as f:
            seed_data = json.load(f)
        for s in seed_data.get("stats", []):
            fields = {k: v for k, v in s.items() if k not in ("league_short", "team_name", "stat_key")}
            db.save_team_stats(s["league_short"], s["team_name"], fields)
        if seed_data.get("stats"):
            logger.info(f"Re-seeded {len(seed_data['stats'])} team-stat correction(s) from team_stats_seed.json")
    except Exception as e:
        logger.error(f"Failed to load team_stats_seed.json: {e}")


def seed_player_stats_from_file():
    """Same git-committed-seed pattern, for player stats."""
    if not os.path.exists(PLAYER_STATS_SEED_PATH):
        logger.info("No player_stats_seed.json found — skipping (none entered yet, or not exported).")
        return
    try:
        with open(PLAYER_STATS_SEED_PATH, "r") as f:
            seed_data = json.load(f)
        for p in seed_data.get("players", []):
            fields = {k: v for k, v in p.items() if k not in ("league_short", "team_name", "player_name", "stat_key")}
            db.save_player_stats(p["league_short"], p["team_name"], p["player_name"], fields)
        if seed_data.get("players"):
            logger.info(f"Re-seeded {len(seed_data['players'])} player stat line(s) from player_stats_seed.json")
    except Exception as e:
        logger.error(f"Failed to load player_stats_seed.json: {e}")


def merge_manual_results_into_scraped(scraped_results: list, manual_results: list) -> list:
    """
    Merge manually-entered results into an already-scraped results list.
    Same "whichever source has it first wins, the other just fills
    gaps" rule as merge_pdf_fixtures_into_scraped — a manual result is
    only added if there's no live-scraped result for that same match
    already; the live scrape is never overwritten by a manual entry
    once it exists in this refresh's scraped output.
    """
    def sig(r):
        # match_calendar_date_key normalizes BOTH date formats this app
        # uses — live scrapes emit "DD-MM-YYYY", manual entries and PDF
        # fixtures use "YYYY-MM-DD" — so the same kickoff matches either
        # way. A raw [:10] prefix would treat the same match as two
        # different ones and silently duplicate it.
        return (
            r.get("league_short", "").strip().upper(),
            r.get("home_team", "").strip().lower(),
            r.get("away_team", "").strip().lower(),
            match_calendar_date_key(r.get("date", "")),
        )

    existing_sigs = {sig(r) for r in scraped_results}

    merged = list(scraped_results)
    added = 0
    for r in manual_results:
        if sig(r) in existing_sigs:
            continue
        entry = dict(r)
        entry.pop("match_key", None)  # internal admin-UI field, not part of the match schema
        entry.pop("entered_by", None)  # the agent's own name: for the staff pages, which read it from the stored result
        entry.setdefault("matchday", "")
        entry.setdefault("home_team_url", "")
        entry.setdefault("home_logo_url", "")
        entry.setdefault("away_team_url", "")
        entry.setdefault("away_logo_url", "")
        entry.setdefault("state", "FT")
        entry.setdefault("match_url", "")
        entry.setdefault("venue", "")
        entry.setdefault("scorers", [])
        entry.setdefault("cards", [])
        entry["source"] = "manual"
        short = entry.get("league_short", "").upper()
        league = _po.LEAGUE if short == _po.SHORT else LEAGUES_BY_SHORT.get(short)
        entry["league"] = league["name"] if league else entry.get("league_short", "")
        merged.append(entry)
        added += 1

    if added:
        logger.info(f"Merged {added} new manual result(s) ({len(manual_results) - added} were already covered by the live scrape)")
    return merged


def _normalize_team_name(name: str) -> str:
    """Loose match key for logo lookups — lowercase, collapse whitespace,
    normalize dash variants. KHU's site inconsistently uses a hyphen
    ("USIU-A") in some views and an en-dash with spaces ("USIU – A") in
    others for the exact same team, so dash variants are folded together
    here. Deliberately simple otherwise (no fuzzy matching) so we only
    ever backfill a logo when we're confident it's the same team, never
    a guess."""
    n = " ".join((name or "").lower().split())  # first, so that the search below never meets a long row of spaces
    n = n.replace("\u2013", "-").replace("\u2014", "-")  # en-dash, em-dash -> hyphen
    return re.sub(r" ?- ?", "-", n)  # "usiu - a" -> "usiu-a"


# Known cases where KHU's OWN SITE displays a different name for the
# same team depending on which page you're on — e.g. the standings
# table shows the short club nickname ("Warriors"), while the fixtures/
# calendar view shows the fuller registered name ("Butali Warriors").
# This isn't a scraper bug to "fix" (both are real, KHU-published
# names) — it's a genuine site inconsistency, so it's handled here as a
# curated list rather than guessed at automatically. Each inner set is
# a group of interchangeable names for one team; add a new group
# whenever this same short-name/long-name split turns up for another
# club.
LOGO_NAME_ALIAS_GROUPS = [
    {"warriors", "butali warriors"},
]


def _alias_group_for(normalized_name: str) -> set:
    """Every normalized name known to refer to the same team as the
    given one, including itself. Returns just {normalized_name} if it's
    not part of any known alias group."""
    for group in LOGO_NAME_ALIAS_GROUPS:
        if normalized_name in group:
            return group
    return {normalized_name}


def build_team_logo_lookup() -> dict:
    """
    Build a {normalized_team_name: logo_url} map from whatever standings
    data is currently cached. Standings scrapes reliably carry each
    team's real logo URL (see scraper.parse_standings_table) — fixtures
    and results scrapes sometimes don't (JoomSport's calendar view uses
    a different HTML structure than its standings table), and PDF-sourced
    fixtures never carry a logo at all (PDFs don't have one to extract).
    This lookup lets us fill those gaps with the real logo we already
    have on file for that team, rather than leaving it blank or showing
    a broken image icon.

    Every known alias for a team (see LOGO_NAME_ALIAS_GROUPS) is
    registered against the same logo, so it doesn't matter which name
    variant a fixture happens to use.
    """
    lookup = {}
    for league_data in cache["standings"].values():
        for team in league_data.get("standings", []):
            logo = team.get("team_logo_url")
            name = team.get("team")
            if logo and name:
                for alias in _alias_group_for(_normalize_team_name(name)):
                    lookup.setdefault(alias, logo)
    return lookup


# ── Fuzzy fallback matching ──
# Exact/alias matching (above) handles every mismatch we've actually
# found and confirmed by hand. This fallback exists for the mismatches
# we HAVEN'T found yet — KHU's site uses inconsistent short/long team
# names across different pages (standings vs fixtures vs PDF), and new
# instances of that will keep turning up as more teams/leagues are used.
# Rather than requiring a bug report + manual fix for each one, this
# catches the general PATTERN safely.
#
# Safety rules (deliberately conservative — a wrong logo is worse than
# a missing one):
#   1. Gender must match exactly. "Daystar University" (men, no suffix)
#      must NEVER match "Daystar University Ladies" — even though every
#      one of its words is contained in the longer name, they're
#      DIFFERENT teams. KHU's convention is that men's teams carry no
#      gender suffix while women's teams are suffixed "Ladies"/"Women"/
#      "Girls", so "no gender word present" is treated as its own
#      distinct bucket, not a wildcard that matches everything.
#   2. Only "hockey"/"club"/"hc" are treated as noise words to ignore —
#      every other word (including university/college names) must
#      genuinely appear in both.
#   3. Only applied when EXACTLY ONE standings team satisfies the
#      match — if two different teams' names could both plausibly match,
#      we skip rather than guess which one is right.
_GENDER_TOKENS = {"ladies": "women", "women": "women", "girls": "women", "men": "men", "boys": "men"}
_NOISE_TOKENS = {"hockey", "club", "hc"}

# Same class of problem as gender, different cause: a "Dev"/"II"/"B"/
# "Reserve" suffix marks a genuinely DIFFERENT team (a development or
# reserve squad) from its senior-team namesake — not just an alternate
# name for the same team. Confirmed a real, concrete case: "Western
# Jaguars" (PLM) and "Western Jaguars Dev" (NLM-WZ) are two separate
# teams that would otherwise satisfy the fuzzy subset-match check
# (every word in "Western Jaguars" also appears in "Western Jaguars
# Dev") and incorrectly get merged. Same fix pattern as _gender_bucket:
# require this to match too before allowing a fuzzy match.
_SQUAD_QUALIFIER_TOKENS = {
    "dev", "development", "reserve", "reserves", "ii", "iii",
    "youth", "colts", "academy", "juniors", "legacy",
}


def _team_token_set(name: str) -> set:
    return set(_normalize_team_name(name).split())


def _gender_bucket(tokens: set) -> str:
    for t in tokens:
        if t in _GENDER_TOKENS:
            return _GENDER_TOKENS[t]
    return "unspecified"


def _squad_qualifier(tokens: set) -> str:
    """Returns a tag like 'dev' if this name marks a distinct
    development/reserve/youth squad rather than the senior team,
    otherwise "" (meaning "the senior/primary team"). Also catches
    hyphen-glued suffixes like "club-b" — _normalize_team_name collapses
    "Club - B" into a single "club-b" token, so a plain word-membership
    check alone would miss it. "-a" is deliberately excluded from this
    pattern since it's core to some teams' actual names (e.g. USIU-A)
    rather than a reserve-team marker — every other trailing single
    letter after a hyphen ("-b", "-c", ...) is treated as one."""
    for t in tokens:
        if t in _SQUAD_QUALIFIER_TOKENS:
            return t
        m = re.match(r".+-([a-z])$", t)
        if m and m.group(1) != "a":
            return f"squad-{m.group(1)}"
    return ""


def build_fuzzy_team_records() -> list:
    """One record per standings team: {tokens, gender, squad, logo, name} —
    used only as a fallback when build_team_logo_lookup()'s exact/alias
    lookup finds nothing for a given match."""
    records = []
    for league_data in cache["standings"].values():
        for team in league_data.get("standings", []):
            logo = team.get("team_logo_url")
            name = team.get("team")
            if logo and name:
                tokens = _team_token_set(name)
                records.append({
                    "tokens": tokens - _NOISE_TOKENS,
                    "gender": _gender_bucket(tokens),
                    "squad": _squad_qualifier(tokens),
                    "logo": logo,
                    "name": name,
                })
    return records


def fuzzy_match_logo(team_name: str, fuzzy_records: list):
    """Try to find exactly one standings team whose significant word
    tokens are a subset (in either direction) of team_name's tokens,
    with matching gender AND matching squad qualifier (senior team vs
    a Dev/Reserve/B-team namesake — see _squad_qualifier's docstring).
    Returns the logo URL, or None if there's no match or more than one
    equally-plausible match (never guesses)."""
    if not team_name or not fuzzy_records:
        return None

    raw_tokens = _team_token_set(team_name)
    tokens = raw_tokens - _NOISE_TOKENS
    if not tokens:
        return None
    gender = _gender_bucket(raw_tokens)
    squad = _squad_qualifier(raw_tokens)

    matches = []
    for rec in fuzzy_records:
        if _same_team_other_spelling(team_name, rec["name"]):
            matches.append(rec)
            continue
        if rec["gender"] != gender or rec["squad"] != squad:
            continue
        if not rec["tokens"] or not tokens:
            continue
        if rec["tokens"].issubset(tokens) or tokens.issubset(rec["tokens"]):
            matches.append(rec)

    if len(matches) == 1:
        return matches[0]["logo"]
    return None  # zero or ambiguous (2+) matches — don't guess


# ── Team profile, built from data we already trust ──
# The naive approach — re-scraping a team's own page for match history —
# turned out to have a real bug: KHU's team pages show match history
# mixed across EVERY season the team has ever played (confirmed by
# direct inspection: 2022, 2023, and 2026 matches all appear on the
# same page, in no particular filtered order, spread across pagination
# we weren't even following). That risks showing a 2022 result as if it
# were "recent."
#
# Instead, a team's profile is built entirely from data already sitting
# in cache — this season's standings (position, form, logo) and this
# season's fixtures/results (already correctly scoped to the current
# season by scrape_league_calendar's season-specific URLs). No extra
# scraping, no season-mixing risk, and it's consistent with whatever
# the Table/Fixtures/Results tabs are already showing.
def _team_matches_fixture_side(team_name: str, team_url: str, side_name: str, side_url: str) -> bool:
    """Same identity question as the logo/standings matchers: is this
    fixture's home or away team actually this team? URL match is
    checked first (exact, unambiguous when both sides have one — live-
    scraped matches do, PDF-sourced ones don't). Falls back to the same
    exact/alias/fuzzy name matching used everywhere else in this file."""
    if team_url and side_url and team_url == side_url:
        return True
    if not side_name or not team_name:
        return False

    target_aliases = _alias_group_for(_normalize_team_name(team_name))
    if _normalize_team_name(side_name) in target_aliases:
        return True

    # Both sides carry their own team-page link and the links differ:
    # they are different teams. Never fall through to fuzzy name matching.
    if team_url and side_url and team_url != side_url:
        return False

    raw_a = _team_token_set(team_name)
    tokens_a = raw_a - _NOISE_TOKENS
    raw_b = _team_token_set(side_name)
    tokens_b = raw_b - _NOISE_TOKENS
    if not tokens_a or not tokens_b:
        return False
    if _same_team_other_spelling(team_name, side_name):
        return True
    if _gender_bucket(raw_a) != _gender_bucket(raw_b):
        return False
    if _squad_qualifier(raw_a) != _squad_qualifier(raw_b):
        return False
    return tokens_b.issubset(tokens_a) or tokens_a.issubset(tokens_b)


def _same_team_other_spelling(a: str, b: str) -> bool:
    """The same team spelled differently by different KHU sources: the PDF calendar says "Kisii Uni Men", the live
    site "Kisii University". Compared with the scraper's spelling-insensitive key (drops university/uni/men/ladies),
    but only when the gender and any Dev/Reserve marker agree; a team with no gender word counts as the men's team
    (KHU's convention), so "Kisii Uni Men" == "Kisii University" but never "Kisii University Ladies". Teams whose
    names differ in any real word (Kisii Falcons vs Kisii University) are never the same."""
    ka, kb = team_loose_key(a), team_loose_key(b)
    if not ka or ka != kb:
        return False
    ra, rb = _team_token_set(a), _team_token_set(b)
    ga = "men" if _gender_bucket(ra) == "unspecified" else _gender_bucket(ra)
    gb = "men" if _gender_bucket(rb) == "unspecified" else _gender_bucket(rb)
    return ga == gb and _squad_qualifier(ra) == _squad_qualifier(rb)


def _leagues_in_scope(league_short: str = ""):
    """Standings blocks to search. With a league given, ONLY that league —
    so a men's team and a ladies' team with the same/similar name in
    different leagues can never be mistaken for each other."""
    ls = (league_short or "").strip().upper()
    blocks = list(cache["standings"].values())
    if not ls:
        return blocks
    return [b for b in blocks if (b.get("short") or "").strip().upper() == ls]


def _find_standings_entry_for_team(team_name: str, team_url: str = "", league_short: str = ""):
    """Find this team's own row in whatever standings are currently
    cached, across every league (a team could plausibly be looked up
    before we know which league it's in). URL match first, then
    exact/alias name match, then the same fuzzy fallback used for logos
    — only when exactly one candidate qualifies. Returns None if the
    team genuinely isn't in any cached standings yet."""
    if team_url:
        for league_data in _leagues_in_scope(league_short):
            for team in league_data.get("standings", []):
                if team.get("team_url") and team["team_url"] == team_url:
                    return team

    if not team_name:
        return None

    target_aliases = _alias_group_for(_normalize_team_name(team_name))
    for league_data in _leagues_in_scope(league_short):
        for team in league_data.get("standings", []):
            if _normalize_team_name(team.get("team", "")) in target_aliases:
                return team

    raw_a = _team_token_set(team_name)
    tokens_a = raw_a - _NOISE_TOKENS
    if not tokens_a:
        return None
    gender_a = _gender_bucket(raw_a)
    squad_a = _squad_qualifier(raw_a)

    fuzzy_matches = []
    for league_data in _leagues_in_scope(league_short):
        for team in league_data.get("standings", []):
            raw_b = _team_token_set(team.get("team", ""))
            tokens_b = raw_b - _NOISE_TOKENS
            if not tokens_b:
                continue
            if _same_team_other_spelling(team_name, team.get("team", "")):
                fuzzy_matches.append(team)
                continue
            if _gender_bucket(raw_b) != gender_a or _squad_qualifier(raw_b) != squad_a:
                continue
            if tokens_b.issubset(tokens_a) or tokens_a.issubset(tokens_b):
                fuzzy_matches.append(team)

    return fuzzy_matches[0] if len(fuzzy_matches) == 1 else None


def build_team_profile_from_cache(team_name: str, team_url: str = "", league_short: str = "") -> dict:
    """Build a team profile entirely from already-cached, already-
    current-season data — see module docstring above for why this
    replaced a fresh page scrape."""
    league_short = (league_short or "").strip().upper()
    standings_entry = _find_standings_entry_for_team(team_name, team_url, league_short)
    if standings_entry and not league_short:
        # Pin the profile to the league this team really plays in.
        for blk in cache["standings"].values():
            if standings_entry in blk.get("standings", []):
                league_short = (blk.get("short") or "").strip().upper()
                break
    canonical_name = (standings_entry or {}).get("team") or team_name

    def in_league(m):
        return not league_short or (m.get("league_short") or "").strip().upper() in ("", league_short)

    def in_playoffs(m):
        return m.get("league_short") == _po.SHORT and league_short.startswith("NLM")

    result = {
        "team_name": canonical_name or "",
        "league_short": league_short,
        "league": (LEAGUES_BY_SHORT.get(league_short) or {}).get("name", ""),
        "logo_url": (standings_entry or {}).get("team_logo_url", ""),
        "position": (standings_entry or {}).get("position"),
        "form": (standings_entry or {}).get("form", []),
        "recent_results": [],
        "upcoming_fixtures": [],
        "scraped_at": datetime.now().isoformat(),
    }

    fr = cache.get("fixtures_results") or {}

    def side_for(m):
        if _team_matches_fixture_side(canonical_name, team_url, m.get("home_team", ""), m.get("home_team_url", "")):
            return "home"
        if _team_matches_fixture_side(canonical_name, team_url, m.get("away_team", ""), m.get("away_team_url", "")):
            return "away"
        return None

    upcoming, results = [], []
    result["live"] = _paged(m for m in _with_status(fr.get("live") or []) if (in_league(m) or in_playoffs(m)) and side_for(m)
                            and (m.get("status_info") or {}).get("status") not in _OFF_LIVE_STATUSES)

    for m in _filter_future_fixtures([*fr.get("fixtures", []), *(_playoff_fixtures() if league_short.startswith("NLM") else [])]):
        if not (in_league(m) or in_playoffs(m)):
            continue
        side = side_for(m)
        if not side:
            continue
        upcoming.append({
            "date": m.get("date", ""),
            "opponent": m["away_team"] if side == "home" else m["home_team"],
            "venue": "H" if side == "home" else "A",
            "match_url": m.get("match_url") or _mplan.own_page(m),
            **({"round": m["matchday"]} if in_playoffs(m) else {}),
        })

    for m in fr.get("results", []):
        if not (in_league(m) or in_playoffs(m)):
            continue
        side = side_for(m)
        if not side:
            continue
        hs, aws = m.get("home_score"), m.get("away_score")

        # Outcome from THIS team's perspective (W/D/L) — computed here,
        # once, from the actual integer scores, rather than leaving the
        # frontend to re-derive it by parsing a "3 - 0" string and
        # remembering which side was home. Same W/D/L letters as
        # "Current Form" above, so the two sections read consistently.
        # The displayed "result" string is ALSO from this team's
        # perspective (our goals first) — previously it always showed
        # "home - away", which reversed the score for away matches and
        # contradicted the outcome badge shown right next to it.
        outcome = ""
        my_score = hs if side == "home" else aws
        opp_score = aws if side == "home" else hs
        if hs is not None and aws is not None:
            team_score = my_score
            if team_score > opp_score:
                outcome = "W"
            elif team_score < opp_score:
                outcome = "L"
            else:
                outcome = "D"
        if in_playoffs(m) and _po.winner(m):  # a play-off game always has a winner
            outcome = "W" if _po.winner(m) == side else "L"

        results.append({
            "date": m.get("date", ""),
            "opponent": m["away_team"] if side == "home" else m["home_team"],
            "venue": "H" if side == "home" else "A",
            "result": f"{my_score} - {opp_score}" if hs is not None and aws is not None else "",
            "outcome": outcome,
            "match_url": m.get("match_url") or _mplan.own_page(m),
            **({"round": ". ".join(x for x in (m["matchday"], m.get("score_note")) if x)} if in_playoffs(m) else {}),
        })

    upcoming.sort(key=lambda x: _parse_match_date(x["date"]))
    results.sort(key=lambda x: _parse_match_date(x["date"]), reverse=True)

    result["upcoming_fixtures"] = upcoming[:8]
    # EVERY completed match this season, newest first — not just the
    # latest few. (Key name kept as "recent_results" so older cached
    # frontends keep working.)
    result["recent_results"] = results

    # Season record computed from the same list that is displayed, so
    # the summary can never disagree with the rows beneath it.
    counted = [r for r in results if "round" not in r]  # like the table: without the play-offs
    w = sum(1 for r in counted if r["outcome"] == "W")
    d = sum(1 for r in counted if r["outcome"] == "D")
    l = sum(1 for r in counted if r["outcome"] == "L")
    gf = ga = 0
    for r in counted:
        try:
            a, b = r["result"].split(" - ")
            gf += int(a); ga += int(b)
        except (ValueError, AttributeError):
            pass
    played_per_table = None
    if standings_entry:
        try:
            played_per_table = int(standings_entry.get("played"))
        except (TypeError, ValueError):
            played_per_table = None
    result["season_summary"] = {
        "matches_listed": len(counted), "won": w, "drawn": d, "lost": l,
        "goals_for": gf, "goals_against": ga,
        # lets the UI be honest if the league table counts more games
        # than we have match rows for
        "played_per_table": played_per_table,
    }

    if not standings_entry and not upcoming and not results:
        result["error"] = (
            "Could not find this team in this season's data yet — "
            "it may be newly added, or standings/fixtures haven't been scraped yet."
        )

    return result


def backfill_match_logos(matches: list, logo_lookup: dict, fuzzy_records: list = None) -> int:
    """Fill in home_logo_url/away_logo_url on any match missing one,
    using the standings-derived lookup first (exact/alias match), then
    falling back to fuzzy_match_logo() if that finds nothing (see its
    docstring for the safety rules). Never overwrites a logo a match
    already has (e.g. from a genuinely successful live scrape) — only
    fills genuine gaps. Returns how many logo fields were filled, purely
    for logging."""
    fuzzy_records = fuzzy_records or []
    filled = 0
    for m in matches:
        if not m.get("home_logo_url"):
            home_name = m.get("home_team", "")
            logo = logo_lookup.get(_normalize_team_name(home_name)) or fuzzy_match_logo(home_name, fuzzy_records)
            if logo:
                m["home_logo_url"] = logo
                filled += 1
        if not m.get("away_logo_url"):
            away_name = m.get("away_team", "")
            logo = logo_lookup.get(_normalize_team_name(away_name)) or fuzzy_match_logo(away_name, fuzzy_records)
            if logo:
                m["away_logo_url"] = logo
                filled += 1
    return filled


def _to_int(value) -> int:
    """Coerce a scraped standings stat to int. The scraper stores every
    stat as TEXT (e.g. played="9", goals_for="20") — arithmetic on those
    strings raises TypeError. Empty/None/missing values become 0, which
    is the honest value when the site didn't publish the number."""
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


# ══════════════════════════════════════════════════════
# STANDINGS OVERLAYS — manual results + admin corrections
# ══════════════════════════════════════════════════════
# The table users see is never mutated in place. We keep the raw
# scraped rows ("pristine") and rebuild the displayed rows from that
# baseline every time:
#
#     displayed row = scraped row
#                     + effects of manual results KHU hasn't published yet
#                     + explicit admin corrections (absolute overrides)
#
# Recomputing from the baseline instead of accumulating deltas makes the
# whole thing IDEMPOTENT — it can run at boot, after every scrape, and
# after every manual add/delete without ever double-counting. And a
# manual result stops contributing the moment the live scrape publishes
# the same match (matched by league + teams + calendar date against
# results that actually came from the live scrape — see
# _scraped_result_signatures). That's what makes the two sources true
# backups for each other: while the site lags, manual entries carry the
# table; the moment the site catches up, its numbers take back over
# automatically — with no stale snapshot left behind to mask future
# live updates.
_pristine_standings: dict = {}  # league_key -> raw scraped rows (deep-copied)

# Stat fields the scraper emits as text (form is a list, position is set by the resort).
_NUMERIC_STAT_FIELDS = ("played", "won", "drawn", "lost", "goals_for", "goals_against", "goal_diff", "points")

# Fields an admin correction may override on a team row.
_OVERRIDABLE_FIELDS = (
    "played", "won", "drawn", "lost",
    "goals_for", "goals_against", "goal_diff", "points", "form",
)


def _result_signature(r: dict) -> tuple:
    """Identity of a match for cross-source dedup: league + both teams +
    calendar date. match_calendar_date_key normalizes across the app's
    two date formats (live scrapes emit "DD-MM-YYYY"; manual and PDF
    entries use "YYYY-MM-DD"), so the same kickoff matches either way."""
    return (
        r.get("league_short", "").strip().upper(),
        r.get("home_team", "").strip().lower(),
        r.get("away_team", "").strip().lower(),
        match_calendar_date_key(r.get("date", "")),
    )


def _scraped_result_signatures() -> set:
    """Signatures of matches the LIVE scrape currently publishes.
    Entries merged in from manual entry are excluded — they are this
    app's own backup data, not evidence that KHU has published the
    match. Without that exclusion every manual result would instantly
    look "already published" to itself and never reach the table."""
    fr = cache.get("fixtures_results") or {}
    sigs = set()
    for r in list(fr.get("results", [])) + list(fr.get("live", [])):
        if r.get("source") in ("manual", "ground"):
            continue
        sigs.add(_result_signature(r))
    return sigs


def _find_row_index_for_team(rows: list, team_name: str, team_url: str = ""):
    """Index of the standings row belonging to this team, using the same
    layered identity rules as everywhere else in this file: URL match
    first (exact), then exact/alias name match, then the conservative
    fuzzy fallback — and only when EXACTLY ONE row qualifies. Returns
    None rather than guessing which of two plausible rows is meant."""
    if team_url:
        for i, row in enumerate(rows):
            if row.get("team_url") and row["team_url"] == team_url:
                return i
    if not team_name:
        return None
    matches = [
        i for i, row in enumerate(rows)
        if _team_matches_fixture_side(team_name, team_url, row.get("team", ""), row.get("team_url", ""))
    ]
    return matches[0] if len(matches) == 1 else None


def _outcome_and_points(mine: int, theirs: int):
    """3-1-0 scoring — confirmed against KHU's own published numbers
    (a team with 5W-3D-1L showing 18 points is exactly 5x3 + 3x1)."""
    if mine > theirs:
        return "W", 3
    if mine < theirs:
        return "L", 0
    return "D", 1


def _uncaptured_manual_results(league: dict, published: set) -> list:
    """Manual results for this league the live scrape hasn't published
    yet — i.e. the backups still doing real work. Sorted by date so the
    form entries they contribute land in chronological order."""
    out = [
        r for r in db.load_manual_results()
        if r.get("league_short", "").strip().upper() == league["short"].upper()
        and _result_signature(r) not in published
    ]
    out.sort(key=lambda r: _parse_match_date(r.get("date", "")))
    return out


def _apply_manual_results_to_rows(rows: list, uncaptured: list) -> tuple:
    """Add each unpublished manual result's effect to its two teams'
    rows: played +1, W/D/L, goals for/against, goal difference, points,
    and one form entry (form stays at the standings table's own 5-slot
    width). Returns (results_applied, unmatched_team_names) — a result
    counts as applied only if at least one of its teams was found, and
    whichever side IS found still gets updated even if the other isn't."""
    applied = 0
    unmatched = []
    for r in uncaptured:
        hs, aws = _to_int(r.get("home_score")), _to_int(r.get("away_score"))
        matched_this_result = False
        for name, url, mine, theirs in (
            (r.get("home_team", ""), r.get("home_team_url", ""), hs, aws),
            (r.get("away_team", ""), r.get("away_team_url", ""), aws, hs),
        ):
            idx = _find_row_index_for_team(rows, name, url)
            if idx is None:
                if name:
                    unmatched.append(name)
                continue
            row = rows[idx]
            outcome, pts = _outcome_and_points(mine, theirs)
            row["played"] = _to_int(row.get("played")) + 1
            row["won"] = _to_int(row.get("won")) + (1 if outcome == "W" else 0)
            row["drawn"] = _to_int(row.get("drawn")) + (1 if outcome == "D" else 0)
            row["lost"] = _to_int(row.get("lost")) + (1 if outcome == "L" else 0)
            row["goals_for"] = _to_int(row.get("goals_for")) + mine
            row["goals_against"] = _to_int(row.get("goals_against")) + theirs
            row["goal_diff"] = _to_int(row.get("goal_diff")) + (mine - theirs)
            row["points"] = _to_int(row.get("points")) + pts
            row["form"] = (list(row.get("form") or []) + [outcome])[-5:]
            # A team once shown as "yet to play" has now played something
            # we know about — the placeholder badge must not contradict
            # the stats sitting right next to it.
            row.pop("is_placeholder", None)
            matched_this_result = True
        if matched_this_result:
            applied += 1
    return applied, unmatched


def _final_score(side_match: dict):
    """(home, away) ints when this is a finished match with real scores, else None."""
    if (side_match or {}).get("state") != "FT":
        return None
    try:
        return int(side_match.get("home_score")), int(side_match.get("away_score"))
    except (TypeError, ValueError):
        return None


def _shift_row(row: dict, mine: int, theirs: int, sign: int) -> None:
    outcome, pts = _outcome_and_points(mine, theirs)
    row["played"] = max(0, _to_int(row.get("played")) + sign)
    row["won"] = max(0, _to_int(row.get("won")) + sign * (1 if outcome == "W" else 0))
    row["drawn"] = max(0, _to_int(row.get("drawn")) + sign * (1 if outcome == "D" else 0))
    row["lost"] = max(0, _to_int(row.get("lost")) + sign * (1 if outcome == "L" else 0))
    row["goals_for"] = max(0, _to_int(row.get("goals_for")) + sign * mine)
    row["goals_against"] = max(0, _to_int(row.get("goals_against")) + sign * theirs)
    row["goal_diff"] = _to_int(row.get("goals_for")) - _to_int(row.get("goals_against"))
    row["points"] = max(0, _to_int(row.get("points")) + sign * pts)
    row.pop("is_placeholder", None)


def _form_from_results(row: dict, results: list) -> list:
    """Last five W/D/L for this team, oldest first (the table's own order)."""
    mine = []
    for m in results:
        sc = _final_score(m)
        if not sc:
            continue
        for side, (a, b) in (("home", sc), ("away", (sc[1], sc[0]))):
            if _team_matches_fixture_side(row.get("team", ""), row.get("team_url", ""),
                                          m.get(f"{side}_team", ""), m.get(f"{side}_team_url", "")):
                mine.append((_parse_match_date(m.get("date", "")), _outcome_and_points(a, b)[0]))
    mine.sort(key=lambda t: t[0])
    return [o for _, o in mine][-5:]


def _apply_match_correction_effects(league: dict, rows: list) -> int:
    """Move the table by the difference between the match as KHU shows it
    (which KHU's own table counted) and the match as corrected: the wrong
    teams lose it, the right teams gain it. Both teams' rows move together.
    Returns how many corrections changed at least one row."""
    effects = [e for e in _correction_effects if (e.get("league_short") or "").upper() == league["short"]]
    touched, changed = set(), 0
    for e in effects:
        orig, corr = e["original"], e.get("corrected")
        moved = False
        old_sc = _final_score(orig)
        if old_sc:
            for side, (a, b) in (("home", old_sc), ("away", (old_sc[1], old_sc[0]))):
                i = _find_row_index_for_team(rows, orig.get(f"{side}_team", ""), orig.get(f"{side}_team_url", ""))
                if i is not None:
                    _shift_row(rows[i], a, b, -1); touched.add(i); moved = True
        new_sc = _final_score(corr) if corr else None
        if new_sc:
            for side, (a, b) in (("home", new_sc), ("away", (new_sc[1], new_sc[0]))):
                i = _find_row_index_for_team(rows, corr.get(f"{side}_team", ""), corr.get(f"{side}_team_url", ""))
                if i is not None:
                    _shift_row(rows[i], a, b, +1); touched.add(i); moved = True
        changed += 1 if moved else 0
    if touched:
        results = (cache.get("fixtures_results") or {}).get("results", [])
        league_results = [r for r in results if (r.get("league_short") or "").upper() == league["short"]]
        for i in touched:
            form = _form_from_results(rows[i], league_results)
            if form:
                rows[i]["form"] = form
    return changed


def _apply_team_stat_corrections(league: dict, rows: list) -> tuple:
    """Overlay explicit admin corrections onto rows. Corrections are
    absolute field overrides (the admin states the real number), so they
    apply last and win over result-derived effects for whichever fields
    they actually set. Returns (applied_count, matched_stat_keys)."""
    corrections = [
        c for c in db.load_team_stats()
        if c.get("league_short", "").upper() == league["short"]
    ]
    if not corrections:
        return 0, set()

    applied = 0
    applied_keys = set()
    for row in rows:
        normalized = _normalize_team_name(row.get("team", ""))
        for correction in corrections:
            if _normalize_team_name(correction.get("team_name", "")) != normalized:
                continue
            for field in _OVERRIDABLE_FIELDS:
                if correction.get(field) is not None:
                    row[field] = correction[field]
            applied_keys.add(correction.get("stat_key"))
            applied += 1

    # A correction that matches NO row is either a typo in the team name
    # or a correction for a team KHU hasn't published yet — it must never
    # fail silently (the admin UI used to report success regardless).
    unmatched = [c for c in corrections if c.get("stat_key") not in applied_keys]
    if unmatched:
        logger.warning(
            f"{len(unmatched)} manual team-stat correction(s) didn't match any team row "
            f"in {league['short']} — check team_name spelling; they will apply automatically "
            f"on a later refresh if the team appears."
        )
    return applied, applied_keys


def _resort_rows_by_league_order(rows: list) -> None:
    """Re-number positions after overlays so the table stays internally
    consistent — a team with more points must not sit below one with
    fewer just because KHU's own (stale) page still lists it lower.
    Sorted by points, then goal difference, then goals for (KHU's own
    published convention), with the original scraped order as a stable
    tie-break. Only runs when an overlay actually changed something; a
    league with no manual data keeps KHU's exact published order."""
    ranked = sorted(
        enumerate(rows),
        key=lambda pair: (
            -_to_int(pair[1].get("points")),
            -_to_int(pair[1].get("goal_diff")),
            -_to_int(pair[1].get("goals_for")),
            pair[0],
        ),
    )
    ordered = [row for _, row in ranked]
    for i, row in enumerate(ordered, start=1):
        row["position"] = str(i)
    rows[:] = ordered


def _derived_leagues_safe() -> set:
    """Leagues whose table is built from our results. A database hiccup here
    must never abort a refresh or a table recompute: fall back to KHU's table."""
    try:
        return db.load_derived_leagues()
    except Exception as e:  # noqa: BLE001
        logger.error(f"Could not read table modes: {type(e).__name__}: {e}")
        return set()


def _derive_rows_from_results(league: dict, rows: list) -> bool:
    """Overwrite each row's played/won/drawn/lost/GF/GA/GD/points/form with
    numbers computed from the finished matches this app currently shows for
    the league. Returns False (rows untouched) when there are no finished
    matches to build from, so a failed scrape can never zero a table."""
    fr = cache.get("fixtures_results") or {}
    seen, matches = set(), []
    for m in fr.get("results", []):
        if m.get("league_short", "").strip().upper() != league["short"].upper():
            continue
        if not _final_score(m):
            continue
        sig = _result_signature(m)
        if sig in seen:
            continue
        seen.add(sig)
        matches.append(m)
    if not matches:
        return False
    for row in rows:
        tally = {"played": 0, "won": 0, "drawn": 0, "lost": 0, "goals_for": 0, "goals_against": 0, "points": 0}
        mine = []
        for m in matches:
            hs, as_ = _final_score(m)
            for side, (a, b) in (("home", (hs, as_)), ("away", (as_, hs))):
                if _team_matches_fixture_side(row.get("team", ""), row.get("team_url", ""),
                                              m.get(f"{side}_team", ""), m.get(f"{side}_team_url", "")):
                    outcome, pts = _outcome_and_points(a, b)
                    tally["played"] += 1
                    tally["won"] += outcome == "W"
                    tally["drawn"] += outcome == "D"
                    tally["lost"] += outcome == "L"
                    tally["goals_for"] += a
                    tally["goals_against"] += b
                    tally["points"] += pts
                    mine.append((_parse_match_date(m.get("date", "")), outcome))
                    break
        mine.sort(key=lambda t: t[0])
        row.update(tally)
        row["goal_diff"] = tally["goals_for"] - tally["goals_against"]
        row["form"] = [o for _, o in mine][-5:]
        row.pop("is_placeholder", None)
    return True


def recompute_league_standings(league_key: str) -> dict:
    """
    Rebuild one league's displayed standings from the pristine scraped
    rows — see the section comment above for the full model and why it
    is idempotent.

    Called at boot, after every successful standings scrape, after the
    fixtures/results refresh (so a live catch-up is picked up in the
    same cycle), and after every manual add/delete/correction. Cheap:
    one league's rows, a handful of manual results, no network.

    Returns a summary used for logging and API responses:
      {league, manual_results_applied, corrections_applied,
       unmatched_teams, matched_correction_keys}
    """
    summary = {
        "league": league_key,
        "manual_results_applied": 0,
        "corrections_applied": 0,
        "unmatched_teams": [],
        "matched_correction_keys": set(),
    }
    league = LEAGUES.get(league_key)
    pristine = _pristine_standings.get(league_key)
    standings_data = cache["standings"].get(league_key)
    if not league or pristine is None or not standings_data:
        return summary

    rows = copy.deepcopy(pristine)
    derived = league["short"] in _derived_leagues_safe()

    if derived and _derive_rows_from_results(league, rows):
        # The table is built from the same results the team pages show
        # (scraped + corrections + manual already merged), so nothing more
        # to overlay except explicit admin stat overrides.
        results_applied, unmatched, match_fixes, uncaptured = 0, [], 0, []
        corrections_applied, matched_keys = _apply_team_stat_corrections(league, rows)
        _resort_rows_by_league_order(rows)
    else:
        derived = False
        published = _scraped_result_signatures()
        uncaptured = _uncaptured_manual_results(league, published)

        results_applied, unmatched = _apply_manual_results_to_rows(rows, uncaptured)
        match_fixes = _apply_match_correction_effects(league, rows)
        corrections_applied, matched_keys = _apply_team_stat_corrections(league, rows)

        if results_applied or corrections_applied or match_fixes:
            _resort_rows_by_league_order(rows)

    # The scraper emits every stat as text; the overlay writes ints for
    # the rows it touches. Normalise back to text so a table never mixes
    # types (which made untouched-vs-touched rows compare unequal on the
    # frontend even when nothing really changed).
    for row in rows:
        for k in _NUMERIC_STAT_FIELDS:
            if row.get(k) is not None and not isinstance(row[k], str):
                row[k] = str(row[k])

    standings_data["standings"] = rows
    standings_data["total_teams"] = len(rows)
    standings_data["table_mode"] = "from_results" if derived else "khu"

    summary["table_mode"] = standings_data["table_mode"]
    summary["match_corrections_in_table"] = match_fixes
    summary["manual_results_applied"] = results_applied
    summary["corrections_applied"] = corrections_applied
    summary["unmatched_teams"] = sorted(set(unmatched))
    summary["matched_correction_keys"] = matched_keys

    if uncaptured or corrections_applied:
        logger.info(
            f"Standings overlay {league['short']}: {results_applied}/{len(uncaptured)} "
            f"unpublished manual result(s) applied, {corrections_applied} correction(s) applied"
        )
    if unmatched:
        logger.warning(
            f"Manual result team(s) not found in {league['short']} standings: "
            f"{', '.join(sorted(set(unmatched)))} — the result stays in the Results list "
            f"and reaches the table as soon as the team appears in the scrape."
        )
    return summary


def refresh_standings_for(league_key: str, data: dict = None):
    """Scrape one league; save to DB regardless of success; only update
    in-memory cache on success so a failed scrape doesn't clobber the
    last-known-good data users are already seeing. data: the table, if it was
    read already."""
    try:
        data = data or scrape_standings(league_key)
        success = not bool(data.get("error"))
        db.save_standings(league_key, data, success=success)
        if success:
            data["_cache_scraped_at"] = datetime.now().isoformat()
            data["_cache_success"] = True
            cache["standings"][league_key] = data
            # Keep the raw scrape as the pristine baseline — every
            # overlay is recomputed from it, never accumulated on top of
            # an already-overlaid row (that's what keeps recomputes
            # idempotent, and what stopped the old design from freezing
            # a team's row forever once a manual result touched it).
            _pristine_standings[league_key] = copy.deepcopy(data.get("standings", []))
            recompute_league_standings(league_key)
            logger.info(f"✅ {league_key}: {data.get('total_teams', 0)} teams")
        else:
            # Leave the in-memory cache untouched — keep serving the
            # previous cached data rather than an empty error payload.
            logger.warning(f"⚠️ {league_key}: scrape failed — {data.get('error')} (cached data preserved)")
        return success
    except Exception as e:
        logger.error(f"❌ {league_key}: exception during scrape — {e}")
        return False


# ══════════════════════════════════════════════════════
# MATCH CORRECTIONS — fix KHU's mistakes for our fans only
# ══════════════════════════════════════════════════════
# Sometimes KHU's own site lists a match under the wrong team, or shows a
# wrong score. We cannot change their site, so an admin records "the match
# KHU shows as <home> v <away> on <date> is really <this>". It is applied to
# the freshly scraped matches on EVERY refresh (so the next scrape cannot
# undo it), before anything else is merged. The description of the match is
# written the way KHU shows it TODAY: once KHU fixes its page the
# description no longer matches anything and the correction goes quiet on
# its own (the admin list then says "not needed any more").

_corrections_applied: set = set()   # corr_keys that matched a match in the last refresh
_corrections_khu_matches: set = set()   # of those: KHU's page already shows exactly what we say
_correction_effects: list = []      # {"league_short", "original", "corrected"|None} — what the table must move by


def _correction_key(league_short: str, home: str, away: str, date: str) -> str:
    return "|".join([
        (league_short or "").strip().upper(),
        _normalize_team_name(home),
        _normalize_team_name(away),
        match_calendar_date_key(date or ""),
    ])


def _resolve_league_team(league_short: str, name: str):
    """The standings row for exactly this team name in this league, or None.
    Exact (dash/case/space tolerant) only — a correction must never guess
    which team was meant."""
    league = LEAGUES_BY_SHORT.get((league_short or "").strip().upper())
    if not league:
        return None
    rows = (cache["standings"].get(league["key"]) or {}).get("standings", [])
    want = _normalize_team_name(name)
    found = [r for r in rows if _normalize_team_name(r.get("team", "")) == want]
    return found[0] if len(found) == 1 else None


def _format_like_scrape(date_input: str, old_date: str) -> str:
    """'2026-10-17' or '2026-10-17 11:00' -> the scraper's 'DD-MM-YYYY HH:MM',
    keeping the old kickoff time when none is given."""
    d = (date_input or "").strip()
    if not d:
        return old_date
    parsed = _parse_match_date(d)
    if parsed == datetime.min:
        return old_date
    has_time = bool(re.search(r"\d{1,2}:\d{2}", d))
    if has_time:
        return parsed.strftime("%d-%m-%Y %H:%M")
    old_time = re.search(r"(\d{1,2}:\d{2})", old_date or "")
    return parsed.strftime("%d-%m-%Y") + (" " + old_time.group(1) if old_time else "")


_CORRECTION_TEXT_LIMITS = {"home_team": 120, "away_team": 120, "new_home_team": 120, "new_away_team": 120,
                           "new_date": 30, "new_venue": 120, "note": 300}


def clean_correction(raw) -> Optional[dict]:
    """A correction that is safe to store and apply, or None. Used when
    restoring a backup, so a damaged or tampered file can never put a value
    in the database that would later break every refresh."""
    if not isinstance(raw, dict):
        return None
    league = LEAGUES_BY_SHORT.get(str(raw.get("league_short", "")).strip().upper())
    if not league:
        return None
    out = {"league_short": league["short"], "hide": raw.get("hide") is True,
           "adjust_table": raw.get("adjust_table") is not False}
    for k, limit in (("home_team", 120), ("away_team", 120)):
        v = raw.get(k)
        if not isinstance(v, str) or not v.strip() or len(v) > limit:
            return None
        out[k] = v.strip()
    date = raw.get("date")
    if not isinstance(date, str) or _parse_match_date(date) == datetime.min:
        return None
    out["date"] = match_calendar_date_key(date)
    for k in ("new_home_team", "new_away_team", "new_date", "new_venue", "note"):
        v = raw.get(k)
        if v in (None, ""):
            continue
        if not isinstance(v, str) or len(v) > _CORRECTION_TEXT_LIMITS[k]:
            return None
        out[k] = v.strip()
    if out.get("new_date") and _parse_match_date(out["new_date"]) == datetime.min:
        return None
    hs, as_ = raw.get("new_home_score"), raw.get("new_away_score")
    if (hs is None) != (as_ is None):
        return None
    if hs is not None:
        if isinstance(hs, bool) or isinstance(as_, bool) or not isinstance(hs, int) or not isinstance(as_, int) \
                or not (0 <= hs <= 99 and 0 <= as_ <= 99):
            return None
        out["new_home_score"], out["new_away_score"] = hs, as_
    if not out["hide"] and not any(k in out for k in ("new_home_team", "new_away_team", "new_home_score", "new_date", "new_venue")):
        return None
    return out


def _correction_target_key(c: dict) -> str:
    """The identity of the match as the correction says it SHOULD be (teams and
    day). When KHU's page already shows that, the correction keeps applying any
    other fixes it carries (score, venue, time) until KHU matches ours fully."""
    league = (c.get("league_short") or "").strip().upper()
    def team(side):
        name = (c.get(f"new_{side}_team") or c.get(f"{side}_team") or "").strip()
        row = _resolve_league_team(league, name)
        return row.get("team") if row else name
    day = (c.get("new_date") or "").strip() or c.get("date", "")
    return _correction_key(league, team("home"), team("away"), day)


_ORIGINAL_FIELDS = ("home_team", "home_team_url", "away_team", "away_team_url", "home_score", "away_score", "state")


def _apply_one_correction(m: dict, c: dict) -> dict:
    league_short = m.get("league_short", "")
    # What KHU's own site showed, so the league table can be moved by the
    # difference (KHU's table counted the match the way KHU shows it).
    m["original"] = {k: m.get(k) for k in _ORIGINAL_FIELDS}
    m["adjust_table"] = c.get("adjust_table", True) is not False
    for side in ("home", "away"):
        new_name = (c.get(f"new_{side}_team") or "").strip()
        if not new_name:
            continue
        row = _resolve_league_team(league_short, new_name)
        m[f"{side}_team"] = row.get("team") if row else new_name
        m[f"{side}_team_url"] = (row or {}).get("team_url", "")
        m[f"{side}_logo_url"] = (row or {}).get("team_logo_url", "")
    if c.get("new_home_score") is not None and c.get("new_away_score") is not None:
        m["home_score"], m["away_score"] = int(c["new_home_score"]), int(c["new_away_score"])
        if m.get("state") == "NS":
            m["state"] = "FT"
    if c.get("new_date"):
        m["date"] = _format_like_scrape(c["new_date"], m.get("date", ""))
    if c.get("new_venue"):
        m["venue"] = c["new_venue"]
    m["corrected"] = True
    return m


def apply_match_corrections(data: dict) -> int:
    """Apply stored corrections to data['fixtures'/'results'/'live'] in
    place. Returns how many matches were changed or hidden."""
    global _corrections_applied, _correction_effects, _corrections_khu_matches
    try:
        corrs = db.load_match_corrections()
    except Exception as e:  # noqa: BLE001 — a broken table must not stop a refresh
        logger.error(f"Could not load match corrections: {type(e).__name__}")
        return 0
    if not corrs:
        _corrections_applied = set()
        _corrections_khu_matches = set()
        _correction_effects = []
        return 0
    by_key = {c["corr_key"]: c for c in corrs}
    by_target = {}
    for c in corrs:
        if c.get("hide"):
            continue
        try:
            t = _correction_target_key(c)
        except Exception:  # noqa: BLE001
            continue
        if t != c["corr_key"] and t not in by_key:
            by_target[t] = c

    applied, purge, out, hidden_effects, khu_matches, fresh = set(), [], [], [], set(), set()
    for bucket in ("fixtures", "results", "live"):
        for m in data.get(bucket, []) or []:
            k = _correction_key(m.get("league_short", ""), m.get("home_team", ""),
                                m.get("away_team", ""), m.get("date", ""))
            c = by_key.get(k) or by_target.get(k)
            if m.get("corrected") or not c or m.get("source") in ("manual",):
                out.append(m)       # a carried-over copy is already corrected; never correct it twice
                continue
            wrong_key = _match_key(m)                  # the archive record filed under the wrong teams
            try:
                fixed = None if c.get("hide") else _apply_one_correction(dict(m), c)
            except Exception as e:  # noqa: BLE001 — one bad correction must never stop a refresh
                logger.error(f"Match correction skipped ({type(e).__name__})")
                out.append(m)
                continue
            applied.add(c["corr_key"])
            purge.append(wrong_key)
            if fixed is not None:
                if all(fixed.get(f) == m.get(f) for f in _ORIGINAL_FIELDS + ("date", "venue")):
                    khu_matches.add(c["corr_key"])
                fresh.add(id(fixed))
                out.append(fixed)
            elif c.get("adjust_table", True) is not False:
                hidden_effects.append({"league_short": m.get("league_short", ""),
                                       "original": {kk: m.get(kk) for kk in _ORIGINAL_FIELDS}, "corrected": None})

    _corrections_applied = applied
    _corrections_khu_matches = khu_matches
    # A partial scrape carries over last cycle's (already corrected) copy of a
    # match next to the fresh, still-wrong one. After correcting, keep one.
    # Prefer the copy corrected in THIS pass: its "original" is what KHU shows now.
    corrected_keys = {_match_key(m) for m in out if m.get("corrected")}
    chosen = {}
    for m in out:
        if m.get("corrected"):
            k = _match_key(m)
            if k not in chosen or (id(m) in fresh and id(chosen[k]) not in fresh):
                chosen[k] = m
    keep = [m for m in out if _match_key(m) not in corrected_keys or chosen.get(_match_key(m)) is m]
    # What the league table must move by: every corrected match kept in this pass
    # (including copies carried over from the previous cycle) plus hidden ones.
    _correction_effects = hidden_effects + [
        {"league_short": m.get("league_short", ""), "original": m["original"], "corrected": m}
        for m in keep if m.get("corrected") and m.get("adjust_table", True) is not False and isinstance(m.get("original"), dict)
    ]
    if not applied:
        return 0

    data["fixtures"] = _group_and_sort_matches([m for m in keep if m.get("state") == "NS"])
    data["results"] = _group_and_sort_matches([m for m in keep if m.get("state") == "FT"])
    data["live"] = _group_and_sort_matches([m for m in keep if m.get("state") == "LIVE"])
    data["total_fixtures"], data["total_results"], data["total_live"] = (
        len(data["fixtures"]), len(data["results"]), len(data["live"]))

    # The permanent archive keeps every match it ever saw. Drop the copy filed
    # under the wrong teams, or History would keep showing the mistake.
    try:
        new_keys = {_match_key(m) for m in keep}
        db.delete_archive_matches([k for k in set(purge) if k not in new_keys])
    except Exception as e:  # noqa: BLE001
        logger.error(f"Archive cleanup after correction failed: {type(e).__name__}")
    logger.info(f"Match corrections: {len(applied)} applied")
    return len(applied)


# ══════════════════════════════════════════════════════
# AUTO-RETIRE — delete hand-made edits once KHU agrees with them
# ══════════════════════════════════════════════════════
# A manual result (or a match correction) is a stand-in for what KHU's site
# does not show yet, or shows wrongly. Once KHU shows the SAME thing, the
# stand-in is dead weight, so it is deleted. Safety rules:
#   * only after a FULL scrape of that league (never the partial live-watch
#     pass, never carried-over data);
#   * KHU must agree on the final score. If KHU shows a DIFFERENT score the
#     entry is kept and flagged, because a human typed it and one of the two
#     is wrong; a person decides;
#   * the agreement must hold for KHU_RETIRE_CYCLES refreshes in a row
#     (default 2), so one odd page cannot delete anything;
#   * a manual result carrying goal scorers or cards is kept: KHU names them
#     for some games only, so deleting the row could lose them for good. They
#     are shown on KHU's copy of the game (add_match_sheets);
#   * KHU_AUTO_RETIRE=0 switches the whole thing off.
# Everything it does is written to the log.

AUTO_RETIRE = os.environ.get("KHU_AUTO_RETIRE", "1").strip() != "0"
try:
    RETIRE_CYCLES = max(1, int(os.environ.get("KHU_RETIRE_CYCLES", "2")))
except ValueError:
    RETIRE_CYCLES = 2

_retire_streak: dict = {}      # ("result"|"correction", key) -> consecutive refreshes where KHU agreed
_manual_conflicts: dict = {}   # match_key -> {"khu_score": "1-0", "our_score": "2-0"}
_manual_kept_for_scorers: set = set()   # match_keys KHU agrees on but that carry scorers/cards
_retired_recently: list = []   # newest last: what was deleted automatically (kept to 50)


def _note_retired(kind: str, key: str, why: str) -> None:
    _retired_recently.append({"kind": kind, "key": key, "why": why, "at": datetime.now().isoformat()})
    del _retired_recently[:-50]
    logger.info(f"Auto-retired manual {kind} {key}: {why}")


def _khu_on_another_day(r: dict, games: list):
    """KHU's copy of a result entered by hand under a wrong date. Two clubs meet once at each one's home in a league
    season, so the same home and away team on another day is the same game. None when KHU has it on the day given, or not at all."""
    pair = lambda m: _result_signature(m)[:3]
    if pair(r)[0] == _po.SHORT:
        return None
    theirs = [m for m in games or [] if m.get("source") not in ("manual", "pdf", "ground") and pair(m) == pair(r)
              and _final_score(m) and _season_of(m) == _season_of(r)]
    return theirs[0] if len(theirs) == 1 and _result_signature(theirs[0]) != _result_signature(r) else None


def _on_day_of(r: dict, km: dict) -> dict:
    """The result on the day KHU has for the game, with the time it was given."""
    return {**{k: v for k, v in r.items() if k != "match_key"}, "date": " ".join([match_calendar_date_key(km["date"]), *str(r.get("date") or "").split(" ")[1:2]])}


def put_results_on_khus_day(data: dict) -> int:
    """A result entered under a wrong date would count twice in the table, beside KHU's own copy. With the same score it
    moves to KHU's day, with its scorers and cards; a result with names that is there already stays."""
    moved = 0
    stored = {_result_signature(r): r for r in db.load_manual_results()}
    named = lambda r: bool(r and (r.get("scorers") or r.get("cards")))
    for r in list(stored.values()):
        km = _khu_on_another_day(r, data.get("results"))
        if not km or _final_score(km) != (_to_int(r.get("home_score")), _to_int(r.get("away_score"))):
            continue
        right, old = _on_day_of(r, km), r["match_key"]
        if not named(stored.get(_result_signature(right))):
            db.save_manual_result(right)
            stored[_result_signature(right)] = right
            if right.get("walkover"):
                _mark_walkover(right, r.get("entered_by") or "")
        if r.get("walkover"):
            _mark_walkover({**r, "walkover": ""}, "")
        db.delete_manual_result(old)
        db.delete_archive_match_if_manual(old)
        _note_retired("result", old, f"KHU has this game on {match_calendar_date_key(km['date'])}: moved there")
        moved += 1
    return moved


def retire_caught_up_manual_edits(data: dict, complete_shorts: set) -> dict:
    """Delete manual results and match corrections KHU's own data now agrees
    with. `data` is the just-built fixtures/results snapshot; `complete_shorts`
    the leagues scraped in full this cycle. Returns counts for logging."""
    out = {"results_retired": 0, "corrections_retired": 0, "conflicts": 0}
    if not AUTO_RETIRE or not complete_shorts:
        return out

    # What KHU itself publishes (not our manual copies, not our corrected copies).
    khu = {}
    for bucket in ("results", "live"):
        for m in data.get(bucket, []) or []:
            if m.get("source") in ("manual", "pdf", "ground") or m.get("corrected"):
                continue
            khu[_result_signature(m)] = m

    seen = set()
    _manual_conflicts.clear()
    _manual_kept_for_scorers.clear()
    for r in db.load_manual_results():
        short = (r.get("league_short") or "").strip().upper()
        mk = r.get("match_key")
        if short not in complete_shorts or not mk:
            continue
        slot = ("result", mk)
        km = khu.get(_result_signature(r))
        sc = _final_score(km) if km else None
        if sc is None:
            _retire_streak.pop(slot, None)       # KHU has no final score for it yet: the stand-in is still needed
            continue
        ours = (_to_int(r.get("home_score")), _to_int(r.get("away_score")))
        if sc != ours:
            _retire_streak.pop(slot, None)
            _manual_conflicts[mk] = {"khu_score": f"{sc[0]}-{sc[1]}", "our_score": f"{ours[0]}-{ours[1]}"}
            out["conflicts"] += 1
            continue
        if r.get("scorers") or r.get("cards"):
            _manual_kept_for_scorers.add(mk)     # KHU agrees, and ours names the scorers: keep it
            continue
        _retire_streak[slot] = _retire_streak.get(slot, 0) + 1
        seen.add(slot)
        if _retire_streak[slot] >= RETIRE_CYCLES and db.delete_manual_result(mk):
            _note_retired("result", mk, f"KHU now shows {sc[0]}-{sc[1]}, the same score")
            _retire_streak.pop(slot, None)
            out["results_retired"] += 1

    try:
        corrections = db.load_match_corrections()
    except Exception:  # noqa: BLE001
        corrections = []
    for c in corrections:
        ck = c.get("corr_key", "")
        slot = ("correction", ck)
        short = ck.split("|", 1)[0].upper()
        if short not in complete_shorts:
            continue
        if ck not in _corrections_khu_matches:
            _retire_streak.pop(slot, None)
            continue
        _retire_streak[slot] = _retire_streak.get(slot, 0) + 1
        seen.add(slot)
        if _retire_streak[slot] >= RETIRE_CYCLES and db.delete_match_correction(ck):
            _note_retired("correction", ck, "KHU's page now shows exactly what the correction says")
            _retire_streak.pop(slot, None)
            out["corrections_retired"] += 1

    # Forget streaks for entries that no longer exist (deleted by hand meanwhile).
    for slot in [k for k in _retire_streak if k not in seen]:
        _retire_streak.pop(slot, None)
    if out["conflicts"]:
        logger.warning(f"{out['conflicts']} manual result(s) disagree with KHU's published score — kept, please review")
    return out


def _with_sheet(m: dict) -> dict:
    """A played game with its goal scorers and cards: those an admin or agent entered, else KHU's match sheet."""
    if (m.get("scorers") or m.get("cards")) and m.get("scorers_from") != "khu":
        return m
    sheet = _sheets.of(db, m, _plists.by_page(db))
    return {**m, **(sheet or {"scorers": [], "cards": []}), "scorers_from": "khu" if sheet else ""}


def add_match_sheets(data: dict):
    """Give every result of a fixtures/results snapshot its goal scorers and cards. Scorers entered by hand also show
    when KHU has the result itself."""
    by_hand = {_result_signature(r): r for r in db.load_manual_results() if r.get("scorers") or r.get("cards")}
    results = []
    for m in data.get("results") or []:
        r = by_hand.get(_result_signature(m))
        results.append({**m, "scorers": r.get("scorers") or [], "cards": r.get("cards") or [], "scorers_from": ""} if r else _with_sheet(m))
    data["results"] = results


def _followed_as(m: dict) -> list:
    """What the two clubs of a game can be followed by: their KHU page (from our tables when the game lacks it) and
    their name, for the clubs KHU gives no page."""
    out = []
    for side in ("home", "away"):
        name, url = m.get(f"{side}_team") or "", m.get(f"{side}_team_url") or ""
        short = m.get("league_short") or ""
        entry = _find_standings_entry_for_team(name, url, "" if short == _po.SHORT else short) or {}
        out += [url or entry.get("team_url"), name, entry.get("team")]
    return [x for x in out if x]


def _scorer_alerts():
    """Tell the followers of a player about goals named since the last look, by KHU's sheets or by hand."""
    followed = push.followed_players()
    if not followed:
        return
    person = {pid: p["ids"] for p in _plists.people(db) for pid in p["ids"]}

    def pages_of(m, scorer):
        pid = scorer.get("player_id") or _pp.player_id(m.get("league_short", ""), m.get(f"{scorer.get('team')}_team", ""), scorer.get("player_name", ""))
        return person.get(pid) or {pid}
    matchday_push.send_events(matchday_push.detect_scorers((cache.get("fixtures_results") or {}).get("results"), followed, pages_of))


# KHU's games of each league as its pages last gave them, before anything of ours is laid over them. The quick look
# (refresh_live_watch) reads some leagues again and takes the others from here, so corrections, hidden games and results
# entered by hand come out exactly as in a full refresh.
_khu_games: dict = {}  # league_key -> matches


def _held_games(league_key: str) -> list:
    """KHU's games of a league as last read; after a restart, those the app showed before it."""
    if league_key in _khu_games:
        return _khu_games[league_key]
    fr, short = cache.get("fixtures_results") or {}, LEAGUES[league_key]["short"]
    return [m for bucket in ("fixtures", "results", "live") for m in fr.get(bucket) or []
            if m.get("league_short") == short and m.get("source") not in ("manual", "pdf", "ground")]


def _read_league(league_key: str, held: list, ask_clubs: bool) -> dict:
    """A league's games from its calendar page, which lists the whole season: {matches, complete, why}.

    The page is not taken at its word when it cannot be read or lacks a game we hold. With ask_clubs the page of every
    club is read then, and what those say goes: a game on neither has really gone. "complete" is False when games may
    be missing; the caller then keeps the ones it has."""
    short, found = LEAGUES[league_key]["short"], scrape_league_calendar(league_key)
    matches = found.get("matches") or []
    listed = {m["match_url"] for m in matches}
    gone = sum(1 for m in held if m.get("match_url") and m["match_url"] not in listed)
    if matches and not gone:
        return {"matches": matches, "complete": True, "why": ""}
    why = found.get("error") or (f"{gone} of the {len(held)} games we have are not on it" if matches else "it lists no games")
    clubs = (cache["standings"].get(league_key) or {}).get("standings") or []
    if not ask_clubs or not clubs:
        logger.warning(f"{short}: KHU's calendar page is not enough: {why}")
        return {"matches": matches, "complete": False, "why": why}
    logger.warning(f"{short}: KHU's calendar page is not enough: {why}. Reading the pages of its {len(clubs)} clubs instead")
    polite_delay()
    found = scrape_league_results_via_teams(league_key, clubs)
    if found.get("matches") and not found.get("incomplete"):
        return {"matches": found["matches"], "complete": True, "why": ""}
    return {"matches": matches + [m for m in found.get("matches") or [] if m["match_url"] not in listed], "complete": False,
            "why": f"{why}; {found.get('teams_failed', 0)} club page(s) failed too"}


def _finals(matches: list) -> set:
    return {(m.get("match_url"), m.get("home_score"), m.get("away_score")) for m in matches if m.get("state") == "FT"}


def refresh_fixtures_results(only_leagues=None):
    """
    Read every league's games from KHU (one calendar page per league, see _read_league), lay corrections, PDF fixtures
    and results entered by hand over them, and tell the followers what is new: live, goal, full time.

    only_leagues: the quick look at the leagues with a game on now. The others are taken as last read, and a league
    with a new final score gets its table read again too.
    """
    try:
        quick = only_leagues is not None
        all_matches = []
        errors = []
        stale_leagues = []   # leagues that still show (some) games of an earlier read
        fresh_scraped = 0    # matches genuinely scraped this cycle
        complete_shorts = set()   # leagues read in FULL this cycle
        silent = 0           # leagues in a row that gave nothing: at two, KHU's site is not answering

        for league_key, league in LEAGUES.items():
            held = _held_games(league_key)
            if quick and (league_key not in only_leagues or silent > 1):
                all_matches.extend(dict(m) for m in held)
                continue
            read = _read_league(league_key, held, ask_clubs=not quick and silent < 2)
            matches, silent = read["matches"], 0 if read["matches"] else silent + 1
            if read["complete"]:
                complete_shorts.add(league["short"])
            if read["complete"] or quick:
                fresh_scraped += len(matches)
            if matches:
                # Never let a partial read erase what users already see: the games it lacks stay as they were.
                pages, keys = {m["match_url"] for m in matches} - {""}, {_result_signature(m) for m in matches}
                kept = [] if read["complete"] else [m for m in held if m.get("match_url") not in pages and _result_signature(m) not in keys]
                _khu_games[league_key] = matches + kept
            if not read["complete"]:
                errors.append({"league": league_key, "error": f"Not all of KHU's games could be read ({read['why']}); the earlier ones are kept."})
                stale_leagues.append(league_key)
            polite_delay()
            games = _held_games(league_key)
            if quick and _finals(games) != _finals(held):
                refresh_standings_for(league_key)
                polite_delay()
            all_matches.extend(dict(m) for m in games)
        if quick and not fresh_scraped:
            return False  # KHU gave nothing: everything stays as it is

        fixtures = _group_and_sort_matches([m for m in all_matches if m["state"] == "NS"])
        results = _group_and_sort_matches([m for m in all_matches if m["state"] == "FT"])
        live = _group_and_sort_matches([m for m in all_matches if m["state"] == "LIVE"])

        data = {
            "fixtures": fixtures,
            "results": results,
            "live": live,
            "total_fixtures": len(fixtures),
            "total_results": len(results),
            "total_live": len(live),
            "leagues_with_errors": errors,
            "scraped_at": datetime.now().isoformat(),
        }

        # ── Fix KHU's own mistakes (admin-entered corrections) ──
        # Before PDF/manual merging so those dedupe against the CORRECT teams.
        apply_match_corrections(data)

        # ── Re-apply any PDF-sourced fixtures on EVERY refresh ──
        # Without this, a scheduled scrape (every 15 min) would overwrite
        # the cache with whatever the live site currently has — including
        # nothing, during a genuine data gap — silently wiping out fixtures
        # that were only ever published as PDF. This keeps PDF fixtures
        # alive across every future refresh until the live site catches up
        # and merge_pdf_fixtures_into_scraped's dedup naturally drops them.
        pdf_matches = db.load_pdf_fixtures()
        if pdf_matches:
            merged = merge_pdf_fixtures_into_scraped(data.get("fixtures", []), pdf_matches)
            data["fixtures"] = _group_and_sort_matches(merged)
            data["total_fixtures"] = len(data["fixtures"])

        # ── Re-apply any manually-entered results on EVERY refresh ──
        # Same reasoning as the PDF-fixtures merge above, applied to
        # RESULTS: without this, a scheduled scrape would silently drop
        # a manually-entered result the moment the live scrape runs
        # again (since it rebuilds "results" from scratch each time).
        # merge_manual_results_into_scraped only fills gaps — a result
        # the live scrape already found for that match is never
        # overwritten by a manual entry.
        if AUTO_RETIRE and not quick:
            try:
                put_results_on_khus_day(data)
            except Exception as e:  # noqa: BLE001 — must never break a refresh
                logger.error(f"Results under a wrong date were not moved ({type(e).__name__})")
        manual_results = [r for r in db.load_manual_results() if r.get("league_short") != _po.SHORT or _season_of(r) == _playoff_season()]  # old play-offs are history
        if manual_results:
            merged_results = merge_manual_results_into_scraped(data.get("results", []), manual_results)
            data["results"] = _group_and_sort_matches(merged_results)
            data["total_results"] = len(data["results"])

        # ── Games somebody is scoring at the ground right now (ground.py) ──
        _ground.lay_over(data, _ground.games(db).values(), _match_key, _ground.clock())

        # ── Backfill missing team logos from standings data ──
        # Standings scrapes reliably carry real logo URLs; fixtures/results
        # scrapes and PDF-sourced fixtures often don't. This fills the gap
        # using whatever we already have on file, without ever overwriting
        # a logo a match already has.
        logo_lookup = build_team_logo_lookup()
        if logo_lookup:
            fuzzy_records = build_fuzzy_team_records()
            filled = 0
            filled += backfill_match_logos(data.get("fixtures", []), logo_lookup, fuzzy_records)
            filled += backfill_match_logos(data.get("results", []), logo_lookup, fuzzy_records)
            filled += backfill_match_logos(data.get("live", []), logo_lookup, fuzzy_records)
            if filled:
                logger.info(f"Backfilled {filled} missing team logo(s) from standings data")

        # ── Goal scorers and cards: those entered by hand, else KHU's match sheets ──
        add_match_sheets(data)

        # Success means the LIVE SCRAPE produced something this cycle.
        # PDF/manual entries and carried-over data must not count — they
        # exist even when scraping is totally blocked, and counting them
        # would hide the failure from the circuit breaker and status.
        success = fresh_scraped > 0

        # ── Match-day alerts: compare with the previous snapshot ──
        # (live now / goal / full time; see matchday_push.py for the rules)
        prev_data = cache.get("fixtures_results")
        try:
            entered = {_match_key(m) for lists in (prev_data or {}, data) for m in lists.get("live") or [] if m.get("source") == "ground"}  # _ground_tell has those
            matchday_events = [e for e in matchday_push.detect_score_events(prev_data, data) if _match_key(e["match"]) not in entered]
        except Exception as e:  # noqa: BLE001 — alerts must never break a refresh
            logger.error(f"Match-day alert detection skipped ({type(e).__name__})")
            matchday_events = []

        data["stale_leagues"] = stale_leagues
        # A quick look finds nothing new most of the time: then there is nothing to write. The archive follows with the
        # next full refresh; until then this season's results come from the cache everywhere.
        if not quick or any(data[bucket] != (prev_data or {}).get(bucket) for bucket in ("fixtures", "results", "live")):
            db.save_fixtures_results(data, success=success)
        data["_cache_scraped_at"] = datetime.now().isoformat()
        data["_cache_success"] = success
        cache["fixtures_results"] = data
        _ground_show()  # what came in from a ground in the meantime
        if not quick:
            archive_current_matches()

        # ── Delete hand-made edits KHU has now caught up with ──
        # Only after a full, successful refresh (never a quick look).
        if success and not quick:
            try:
                retire_caught_up_manual_edits(data, complete_shorts)
            except Exception as e:  # noqa: BLE001 — cleanup must never break a refresh
                logger.error(f"Auto-retire of manual edits skipped ({type(e).__name__})")

        # ── Re-derive standings overlays with the NEW results snapshot ──
        # The standings scrape ran earlier in this same cycle; this pass
        # uses the just-updated results list, so a manual result stops
        # affecting the table in the SAME refresh that the live scrape
        # first publishes it — not one cycle late. The reverse holds too:
        # while a match stays unpublished, its manual entry keeps the
        # table correct with no extra bookkeeping.
        if db.load_manual_results() or _derived_leagues_safe():
            for league_key in LEAGUES:
                recompute_league_standings(league_key)

        # ── Send match-day alerts (followers of either team, the match or a scorer; see matchday_push.py) ──
        try:
            matchday_push.send_events(matchday_events, _followed_as)
            _scorer_alerts()
        except Exception as e:  # noqa: BLE001
            logger.error(f"Match-day alerts failed ({type(e).__name__})")

        if success:
            logger.info(
                f"✅ fixtures/results{' (quick look: ' + ', '.join(LEAGUES[k]['short'] for k in only_leagues) + ')' if quick else ''}: {data.get('total_live',0)} live, "
                f"{data.get('total_fixtures',0)} fixtures, {data.get('total_results',0)} results"
                + (f" | {len(matchday_events)} match-day alert(s)" if matchday_events else "")
            )
        else:
            logger.warning("⚠️ fixtures/results scrape returned nothing new — previous scraped data kept")
        return success
    except Exception as e:
        logger.error(f"❌ fixtures/results: exception — {e}")
        return False


_refresh_lock = threading.Lock()

LIVE_WATCH_MINUTES = int(os.environ.get("KHU_LIVE_WATCH_MINUTES", "2"))
_looks_failed = 0  # quick looks in a row that got nothing from KHU


def _leagues_on(now=None) -> list:
    """The leagues where a score can change in the next minutes: those with a game KHU shows as live, or one of today
    (Kenya time) that has started and has no final score yet, or started less than three hours ago."""
    fr, now = cache.get("fixtures_results") or {}, now or matchday_push.kenya_now()
    shorts = {m.get("league_short") for m in fr.get("live") or []}
    for m in [*(fr.get("fixtures") or []), *(fr.get("results") or [])]:
        start = _parse_match_date(m.get("date", ""))  # midnight when KHU gives no time
        if start.date() == now.date() and start <= now and (m.get("state") != "FT" or now - start < timedelta(hours=3)):
            shorts.add(m.get("league_short"))
    return [key for key, league in LEAGUES.items() if league["short"] in shorts]


def refresh_live_watch():
    """The quick look: while games are on, read the calendar page of their leagues every LIVE_WATCH_MINUTES (one page
    per league, however many games it has today), so scores and finals show within minutes instead of with the next full
    refresh. Nothing happens when no game is on, while a full refresh runs or while the circuit breaker is open."""
    global _looks_failed
    if LIVE_WATCH_MINUTES <= 0 or _looks_failed > 1:
        return False  # after two looks for nothing, wait for a full refresh that works
    keys = _leagues_on()
    if not keys or not db.should_attempt_scrape(cooldown_seconds=300):
        return False
    if not _refresh_lock.acquire(blocking=False):
        return False
    try:
        ok = refresh_fixtures_results(only_leagues=keys)
        _looks_failed = 0 if ok else _looks_failed + 1
        if ok:
            cache["last_live_watch"] = datetime.now().isoformat()
        return ok
    finally:
        _refresh_lock.release()


def refresh_all_data(force: bool = False):
    """
    Single-flight wrapper: the first scrape on boot, the 15-minute
    scheduler and a manual refresh can all fire at once. Running two full
    scrapes together doubles the load on KHU's server and lets the two
    runs overwrite each other's cache — so a second caller simply skips.
    """
    if not _refresh_lock.acquire(blocking=False):
        logger.info("⚪ A refresh is already running — skipping this one")
        return False
    try:
        _refresh_all_data_locked(force)
        return True
    finally:
        _refresh_lock.release()


def _refresh_all_data_locked(force: bool = False):
    """
    Refresh every league + homepage. Called on startup, every 15 minutes
    (scheduled/automatic), and on manual refresh (force=True).

    Circuit breaker behavior:
      - Scheduled calls (force=False) respect the breaker — if it's OPEN
        and still in cooldown, we skip the real scrape entirely and just
        keep serving cache. This stops us hammering a struggling KHU server.
      - Manual calls (force=True) always attempt a real scrape, since a
        user action is a stronger signal than a scheduled guess — this
        matches how Gmail/Twitter/FotMob treat pull-to-refresh.
    """
    global _looks_failed
    logger.info("═" * 50)

    if not force and not db.should_attempt_scrape(cooldown_seconds=300):
        logger.info("⚪ Skipping scheduled refresh — circuit breaker OPEN, serving cache only")
        cache["status"] = "cached" if cache["standings"] else cache["status"]
        return

    logger.info(f"Starting full data refresh... (force={force})")
    cache["last_refresh_attempt"] = datetime.now().isoformat()

    results = []
    for league_key in LEAGUES:
        results.append(refresh_standings_for(league_key))
        # Space out the per-league requests — see scraper.polite_delay();
        # it also automatically slows further while a bot-verification
        # interstitial is "warm".
        polite_delay()
    results.append(refresh_fixtures_results())

    any_success = any(results)
    all_success = all(results)
    if any_success:
        _looks_failed = 0

    # Update circuit breaker based on this cycle's overall outcome
    db.record_scrape_result(success=any_success, failure_threshold=3)

    if all_success:
        cache["status"] = "live"
    elif any_success:
        cache["status"] = "partial"
    else:
        cache["status"] = "error"

    if any_success:
        cache["last_refresh_success"] = datetime.now().isoformat()

    breaker_state = db.get_circuit_state()
    logger.info(f"Refresh complete — status: {cache['status']} | circuit: {breaker_state['state']}")
    logger.info("═" * 50)


def load_from_cache_on_boot():
    """
    Load whatever we have in SQLite immediately on startup,
    so the API can respond instantly even before the first live scrape finishes.
    """
    _lseasons.restore(db, LEAGUES_BY_SHORT)  # first: everything below depends on the season each league shows
    logger.info(f"Loading cached data from {dbconn.backend_name()} (instant boot)...")
    cached_standings = db.load_all_standings()
    for key, data in cached_standings.items():
        cache["standings"][key] = data
        _pristine_standings[key] = copy.deepcopy(data.get("standings", []))
    cached_fr = db.load_fixtures_results()
    if cached_fr:
        for m in cached_fr.get("results") or []:
            m.pop("entered_by", None)  # a copy saved before these names were left out of the public lists
        add_match_sheets(cached_fr)
        cache["fixtures_results"] = cached_fr

    # ── Re-apply every overlay (manual-result effects + corrections)
    # BEFORE any scrape runs. Rows in the database are the raw pristine
    # scrape; without this pass a cold start shows the table WITHOUT any
    # manual data until the first successful scrape — which, while KHU's
    # site is stale or unreachable, could be indefinitely. This is the
    # boot half of "manual entry is the backup when scraping is down".
    for key in list(cache["standings"].keys()):
        recompute_league_standings(key)

    archive_current_matches()

    if cached_standings or cached_fr:
        cache["status"] = "cached"
        logger.info(f"Loaded {len(cached_standings)} cached leagues from previous run")
    else:
        cache["status"] = "starting"
        logger.info("No previous cache found — this is a fresh start")


# ── Scheduler: refresh every 15 minutes ──
scheduler = BackgroundScheduler()
scheduler.add_job(refresh_all_data, "interval", minutes=REFRESH_INTERVAL_MINUTES)
if LIVE_WATCH_MINUTES > 0:
    # Half a minute out of step: a quick look that starts in the same second as a full refresh would make that one skip.
    scheduler.add_job(refresh_live_watch, "interval", minutes=LIVE_WATCH_MINUTES,
                      id="live_watch", max_instances=1, coalesce=True, replace_existing=True,
                      next_run_time=datetime.now() + timedelta(minutes=LIVE_WATCH_MINUTES, seconds=30))
scheduler.start()


@app.on_event("startup")
async def startup_event():
    db.init_db()
    seed_pdf_fixtures_from_file()
    seed_manual_results_from_file()
    seed_team_stats_from_file()
    seed_player_stats_from_file()
    seed_agents_from_env()
    seed_tournaments_from_file()
    push.init_push_table()
    load_from_cache_on_boot()
    # Run the first refresh in the background: it makes 16 polite requests
    # and takes about half a minute (minutes if bot-protection slows it down).
    # Doing it inline kept the server from accepting connections until it
    # ended, which can fail Render's health check on deploy / cold start.
    logger.info("KHU API starting up — kicking off first live scrape in the background...")
    threading.Thread(target=refresh_all_data, name="initial-refresh", daemon=True).start()
    threading.Thread(target=add_past_data, name="past-data", daemon=True).start()


# ══════════════════════════════════════════════════════
# HELPERS
# ══════════════════════════════════════════════════════

def annotate_staleness(data: dict) -> dict:
    """Add a human-readable staleness flag to any cached payload."""
    if not data:
        return data
    scraped_at = data.get("_cache_scraped_at") or data.get("scraped_at")
    if scraped_at:
        age = db.cache_age_seconds(scraped_at)
        data["_cache_age_seconds"] = age
        data["_is_stale"] = age > STALE_THRESHOLD_SECONDS
    return data


# ══════════════════════════════════════════════════════
# ENDPOINTS
# ══════════════════════════════════════════════════════

@app.get("/")
def root():
    return {
        "app": "Kenya Hockey Union API",
        "version": "1.1.0",
        "status": cache["status"],
        "last_refresh_attempt": cache["last_refresh_attempt"],
        "last_refresh_success": cache["last_refresh_success"],
        "endpoints": [
            "/api/fixtures", "/api/results",
            "/api/standings/{league_key}", "/api/standings/all",
            "/api/leagues", "/api/refresh", "/api/health",
        ],
    }


_PROCESS_STARTED = time.time()
try:
    HEALTH_MAX_AGE_MINUTES = max(REFRESH_INTERVAL_MINUTES * 2, int(os.environ.get("KHU_HEALTH_MAX_AGE_MINUTES", "45")))
except ValueError:
    HEALTH_MAX_AGE_MINUTES = 45
_HEALTH_STARTUP_GRACE_SECONDS = 600


def _health_problems(breaker_state: dict) -> list:
    """Plain-English reasons the scraper is NOT keeping the data fresh. Empty list = healthy.
    Used by /api/health?strict=1 so an outside uptime monitor can alert when the scraper stalls."""
    problems = []
    if str(breaker_state.get("state", "")).upper() == "OPEN":
        problems.append("KHU scraping is paused: the circuit breaker is open after repeated failures.")
    last_ok = cache.get("last_refresh_success")
    if last_ok:
        try:
            age_min = (datetime.now() - datetime.fromisoformat(last_ok)).total_seconds() / 60
        except ValueError:
            age_min = None
        if age_min is not None and age_min > HEALTH_MAX_AGE_MINUTES:
            problems.append(f"The last successful refresh from KHU was {int(age_min)} minutes ago (limit {HEALTH_MAX_AGE_MINUTES}).")
    elif time.time() - _PROCESS_STARTED > _HEALTH_STARTUP_GRACE_SECONDS:
        problems.append("No successful refresh from KHU since this server started.")
    return problems


@app.get("/api/health")
def health(strict: str = ""):
    """Status for humans and monitors. Plain call: always 200 with the details. With ?strict=1 the answer is 503
    (same details plus a "problems" list) when the scraper is stalled, so an uptime monitor can alert on it."""
    breaker_state = db.get_circuit_state()
    body = {
        "status": cache["status"],
        "last_refresh_attempt": cache["last_refresh_attempt"],
        "last_refresh_success": cache["last_refresh_success"],
        "last_live_watch": cache.get("last_live_watch"),
        "leagues_cached": len(cache["standings"]),
        "fixtures_results_cached": cache["fixtures_results"] is not None,
        "circuit_breaker": {
            "state": breaker_state["state"],
            "consecutive_failures": breaker_state["consecutive_failures"],
            "opened_at": breaker_state["opened_at"],
        },
        # When KHU's host last served a browser-verification interstitial
        # to the scraper (None = never this process). If this keeps
        # updating while circuit_breaker stays CLOSED, the site is
        # protected but our requests are still getting through sometimes.
        "scraper": get_last_challenge_info(),
        "refresh_interval_minutes": REFRESH_INTERVAL_MINUTES,
        "database": dbconn.backend_name(),
    }
    if strict.strip().lower() in ("1", "true", "yes", "on"):
        problems = _health_problems(breaker_state)
        body["healthy"] = not problems
        body["problems"] = problems
        if problems:
            return JSONResponse(status_code=503, content=body, headers={"Cache-Control": "no-store"})
    return body


# ══════════════════════════════════════════════════════
# TEAM LOGO PROXY
# ══════════════════════════════════════════════════════
# Why this exists: the browser loading team crest <img> tags directly
# from kenyahockeyunion.org can fail even when the URL is 100% correct
# — most likely due to hotlink/referrer protection on their WordPress
# host, which our backend's own scrape requests don't hit because
# `requests` doesn't send a browser-style Referer header the way a
# real <img> tag load does. Routing every logo through our own backend
# sidesteps this: our server fetches the image (using the same browser-
# like HEADERS our scraper already uses successfully) and streams it
# back under our own domain, so the browser never talks to KHU's
# server directly for images at all.
_LOGO_CACHE: dict = {}  # url -> (content_bytes, content_type) — small in-memory cache
_LOGO_CACHE_MAX_ENTRIES = 500
# All of them together. The count alone was no limit: one 2 MB picture, asked for with ?x=1, ?x=2 and so on, is a new
# address every time, and 500 of those would have needed 1 GB, twice what the server has.
_LOGO_CACHE_MAX_BYTES = 40 * 1024 * 1024
_LOGO_FAILED: dict = {}  # url -> time of last failed fetch (so repeated bad requests never reach KHU)
_LOGO_FAIL_SECONDS = 600
_logo_lock = threading.Lock()


class _Turns:
    """How often visitors can make this server ask KHU's site for something: so many at once, so many a minute, all
    visitors together. Every request waits for KHU in one of the 40 threads that serve everybody, and that can be a
    minute or more when KHU's site is slow or shows its "one moment" page. One visitor opening 45 match pages made the
    list of leagues take 21 seconds for all others. And KHU blocks our address when it is asked too much."""

    def __init__(self, at_once: int, a_minute: int):
        self._free, self._a_minute = threading.BoundedSemaphore(at_once), a_minute
        self._lock, self._given = threading.Lock(), collections.deque()

    def take(self) -> bool:
        """True: go ahead, and call done() afterwards. False: do without. Never waits."""
        if not self._free.acquire(blocking=False):
            return False
        with self._lock:
            now = time.time()
            while self._given and now - self._given[0] >= 60:
                self._given.popleft()
            if len(self._given) < self._a_minute:
                self._given.append(now)
                return True
        self._free.release()
        return False

    def done(self):
        self._free.release()


# Crests wait for KHU in threads of their own, so that slow ones hold up nothing but each other.
_LOGO_THREADS = ThreadPoolExecutor(max_workers=8, thread_name_prefix="logo")
# For addresses that are in none of our tables and lists: old clubs, news pictures, and whatever a stranger makes up.
_LOGO_TURNS = _Turns(at_once=4, a_minute=30)


def _is_khu_image_url(url: str) -> bool:
    """True only for http(s) URLs whose HOST is kenyahockeyunion.org (or www.)."""
    return is_allowed_khu_url(url)


def _is_khu_logo_url(url: str) -> bool:
    """A logo/photo address, not just any page on KHU's host. The image proxy used to accept ANY path there, so a
    visitor could make this server request arbitrary KHU pages (search results, admin paths, feeds) at up to 240 a
    minute per address; KHU already blocks our server's address when it sees too much traffic. Images live under
    /wp-content/ (uploads and plugin images), so only that is accepted."""
    if len(url or "") > 300 or not _is_khu_image_url(url):
        return False
    from urllib.parse import urlparse
    path = urlparse(url).path
    return path.startswith("/wp-content/") and ".." not in path and "\\" not in path and "%2e" not in path.lower()


_LOGO_MAX_BYTES = 2 * 1024 * 1024
# SVG is deliberately NOT allowed: it can carry scripts.
_LOGO_TYPES = ("image/png", "image/jpeg", "image/jpg", "image/gif", "image/webp", "image/x-icon", "image/vnd.microsoft.icon")


def _remember_logo_failure(url: str):
    if len(_LOGO_FAILED) >= _LOGO_CACHE_MAX_ENTRIES:
        _LOGO_FAILED.pop(next(iter(_LOGO_FAILED)), None)
    _LOGO_FAILED[url] = time.time()


_LOGO_SIZE = re.compile(r"-\d+x\d+(?=\.\w+$)")  # "butali-150x150.jpg": WordPress keeps the picture as it was uploaded as "butali.jpg"


def _is_our_logo(url: str) -> bool:
    """Whether a picture's address is in the tables, the match lists or our record of clubs, as it is there or in full
    size (the pictures fans share are drawn with that one)."""
    ours = lambda known: bool(known) and url in (known, _LOGO_SIZE.sub("", known))
    fr = cache.get("fixtures_results") or {}
    return (any(ours(r.get("team_logo_url")) for t in list(cache["standings"].values()) for r in t.get("standings") or [])
            or any(ours(m.get("home_logo_url")) or ours(m.get("away_logo_url")) for key in ("results", "fixtures", "live") for m in fr.get(key) or [])
            or any(ours(_pdata.badge(club)) for club in _pdata.clubs()))


def _fetch_logo(url: str):
    """Fetch (and cache) a KHU-hosted logo. Returns (bytes, content_type)."""
    if time.time() - _LOGO_FAILED.get(url, 0) < _LOGO_FAIL_SECONDS:  # a bad address is not retried against KHU for a while
        raise HTTPException(status_code=404, detail="Could not fetch logo image.")
    kept = _LOGO_CACHE.get(url)  # another visitor may have fetched it while this one waited
    if kept or _is_our_logo(url):
        return kept or _download_logo(url)
    if not _LOGO_TURNS.take():
        raise HTTPException(status_code=503, detail="Too many pictures at once. Please try again in a minute.", headers={"Retry-After": "60"})
    try:
        return _download_logo(url)
    finally:
        _LOGO_TURNS.done()


def _download_logo(url: str):
    try:
        resp = safe_get(_KHU_SCRAPER, url, headers=SCRAPER_HEADERS, timeout=10, stream=True)
        resp.raise_for_status()
        declared = int(resp.headers.get("Content-Length") or 0)
        if declared > _LOGO_MAX_BYTES:
            resp.close()
            _remember_logo_failure(url)
            raise HTTPException(status_code=413, detail="Image too large.")
        body = b""
        for chunk in resp.iter_content(65536):
            body += chunk
            if len(body) > _LOGO_MAX_BYTES:
                resp.close()
                _remember_logo_failure(url)
                raise HTTPException(status_code=413, detail="Image too large.")
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Logo proxy fetch failed for {url}: {e}")
        _remember_logo_failure(url)
        raise HTTPException(status_code=404, detail="Could not fetch logo image.")

    content_type = (resp.headers.get("Content-Type", "") or "").split(";")[0].strip().lower()
    if content_type not in _LOGO_TYPES:
        _remember_logo_failure(url)
        raise HTTPException(status_code=415, detail="URL did not return a supported image.")

    # Simple bounded in-memory cache — logos rarely change, no need to
    # re-fetch from KHU on every single page load. Evict the oldest entries
    # if we hit the cap, rather than growing unbounded.
    with _logo_lock:
        _LOGO_CACHE[url] = (body, content_type)
        size = sum(len(kept) for kept, _ in _LOGO_CACHE.values())
        while len(_LOGO_CACHE) > _LOGO_CACHE_MAX_ENTRIES or size > _LOGO_CACHE_MAX_BYTES:
            size -= len(_LOGO_CACHE.pop(next(iter(_LOGO_CACHE)))[0])
    return body, content_type


async def _logo(url: str, request: Request):
    _rate_limit(request, "logo", 240, 60)
    if not _is_khu_logo_url(url):
        raise HTTPException(status_code=400, detail="Only kenyahockeyunion.org image URLs are allowed.")
    return _LOGO_CACHE.get(url) or await asyncio.get_running_loop().run_in_executor(_LOGO_THREADS, _fetch_logo, url)


@app.get("/api/logo")
async def proxy_logo(url: str, request: Request):
    """
    Fetch a team logo server-side and stream it back. Only allows URLs
    on kenyahockeyunion.org's own domain — this is NOT a general-purpose
    open proxy, just a narrow fix for one specific image-loading problem.
    """
    content, content_type = await _logo(url, request)
    return Response(content=content, media_type=content_type, headers={
        "Cache-Control": "public, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox",
    })


@app.get("/api/logo-data")
async def proxy_logo_data(url: str, request: Request):
    """
    Same logo, but as a JSON data URL. Used by the share-card generator:
    a data URL can always be drawn onto a canvas and exported, with none
    of the cross-origin image/caching pitfalls of a plain <img> load.
    """
    import base64
    content, content_type = await _logo(url, request)
    return {"data_url": f"data:{content_type};base64,{base64.b64encode(content).decode('ascii')}"}


@app.get("/api/leagues")
def get_leagues():
    """
    Returns leagues in LEAGUE_DISPLAY_ORDER (PLM, PLW, SLM, SLW, then
    National League zones) rather than LEAGUES dict insertion order,
    which is separately optimized for scraping/scheduling sequence.
    """
    ordered_keys = [k for k in LEAGUE_DISPLAY_ORDER if k in LEAGUES]
    # Safety net: include any league not explicitly listed, so a future
    # addition to LEAGUES never silently disappears from this endpoint.
    ordered_keys += [k for k in LEAGUES if k not in ordered_keys]

    return {
        "leagues": [
            {"key": key, "name": LEAGUES[key]["name"], "short": LEAGUES[key]["short"], "url": LEAGUES[key]["url"]}
            for key in ordered_keys
        ]
    }


@app.get("/api/live")
def get_live_matches():
    """Matches currently in progress (state == LIVE)."""
    data = cache.get("fixtures_results")
    if not data:
        raise HTTPException(status_code=503, detail="No match data available yet.")
    data = annotate_staleness(dict(data))
    # A match an admin/agent has marked postponed/abandoned/cancelled is not
    # "live" any more — it moves to the Fixtures tab with its explanation.
    live = _paged(m for m in _with_status(data.get("live", []))
                  if (m.get("status_info") or {}).get("status") not in _OFF_LIVE_STATUSES)
    return {
        "live": live,
        "total": len(live),
        "now": int(time.time()),  # for the clock of a game: a phone's own can be wrong
        "source": "kenyahockeyunion.org",
        "scraped_at": data.get("_cache_scraped_at"),
        "is_stale": data.get("_is_stale", False),
    }


# ══════════════════════════════════════════════════════
# MATCH ARCHIVE + MATCH STATUS (postponed / abandoned / ...)
# ══════════════════════════════════════════════════════

def _paged(matches) -> list:
    """Matches as they go out to the app: every one has its page there, also those KHU has none for (match_plan.own_page)."""
    return [m if m.get("match_url") else {**m, "match_url": _mplan.own_page(m)} for m in matches]


def _match_key(m: dict) -> str:
    """Stable identity: LEAGUE|home|away|YYYY-MM-DD (same rule as results/PDF)."""
    return "|".join([
        (m.get("league_short") or "").strip().upper(),
        (m.get("home_team") or "").strip().lower(),
        (m.get("away_team") or "").strip().lower(),
        match_calendar_date_key(m.get("date", "")),
    ])


def _archive_item(m: dict) -> tuple:
    """(key, game) for database.archive_matches, which files a game under the year of its date unless "season" says otherwise."""
    key, season = _match_key(m), _season_of(m)
    return key, m if season == key.rsplit("|", 1)[1][:4] else {**m, "season": season}


def _each_once(games) -> list:
    """[(key, game)] for the archive, each game once: a game can come as KHU's copy and again from the season's PDF or a
    result entered by hand. The first copy counts and takes only what it lacks from the others: the ground from the
    PDF, KHU's page for a result entered by hand."""
    out = {}
    for m in games:
        if m.get("home_team") and m.get("away_team") and m.get("date"):
            key, m = _archive_item(m)
            first = out.get(key, m)
            out[key] = {**first, **{f: m[f] for f in ("venue", "match_no", "match_url", "home_team_url", "away_team_url", "home_logo_url", "away_logo_url")
                                    if m.get(f) and not first.get(f)}}
    return list(out.items())


def archive_current_matches():
    """Copy everything the cache currently shows into the permanent archive.
    Never raises (a failed archive write must not break a refresh)."""
    try:
        fr = cache.get("fixtures_results") or {}
        # a game being scored at the ground has no final score yet: the archive waits for that
        items = _each_once(m for games in (fr.get("live"), fr.get("results"), fr.get("fixtures"), db.load_pdf_fixtures()) for m in games or [] if m.get("source") != "ground")
        n = db.archive_matches(items)
        if n:
            _due_kept.clear()
            logger.info(f"Match archive: {n} new/updated record(s)")
        moved = _th.moved_copies(items)
        if moved:
            db.delete_archive_matches(moved)
            _th.drop(moved)
            logger.info(f"Match archive: {len(moved)} old copy(ies) of games KHU moved to another day or shows with home and away swapped removed")
    except Exception as e:  # noqa: BLE001
        logger.error(f"Match archive failed: {type(e).__name__}: {e}")


_status_cache = {"at": 0.0, "data": {}}


def _statuses() -> dict:
    """Match statuses, re-read from the database at most every 20 seconds. Without the name of who set each one: they
    go out to everybody."""
    if time.time() - _status_cache["at"] > 20:
        try:
            _status_cache["data"] = {k: {f: v for f, v in s.items() if f != "updated_by"} for k, s in db.load_match_statuses().items()}
        except Exception as e:  # noqa: BLE001
            logger.error(f"Could not load match statuses: {type(e).__name__}")
        _status_cache["at"] = time.time()
    return _status_cache["data"]


def _status_changed():
    _status_cache["at"] = 0.0


def _played_since(m: dict, info: dict) -> bool:
    """The game was played after all, so its notice says nothing any more: the app shows a notice instead of a score. True
    for the score of a moved game once its new time has come, and for a score entered by hand. Not for KHU's own score of a
    game that was put off or called off (KHU writes 0-0 there), nor for a game that was stopped or awarded."""
    if m.get("home_score") is None or m.get("state") == "LIVE":
        return False
    if info["status"] == "rescheduled" and _parse_match_date(info.get("new_date") or "") <= matchday_push.kenya_now():
        return True
    return m.get("source") == "manual" and info["status"] in ("postponed", "rescheduled", "suspended", "cancelled")


def _with_status(matches: list) -> list:
    """Copies of matches with `status_info` attached where an admin/agent set one.
    A rescheduled match shows at its NEW date, remembering `original_date`."""
    sts = _statuses()
    if not sts:
        return matches
    out = []
    for m in matches:
        info = sts.get(_match_key(m))
        if not info:
            out.append(m)
            continue
        over = _played_since(m, info)
        m2 = {**m} if over else {**m, "status_info": info}
        if over and _parse_match_date(info.get("new_date") or "") > matchday_push.kenya_now():
            pass  # played on its first day after all
        elif info["status"] == "rescheduled" and info.get("new_date"):
            m2["original_date"] = m.get("date", "")
            m2["date"] = info["new_date"]
        out.append(m2)
    return out


def _filter_future_fixtures(fixtures: list) -> list:
    """
    Drop any fixture whose scheduled kickoff has already passed. Shared
    by every place that shows an "upcoming" list — the main /api/fixtures
    endpoint AND team profiles — so a match that's passed disappears
    from BOTH consistently, not just one of them. (Originally this lived
    only inside get_fixtures(), which meant team profiles kept showing
    stale "upcoming" matches even after the main Fixtures tab was fixed.)

    Checked fresh every time this is called (not just at refresh time),
    so it's accurate to the actual current moment. Fixtures with an
    unparseable/missing date are deliberately KEPT rather than hidden —
    we can't confidently say they're in the past, and silently dropping
    data we're unsure about is worse than occasionally showing something
    that should've been filtered.
    """
    # Fixture times on KHU's site are Kenyan local time (EAT, UTC+3), but
    # the server clock is UTC — compare like with like, or a 15:00 match
    # would stay "upcoming" until 18:00 Nairobi time.
    now = datetime.now(timezone(timedelta(hours=3))).replace(tzinfo=None)

    def still_upcoming(m: dict) -> bool:
        raw = (m.get("date", "") or "").strip()
        dt = _parse_match_date(raw)
        if dt == datetime.min:
            return True
        if ":" not in raw:
            # A date with no kickoff time means "sometime that day" — keep it
            # all day instead of hiding it from midnight onwards.
            dt = dt + timedelta(days=1)
        return dt >= now

    return [m for m in fixtures if still_upcoming(m)]


_OFF_LIVE_STATUSES = ("postponed", "abandoned", "cancelled")
_PINNED_STATUSES = ("postponed", "suspended", "abandoned", "cancelled")
_NOTICE_DAYS = 21  # how long an unresolved notice stays on the main Fixtures tab


def _recent(iso: str, days: int) -> bool:
    try:
        return datetime.fromisoformat(iso) >= datetime.now() - timedelta(days=days)
    except (TypeError, ValueError):
        return True


def _upcoming_with_notices(data: dict) -> list:
    """Upcoming fixtures PLUS matches whose date has passed but that fans
    need an explanation for (postponed, suspended, abandoned, cancelled).
    A rescheduled match appears at its new date."""
    raw = _with_status(list(data.get("fixtures", [])) + list(data.get("live", [])))
    upcoming = _filter_future_fixtures([m for m in raw if m.get("state") != "LIVE"
                                         or (m.get("status_info") or {}).get("status") in _OFF_LIVE_STATUSES])
    # Whoever enters a score early in the day does it before the next look at KHU's lists: not a game to come any more.
    played = {_match_key(m) for m in (data.get("results") or []) if m.get("home_score") is not None}
    upcoming = [m for m in upcoming if not {_match_key(m), _match_key({**m, "date": m.get("original_date") or m.get("date", "")})} & played]
    have = {_match_key(m) for m in upcoming}
    extra = []
    for m in raw:
        info = m.get("status_info")
        if not info or info["status"] not in _PINNED_STATUSES:
            continue
        k = _match_key(m)
        if k in have or k in played or not _recent(info.get("updated_at"), _NOTICE_DAYS):
            continue
        have.add(k)
        extra.append(m)
    return _group_and_sort_matches(upcoming + extra, soonest_first=True) if extra else upcoming


@app.get("/api/fixtures")
def get_fixtures():
    data = cache.get("fixtures_results")
    if not data:
        # Live scrape hasn't succeeded yet (cold start / KHU site down). Serve the
        # saved official-calendar fixtures instead of an error page.
        pdf_matches = db.load_pdf_fixtures()
        if not pdf_matches:
            raise HTTPException(status_code=503, detail="No fixtures data available yet — try again shortly.")
        upcoming_only = _paged(_filter_future_fixtures(_group_and_sort_matches(pdf_matches)))
        return {
            "fixtures": upcoming_only,
            "total": len(upcoming_only),
            "source": "KHU official season calendar (live site not reachable yet)",
            "scraped_at": None,
            "is_stale": True,
        }
    data = annotate_staleness(dict(data))
    upcoming_only = _paged(_upcoming_with_notices(data)) + _filter_future_fixtures(_playoff_fixtures())

    return {
        "fixtures": upcoming_only,
        "total": len(upcoming_only),
        "source": "kenyahockeyunion.org",
        "scraped_at": data.get("_cache_scraped_at"),
        "is_stale": data.get("_is_stale", False),
        "cache_age_seconds": data.get("_cache_age_seconds"),
    }


@app.get("/api/results")
def results_list():
    # Sent as it is. FastAPI would first go through every value of this, by far the biggest list there is, and that took
    # four times as long as all the rest: one visitor asking for it again and again could keep the server busy.
    return JSONResponse(get_results())


def get_results() -> dict:
    data = cache.get("fixtures_results")
    if not data:
        raise HTTPException(status_code=503, detail="No results data available yet — try again shortly.")
    data = annotate_staleness(dict(data))

    results = _paged(_with_status(data.get("results", [])))
    # "most_recent" ignores league grouping entirely and sorts purely
    # by date across ALL leagues — used for the Home page preview,
    # where "3 most recent results anywhere" is the intent, not
    # "3 results from whichever league happens to be first."
    # Only the newest: with all of them every game went out twice, half of
    # the biggest answer there is. The app sorts "results" itself now; this
    # is for phones that still run an older version of it.
    most_recent = sorted(
        results,
        key=lambda m: _parse_match_date(m.get("date", "")),
        reverse=True,
    )[:60]

    return {
        "results": results,
        "most_recent": most_recent,
        "total": len(results),
        "source": "kenyahockeyunion.org",
        "scraped_at": data.get("_cache_scraped_at"),
        "is_stale": data.get("_is_stale", False),
        "cache_age_seconds": data.get("_cache_age_seconds"),
    }


# ── The National League play-offs (playoffs.py) ──
def _playoff_season() -> str:
    """The season whose play-offs show: the one a zone is playing, and the last one until a month after its final, also when
    KHU has started the next season in the meantime. "" when there are none."""
    years, now = {lg["year"] for key, lg in LEAGUES.items() if key.startswith("national_league_men")}, matchday_push.kenya_now()
    return next((season for season, games in sorted(_po.GAMES.items(), reverse=True)
                 if season in years or now < _parse_match_date(games[-1][4]) + timedelta(days=30)), "")


def _zone_table(zone: str, season: str) -> list:
    """The table of a zone in that season: the one being played, or the final one the app has kept."""
    key = f"national_league_men_{zone.lower()[0]}z"
    if LEAGUES[key]["year"] == season:
        return (cache["standings"].get(key) or {}).get("standings") or []
    kept = ((db.get_season_snapshot(season) or {}).get("data") or {}).get("leagues") or []
    return next((lg.get("standings") or [] for lg in kept if lg.get("short") == LEAGUES[key]["short"]), [])


def _playoff_club(name: str) -> dict:
    row = _find_standings_entry_for_team(name) or {}
    return {"team_url": row.get("team_url") or "", "logo_url": row.get("team_logo_url") or _pdata.badge(name)}


def _playoffs(changes: dict = None, without: str = "") -> tuple:
    """(season, its games as playoffs.games() has them): with the clubs that are sure, and the games that are on or over.
    changes, without: how it would be with these changes by the admin, and without the score of one game."""
    season, fr = _playoff_season(), cache.get("fixtures_results") or {}
    if not season:
        return "", {}
    played = {m["playoff"]: {**m, "is_live": key == "live"} for key in ("results", "live") for m in fr.get(key) or [] if m.get("league_short") == _po.SHORT and m.get("playoff") not in (None, "", without)}
    return season, _po.games(season, lambda zone: _zone_table(zone, season), _playoff_club, _po.changes(db, season) if changes is None else changes, played)


def _playoff_fixtures() -> list:
    """The play-off games to come as rows of the fixtures. One whose clubs are both sure has its page; the others name places."""
    out = []
    for g in _playoffs()[1].values():
        if not g["match"]:
            row = _with_status([_po.fixture(g)])[0]
            out += _paged([row]) if _po.known(g) else [row]
    return out


@app.get("/api/playoffs/nlm")
def get_nlm_playoff_bracket():
    """The National League play-offs: every game with its clubs, or who stands there now, and its score."""
    season, games = _playoffs()
    if not games:
        raise HTTPException(status_code=404, detail="KHU has not published the play-offs of this season yet.")

    def shown(g):
        m = g["match"] or {}
        side = lambda s: {"name": s["name"] or s["label"], "team_url": s["team_url"], "logo_url": s["logo_url"], "seed_label": s["label"] if s["name"] else "", "sure": s["sure"]}  # noqa: E731
        return {"id": g["id"], "home": side(g["home"]), "away": side(g["away"]), "date": g["date"], "venue": g["venue"], "status": "LIVE" if m.get("is_live") else "FT" if m else "TBA",
                **({k: m.get(k) for k in ("home_score", "away_score", "home_so", "away_so", "clock") if m.get(k) is not None}),
                "winner": "" if m.get("is_live") else _po.winner(m), "match_url": _paged([m or _po.fixture(g)])[0]["match_url"] if m or _po.known(g) else ""}

    by_id = {k: shown(g) for k, g in games.items()}
    return {"season": season, "quarter_finals": [by_id[f"QF{n}"] for n in (1, 2, 3, 4)], "semi_finals": [by_id["SF1"], by_id["SF2"]], "third_place": by_id["3RD"], "final": by_id["FINAL"],
            "now": int(time.time()), "scraped_at": datetime.now().isoformat()}


class PlayoffGame(BaseModel):
    """What the admin says about a play-off game. Whatever is empty is as KHU's list, the tables and the results have it."""
    game: str = Field(pattern="^(QF[1-4]|SF[12]|3RD|FINAL)$")
    home: str = Field(default="", max_length=120)
    away: str = Field(default="", max_length=120)
    date: str = Field(default="", max_length=20)
    venue: str = Field(default="", max_length=120)
    home_score: Optional[int] = Field(default=None, ge=0, le=99)
    away_score: Optional[int] = Field(default=None, ge=0, le=99)
    home_so: Optional[int] = Field(default=None, ge=0, le=99)
    away_so: Optional[int] = Field(default=None, ge=0, le=99)


def _playoffs_for_admin() -> dict:
    season, games = _playoffs()
    clubs = sorted({r["team"] for zone in ("Eastern", "Central", "Western", "Southern") for r in _zone_table(zone, season)}) if season else []
    kept = _po.changes(db, season) if season else {}
    return {"season": season, "clubs": clubs, "games": [{**{k: g[k] for k in ("id", "round", "date", "venue", "home", "away")}, "change": kept.get(g["id"]) or {},
            "result": {k: g["match"].get(k) for k in ("home_score", "away_score", "home_so", "away_so")} if g["match"] else None, "live": bool((g["match"] or {}).get("is_live"))} for g in games.values()]}


@app.get("/api/admin/playoffs")
def admin_playoffs(x_admin_token: str = Header(default="")):
    """The play-offs for the admin page: who stands where and why, and what was entered."""
    _admin_only(x_admin_token)
    return _playoffs_for_admin()


@app.post("/api/admin/playoffs")
def admin_playoffs_save(payload: PlayoffGame, x_admin_token: str = Header(default="")):
    """Put in a club, another day or ground, or the score of a play-off game. A score left out takes the one there was away."""
    _admin_only(x_admin_token)
    season, games = _playoffs()
    if payload.game not in games:
        raise HTTPException(status_code=404, detail="There are no play-offs now.")
    before, clubs, given = games[payload.game], _playoffs_for_admin()["clubs"], payload.dict()
    if any(given[at] and given[at] not in clubs for at in _po.SIDES) or (payload.home and payload.home == payload.away):
        raise HTTPException(status_code=400, detail="Choose two different clubs of the National League.")
    if payload.date and not re.fullmatch(r"\d{4}-\d\d-\d\d( \d\d:\d\d)?", payload.date) or payload.date and _parse_match_date(payload.date).year == 1:
        raise HTTPException(status_code=400, detail="The day must be written like 2027-01-29 15:00.")
    score, so = (payload.home_score, payload.away_score), (payload.home_so, payload.away_so)
    if (score[0] is None) != (score[1] is None) or (so[0] is None) != (so[1] is None):
        raise HTTPException(status_code=400, detail="Enter the goals of both sides.")
    if score[0] is not None and (score[0] == score[1]) != (so[0] is not None) or so[0] is not None and so[0] == so[1]:
        raise HTTPException(status_code=400, detail="A play-off game has a winner: a level score needs the shoot-out, and only a level one has it.")
    if before["match"] and before["match"].get("is_live"):
        raise HTTPException(status_code=409, detail="This game is being scored at the ground. Take that link back first.")
    listed = next(g for g in _po.GAMES[season] if g[0] == payload.game)
    wanted = {"home": payload.home, "away": payload.away, "venue": "" if payload.venue.strip() == listed[5] else payload.venue.strip(), "date": "" if payload.date == listed[4] else payload.date}
    g = _playoffs({**_po.changes(db, season), payload.game: wanted}, without=payload.game)[1][payload.game]
    if score[0] is not None and not _po.known(g):
        side = next(at for at in _po.SIDES if not g[at]["sure"])
        raise HTTPException(status_code=400, detail=f"Choose the {side} club in the list first: it is not certain yet who plays.")
    if before["match"]:
        old = _match_key(before["match"])
        _take_result_out(next((r["match_key"] for r in db.load_manual_results(over=True) if _match_key(r) == old), ""))
    _po.change(db, season, payload.game, wanted)
    if score[0] is not None:
        kept = before["match"] or {}
        same = all(kept.get(f"{at}_team") == g[at]["name"] for at in _po.SIDES)
        _put_result(_playoff_result({**_po.fixture(g), "home_score": score[0], "away_score": score[1], "home_so": so[0], "away_so": so[1], "entered_by": "admin",
                                     "scorers": kept.get("scorers") or [] if same else [], "cards": kept.get("cards") or [] if same else []}), _po.LEAGUE)
    return _playoffs_for_admin()


def _playoff_result(m: dict) -> dict:
    """A play-off game that is over, as a result entered by hand, with a line about its shoot-out."""
    note = _po.shootout_note(m)
    return {**{k: v for k, v in m.items() if v is not None and k != "score_note"}, "state": "FT", "source": "manual", **({"score_note": note} if note else {})}


@app.get("/api/standings/all")
def get_all_standings():
    if not cache["standings"]:
        raise HTTPException(status_code=503, detail="Standings not yet loaded — waiting for first successful scrape from kenyahockeyunion.org.")
    annotated = {k: _with_places(annotate_staleness(dict(v))) for k, v in cache["standings"].items()}
    return {"standings": annotated, "source": "kenyahockeyunion.org"}


@app.get("/api/teams/all")
def get_all_teams():
    """
    Flat list of every team across all 8 leagues, for the favorites
    onboarding picker — lets the frontend show one unified
    "which teams do you follow?" list without querying 8 endpoints.

    Includes team_url for every team, since that's the identity key
    used everywhere else (standings rows, match cards, push scoping).
    Teams without a captured profile link (rare scrape gaps) are still
    included using their name as a fallback key so they remain
    selectable, but won't scope push notifications until a real
    team_url is available for them.
    """
    if not cache["standings"]:
        raise HTTPException(status_code=503, detail="Teams not yet loaded — waiting for first successful scrape from kenyahockeyunion.org.")

    teams = []
    seen = set()
    for league_key, league_data in cache["standings"].items():
        league_name = league_data.get("league", league_key)
        league_short = league_data.get("short", "")
        for team in league_data.get("standings", []):
            name = team.get("team")
            team_url = team.get("team_url") or ""
            dedupe_key = team_url or name
            if name and dedupe_key not in seen:
                seen.add(dedupe_key)
                teams.append({"name": name, "team_url": team_url, "league": league_name, "league_short": league_short})

    teams.sort(key=lambda t: t["name"])
    return {"teams": teams, "total": len(teams)}


@functools.lru_cache(maxsize=1)
def _search_list(_minutes: int) -> dict:
    renamed = {old: c["now"] for old, c in _pdata.clubs().items() if c.get("now")}
    tables = [cache["standings"][k] for k in LEAGUES if k in cache["standings"]]
    return {"clubs": _slist.clubs(tables, [*_th.games(db.load_played_archive), *_th_live_rows()], renamed, _pdata.page, _pdata.badge, _th.league_gender),
            "players": _slist.players(_plists.people(db), _player_records(), _pp.added_by_hand(), _plists.hidden(db), _pp.player_id, _year_of),
            "cups": [{"id": t["id"], "name": t["name"], "date": t.get("start_date") or ""}
                     for t in sorted(db.load_tournaments(), key=lambda t: t.get("start_date") or "", reverse=True)]}


@app.get("/api/search/index")
def search_index(request: Request):
    """Every club, player and tournament the app's search can find (search_list.py). The phone keeps it and does the
    searching, so nobody's search words come here. Made anew every five minutes at most."""
    _rate_limit(request, "search", 30, 60)
    if not cache["standings"]:
        raise HTTPException(status_code=503, detail="Not loaded yet, try again in a moment.")
    return _search_list(int(time.time() // 300))


def _khu_blocks_us() -> bool:
    """The circuit breaker is open: KHU's site keeps refusing us. No visitor may make us ask it again, that can keep the
    block going."""
    try:
        return db.get_circuit_state().get("state") == "OPEN"
    except Exception as e:  # noqa: BLE001 - our own database is away, which says nothing about KHU
        logger.warning("Circuit breaker state not read: %s", type(e).__name__)
        return False


_table_asked: dict = {}  # league key -> when a visitor last made us read its table


@app.get("/api/standings/{league_key}")
def get_standings(league_key: str):
    if league_key not in LEAGUES:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown league '{league_key}'. Available: {list(LEAGUES.keys())}",
        )

    data = cache["standings"].get(league_key)

    if not data:
        # Nothing cached at all yet — try one synchronous scrape right now. One, not one for every visitor who asks:
        # each holds a thread for up to a minute, and a refresh that is running brings this table anyway.
        if time.time() - _table_asked.get(league_key, 0) > 300 and not _refresh_lock.locked() and not _khu_blocks_us():
            _table_asked[league_key] = time.time()
            logger.info(f"No cache for {league_key} — scraping live on demand...")
            refresh_standings_for(league_key)
        data = cache["standings"].get(league_key)
        if not data:
            raise HTTPException(status_code=503, detail="Could not fetch standings — KHU site may be down.")

    return _with_places(annotate_staleness(dict(data)))


@app.get("/api/whatif/{league_key}")
def games_left_in_league(league_key: str):
    """A league's table with the games still to be played, for the page where a fan picks their winners. Every club is at home
    to every other one once a season; KHU gives most games their day only a month ahead. left: [{home, away: the two as
    numbers of the list in `standings`, and, once KHU has them, date and venue}], those with a day first."""
    data = get_standings(league_key)
    rows, short, year = data.get("standings") or [], LEAGUES[league_key]["short"], LEAGUES[league_key]["year"]
    clubs, fr, now, games = {_club_key(r["team"]): n for n, r in enumerate(rows)}, cache.get("fixtures_results") or {}, _kenya_time(), {}

    def put(m, over):  # one game a day between two clubs: KHU may list it twice, also with the other club at home
        sides = tuple(clubs.get(_club_key(m.get(k) or "")) for k in ("home_team", "away_team"))
        if m.get("league_short") == short and None not in sides:
            games.setdefault(frozenset(sides), {}).setdefault(_parse_match_date(m.get("date") or "").date(), (sides, m, over))

    for m in fr.get("results") or []:
        if m.get("home_score") is not None and _season_of(m) == year:
            put(m, True)
    for m in _with_status([*(fr.get("fixtures") or []), *(fr.get("live") or [])]):
        status = (m.get("status_info") or {}).get("status")
        if status == "cancelled" or (status != "postponed" and _parse_match_date(m.get("date") or "").date() >= now.date()):
            put(m, status == "cancelled")
    left = []
    for h in range(len(rows)):
        for a in range(h + 1, len(rows)):
            here, legs, used = [g for _, g in sorted(games.get(frozenset((h, a)), {}).items())], [(h, a), (a, h)], set()
            for sides, m, over in sorted(here, key=lambda g: not g[2])[:2]:
                leg = sides if sides in legs else legs[0]  # two games are both legs, also when KHU lists them at the same club
                legs.remove(leg)
                if not over:
                    leg = leg if sides in used else sides
                    used.add(leg)
                    left.append({"home": leg[0], "away": leg[1], "date": m["date"], "venue": m.get("venue") or ""})
            left += [{"home": x, "away": y} for x, y in legs]
    left.sort(key=lambda g: ("date" not in g, _parse_match_date(g.get("date") or "")))
    return {"league": data.get("league") or LEAGUES[league_key]["name"], "short": short, "season": data.get("season") or year, "zones": _crec.zones(short, len(rows)),
            "standings": [{k: r.get(k) for k in _TABLE_KEYS} for r in rows], "left": left}


@app.post("/api/refresh")
def manual_refresh(x_admin_token: str = Header(default="")):
    """
    User-triggered refresh — attempts a real scrape even when the last
    scheduled one failed, because a user action is a stronger signal than a
    scheduled guess. But while the circuit breaker is OPEN (KHU is blocking
    us) only the admin can force one: a visitor's tap must not prolong a block. Same pattern as Gmail/Twitter/FotMob
    pull-to-refresh.

    Rate-limited to 1 per 5 minutes (and one scrape at a time) so nobody can hammer KHU.
    """
    # Only the admin may override it.
    if _khu_blocks_us() and not _is_admin(x_admin_token):
        raise HTTPException(status_code=503, detail="KHU's site is limiting us right now, so we are waiting before trying again. "
                                                    "The scores refresh by themselves as soon as it allows.")
    if not db.can_manual_refresh(min_interval_seconds=300):
        raise HTTPException(
            status_code=429,
            detail="Data was refreshed moments ago — please wait a few minutes before refreshing again."
        )
    if _refresh_lock.locked():
        return {
            "message": "A refresh is already running",
            "status": cache["status"],
            "last_refresh_success": cache["last_refresh_success"],
            "circuit_breaker_state": db.get_circuit_state()["state"],
        }

    logger.info("Manual refresh triggered by user — bypassing circuit breaker.")
    db.record_manual_refresh()
    # A full refresh takes half a minute or more — never hold the HTTP request open for it.
    threading.Thread(target=refresh_all_data, kwargs={"force": True}, name="manual-refresh", daemon=True).start()

    return {
        "message": "Refresh started",
        "status": cache["status"],
        "last_refresh_success": cache["last_refresh_success"],
        "circuit_breaker_state": db.get_circuit_state()["state"],
    }


# ──────────────────────────────────────────────
# ADMIN "ADD A FIXTURE" FORM
# ──────────────────────────────────────────────
# For matches KHU hasn't published yet (e.g. a club's "Gameday" poster). The
# fixture is stored with the KHU PDF fixtures (same table, tagged "admin-form"),
# so it survives every refresh and restart, drops out by itself once KHU lists the
# same match, and can never be overwritten by a PDF or the seed file.

class FixtureInput(BaseModel):
    league_short: str = Field(max_length=20)
    home_team: str = Field(max_length=120)
    away_team: str = Field(max_length=120)
    home_team_url: Optional[str] = Field(default="", max_length=500)
    away_team_url: Optional[str] = Field(default="", max_length=500)
    date: str = Field(max_length=32)
    venue: Optional[str] = Field(default="", max_length=120)


def _build_admin_fixture(league_short, home, away, home_url, away_url, date, venue, added_by) -> dict:
    """Validate and build one fixture record. Raises ValueError with a plain-English reason."""
    league = LEAGUES_BY_SHORT.get(str(league_short or "").strip().upper())
    if not league:
        raise ValueError(f"Unknown league '{league_short}'. Must be one of: {', '.join(sorted(LEAGUES_BY_SHORT))}")
    home, away = str(home or "").strip(), str(away or "").strip()
    if not home or not away:
        raise ValueError("Both teams are required.")
    if home.lower() == away.lower():
        raise ValueError("Home and away team can't be the same team.")
    parsed = _parse_match_date(str(date or "").strip())
    if not parsed or parsed.year == 1:
        raise ValueError("The date must look like 'YYYY-MM-DD HH:MM'.")
    return {
        "matchday": "", "date": str(date).strip(),
        "home_team": correct_team_name(home), "home_team_url": str(home_url or "").strip()[:500], "home_logo_url": "",
        "away_team": correct_team_name(away), "away_team_url": str(away_url or "").strip()[:500], "away_logo_url": "",
        "home_score": None, "away_score": None, "state": "NS", "match_url": "",
        "league": league["name"], "league_short": league["short"],
        "venue": str(venue or "").strip()[:120], "match_no": "", "is_first_leg": False,
        "source": "pdf",  # treated like any stored calendar fixture everywhere
        "added_by": str(added_by or "Admin")[:60],
    }


def _purge_fixture_from_cache(key: str) -> int:
    """Remove our stored copy of one fixture from the live cache (never KHU's own copy)."""
    current = cache.get("fixtures_results") or {}
    before = current.get("fixtures", []) or []
    after = [m for m in before if not (m.get("source") == "pdf" and _match_key(m) == key)]
    if len(after) == len(before):
        return 0
    updated = dict(current)
    updated["fixtures"] = after
    updated["total_fixtures"] = len(after)
    db.save_fixtures_results(updated, keep_timestamp=True)
    updated["_cache_scraped_at"] = current.get("_cache_scraped_at", datetime.now().isoformat())
    updated["_cache_success"] = current.get("_cache_success", True)
    cache["fixtures_results"] = updated
    return len(before) - len(after)


@app.post("/api/admin/fixtures/add")
def add_admin_fixture(payload: FixtureInput, x_admin_token: str = Header(default="")):
    """Add (or correct, if re-submitted with the same league/teams/date) one upcoming fixture."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    try:
        record = _build_admin_fixture(payload.league_short, payload.home_team, payload.away_team,
                                      payload.home_team_url, payload.away_team_url, payload.date,
                                      payload.venue, "Admin")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    key = _match_key(record)
    current = cache.get("fixtures_results") or {}
    played = {_match_key(m) for m in (current.get("results") or []) if m.get("home_score") is not None}
    if key in played:
        raise HTTPException(status_code=409, detail="That match already has a result — it is not an upcoming fixture.")

    db.save_pdf_fixtures([record], source_file=db.ADMIN_FIXTURE_SOURCE)

    # Replace any earlier stored copy (a corrected time or venue), then merge into the live cache.
    existing = [m for m in (current.get("fixtures", []) or []) if not (m.get("source") == "pdf" and _match_key(m) == key)]
    listed_by_khu = any(_match_key(m) == key for m in existing)
    merged = merge_pdf_fixtures_into_scraped(existing, [record])
    merged = _group_and_sort_matches(merged)
    logo_lookup = build_team_logo_lookup()
    if logo_lookup:
        backfill_match_logos(merged, logo_lookup, build_fuzzy_team_records())

    updated = dict(current)
    updated["fixtures"] = merged
    updated["total_fixtures"] = len(merged)
    updated.setdefault("results", current.get("results", []))
    updated.setdefault("live", current.get("live", []))
    updated["scraped_at"] = current.get("scraped_at", datetime.now().isoformat())
    db.save_fixtures_results(updated, keep_timestamp=True)
    updated["_cache_scraped_at"] = current.get("_cache_scraped_at") or datetime.now().isoformat()
    updated["_cache_success"] = current.get("_cache_success", True)
    cache["fixtures_results"] = updated

    logger.info(f"Fixture added: {record['home_team']} v {record['away_team']} ({record['league_short']}) {record['date']}")
    return {
        "message": "Fixture added." if not listed_by_khu else "Saved. KHU already lists this match, so theirs is shown.",
        "match_key": key, "fixture": record, "already_listed_by_khu": listed_by_khu,
    }


@app.get("/api/admin/fixtures/list")
def list_admin_fixtures(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    rows = [{**d, "match_key": k} for k, d in db.load_admin_fixtures()]
    rows.sort(key=lambda r: r.get("date", ""))
    return {"fixtures": rows, "total": len(rows)}


@app.delete("/api/admin/fixtures/{match_key:path}")
def delete_admin_fixture(match_key: str, x_admin_token: str = Header(default="")):
    """Delete one fixture added through the form. KHU's own fixtures are never touched."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if not db.delete_admin_fixture(match_key):
        raise HTTPException(status_code=404, detail="No fixture added through the form has that key.")
    removed = 0
    try:
        removed = _purge_fixture_from_cache(match_key)
        db.delete_archive_unplayed(match_key)
    except Exception as e:  # noqa: BLE001 — the delete itself already succeeded
        logger.error(f"Could not purge deleted fixture from views: {type(e).__name__}: {e}")
    return {"message": "Deleted.", "match_key": match_key, "removed_from_app": removed}


@app.get("/api/admin/fixtures/export-pdf-seed")
def export_pdf_seed(x_admin_token: str = Header(default="")):
    """
    Export every currently-stored PDF fixture as JSON — meant to be
    saved as backend/pdf_fixtures_seed.json and committed to git.

    WHY THIS EXISTS: Render's free tier has an ephemeral filesystem —
    the SQLite database (including pdf_fixtures_store) gets wiped every
    time the service spins down from inactivity and cold-starts again.
    Re-running the upload-pdf curl command every time that happens isn't
    a real fix. Instead: run this export ONCE after uploading a PDF,
    save the result as backend/pdf_fixtures_seed.json, commit + push it.
    From then on, seed_pdf_fixtures_from_file() (called on every startup,
    see below) reloads it automatically — surviving every future cold
    start, redeploy, or restart, permanently, at zero cost. You only
    need to repeat upload → export → commit when KHU actually publishes
    a NEW or updated PDF, not on routine inactivity wake-ups.
    """
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")

    matches = db.load_pdf_fixtures()
    return {"matches": matches, "exported_at": datetime.now().isoformat(), "count": len(matches)}


@app.post("/api/admin/fixtures/upload-pdf")
async def upload_fixtures_pdf(
    file: UploadFile = File(...),
    x_admin_token: str = Header(default=""),
):
    """
    Admin-only: upload KHU's official season-calendar PDF and merge any
    fixtures it contains into the live cache. Fills gaps the site's own
    JoomSport calendar doesn't have yet — never overwrites data already
    scraped live from kenyahockeyunion.org (see merge_pdf_fixtures_into_scraped
    in pdf_fixtures.py for the exact dedup rule).

    Gated behind ADMIN_TOKEN (set in environment) since this writes to
    the shared cache everyone's app instance reads from.
    """
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")

    if not file.filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Please upload a .pdf file.")

    content = await file.read(15 * 1024 * 1024 + 1)
    if len(content) > 15 * 1024 * 1024:
        raise HTTPException(status_code=413, detail="PDF is too large (15 MB maximum).")

    # Write to a temp file — pdfplumber needs a real file path/handle.
    with tempfile.NamedTemporaryFile(suffix=".pdf", delete=False) as tmp:
        tmp.write(content)
        tmp_path = tmp.name

    try:
        pdf_result = parse_pdf_fixtures(tmp_path)
    except Exception as e:
        logger.warning("PDF upload could not be parsed: %s: %s", type(e).__name__, e)
        raise HTTPException(status_code=422, detail="Could not read that PDF. Make sure it is KHU's season calendar and not scanned or password-protected.")
    finally:
        os.unlink(tmp_path)

    if pdf_result["total"] == 0:
        return {
            "message": "PDF parsed but no recognizable fixture rows were found — nothing merged.",
            "parsed_from_pdf": 0,
            "skipped_rows": pdf_result["skipped_rows"],
        }

    # ── Persist to the permanent PDF store FIRST. ──
    # This is what makes the fixtures survive every future scheduled
    # refresh (see refresh_fixtures_results in this file) — not just
    # today's in-memory cache.
    db.save_pdf_fixtures(pdf_result["matches"], source_file=file.filename)

    current = cache.get("fixtures_results") or {}
    existing_fixtures = current.get("fixtures", [])

    merged_fixtures = merge_pdf_fixtures_into_scraped(existing_fixtures, pdf_result["matches"])
    added_count = len(merged_fixtures) - len(existing_fixtures)

    merged_fixtures = _group_and_sort_matches(merged_fixtures)

    # Backfill logos immediately (don't make the user wait for the next
    # scheduled refresh to see them) — same lookup/rule as refresh_fixtures_results.
    logo_lookup = build_team_logo_lookup()
    if logo_lookup:
        backfill_match_logos(merged_fixtures, logo_lookup, build_fuzzy_team_records())

    updated = dict(current)
    updated["fixtures"] = merged_fixtures
    updated["total_fixtures"] = len(merged_fixtures)
    # Keep results/live untouched — the PDF only ever contains fixtures.
    updated.setdefault("results", current.get("results", []))
    updated.setdefault("live", current.get("live", []))
    updated["scraped_at"] = current.get("scraped_at", datetime.now().isoformat())

    db.save_fixtures_results(updated, keep_timestamp=True)
    updated["_cache_scraped_at"] = current.get("_cache_scraped_at") or datetime.now().isoformat()
    updated["_cache_success"] = current.get("_cache_success", True)
    cache["fixtures_results"] = updated

    logger.info(f"PDF upload merged {added_count} new fixtures from {file.filename} (persisted {pdf_result['total']} to pdf_fixtures_store)")

    return {
        "message": f"Merged {added_count} new fixtures from PDF.",
        "parsed_from_pdf": pdf_result["total"],
        "already_present": pdf_result["total"] - added_count,
        "newly_added": added_count,
        "total_fixtures_now": len(merged_fixtures),
        "skipped_rows": pdf_result["skipped_rows"],
    }


# ══════════════════════════════════════════════════════
# MANUAL RESULTS — human-entered fallback for the scraper
# ══════════════════════════════════════════════════════
# See ManualResultInput's docstring and merge_manual_results_into_scraped
# for the full "why this exists" and merge philosophy. All four
# endpoints below are gated behind the same ADMIN_TOKEN as the PDF
# upload endpoint.

@app.post("/api/admin/results/add")
def add_manual_result(
    payload: ManualResultInput,
    x_admin_token: str = Header(default=""),
    x_agent_token: str = Header(default=""),
):
    """
    Add (or correct, if re-submitted with the same teams/date/league)
    one manually-entered result. Applied immediately to the live cache
    — no need to wait for the next scheduled refresh — and persisted
    permanently so it survives every future refresh and restart.

    Callable by you (x-admin-token) OR any active agent (x-agent-token,
    obtained from POST /api/agent/login) — either way, entered_by
    records who actually did it.
    """
    entered_by = _authorize_writer(x_admin_token, x_agent_token)

    league = LEAGUES_BY_SHORT.get(payload.league_short.strip().upper())
    if not league:
        valid = ", ".join(sorted(LEAGUES_BY_SHORT.keys()))
        raise HTTPException(status_code=400, detail=f"Unknown league_short '{payload.league_short}'. Must be one of: {valid}")

    if not payload.home_team.strip() or not payload.away_team.strip():
        raise HTTPException(status_code=400, detail="Both home_team and away_team are required — a team wasn't selected.")
    if payload.home_team.strip().lower() == payload.away_team.strip().lower():
        raise HTTPException(status_code=400, detail="Home and away team can't be the same team.")

    if not _parse_match_date(payload.date) or _parse_match_date(payload.date).year == 1:
        raise HTTPException(status_code=400, detail="date must be in 'YYYY-MM-DD HH:MM' format.")
    if _parse_match_date(payload.date).date() > matchday_push.kenya_now().date():
        raise HTTPException(status_code=400, detail="That day is still to come. Check the date.")

    VALID_CARD_TYPES = {"green", "yellow", "red"}
    for s in payload.scorers:
        if s.team not in ("home", "away"):
            raise HTTPException(status_code=400, detail=f"Scorer team must be 'home' or 'away', got '{s.team}'.")
        if not s.player_name.strip():
            raise HTTPException(status_code=400, detail="Scorer player_name cannot be empty.")
    for c in payload.cards:
        if c.team not in ("home", "away"):
            raise HTTPException(status_code=400, detail=f"Card team must be 'home' or 'away', got '{c.team}'.")
        if c.card_type not in VALID_CARD_TYPES:
            raise HTTPException(status_code=400, detail=f"card_type must be one of {sorted(VALID_CARD_TYPES)}, got '{c.card_type}'.")
        if not c.player_name.strip():
            raise HTTPException(status_code=400, detail="Card player_name cannot be empty.")
    if payload.walkover:
        payload.home_score, payload.away_score = (5, 0) if payload.walkover == "home" else (0, 5)

    result = {
        "league_short": league["short"],
        "league": league["name"],
        "home_team": correct_team_name(payload.home_team.strip()),
        "away_team": correct_team_name(payload.away_team.strip()),
        "home_team_url": (payload.home_team_url or "").strip(),
        "away_team_url": (payload.away_team_url or "").strip(),
        "home_score": payload.home_score,
        "away_score": payload.away_score,
        "date": payload.date.strip(),
        "venue": (payload.venue or "").strip(),
        "matchday": "", "home_logo_url": "",
        "away_logo_url": "", "state": "FT", "match_url": "",
        "source": "manual",
        "entered_by": entered_by,
        "scorers": [{"team": s.team, "player_name": s.player_name.strip(), "minute": s.minute} for s in payload.scorers],
        "cards": [{"team": c.team, "player_name": c.player_name.strip(), "card_type": c.card_type, "minute": c.minute} for c in payload.cards],
        **({"walkover": payload.walkover} if payload.walkover else {}),
    }
    khu = _khu_on_another_day(result, (cache.get("fixtures_results") or {}).get("results"))
    if khu:
        hs, as_, day = *_final_score(khu), _parse_match_date(khu["date"]).strftime("%-d %B %Y")
        if (hs, as_) != (result["home_score"], result["away_score"]):
            raise HTTPException(status_code=400, detail=f"KHU has this game on {day}, {hs}-{as_}. Choose that date and save again.")
        result = _on_day_of(result, khu)
    before = next((r for r in db.load_manual_results(over=True) if _match_key(r) == _match_key(result)), None)
    if before and not payload.replace and any((before.get(k) or []) != result[k] if k in ("scorers", "cards") else before.get(k) != result.get(k)
                                              for k in ("home_score", "away_score", "scorers", "cards", "walkover")):
        names = len(before.get("scorers") or []) + len(before.get("cards") or [])
        raise HTTPException(status_code=409, detail=f"{before.get('entered_by') or 'Somebody'} has entered {before['home_score']}-{before['away_score']} for this game"
                            + (", a walkover" if before.get("walkover") else "")
                            + (f", with {names} scorer{'s' if names > 1 else ''} or cards" if names else "") + ".")
    saved = _put_result(result, league)
    if khu:
        saved["table_note"] = f"KHU has this game on {day}, so it was saved under that date."
    _mark_walkover(result, entered_by)
    return saved


def _mark_walkover(result: dict, who: str):
    """A walkover carries the notice "awarded" with this reason. A notice stays with the game when KHU's own score takes the
    place of ours, and gives no points in the predictions and in fantasy hockey. Without a walkover, ours goes again."""
    key = _match_key(result)
    if result.get("walkover"):
        db.set_match_status(key, "awarded", reason=_seo.WALKOVER, by=who)
    elif _seo.walkover({"status_info": db.load_match_statuses().get(key)}):
        db.clear_match_status(key, who)
    else:
        return
    _status_changed()


def _put_result(result: dict, league: dict) -> dict:
    """Keep a result entered by hand, show it at once and count it in the table. Returns what the admin page says about it."""
    season = _season_of(result)
    if season != _year_of(league["short"]):  # the league has gone on to its next season: this one goes with the old games
        match_key = db.save_manual_result({**result, "season_over": season})
        db.archive_matches([_archive_item(result)])
        _th_refresh_job()
        _season_index["at"] = 0
        return {"message": f"Saved with the games of the {season} season, which is over.", "match_key": match_key, "result": result,
                "table_updated": False, "table_note": f"The final table of {season} does not change."}

    match_key = db.save_manual_result(result)

    # Apply immediately to the live cache, same as the PDF upload endpoint does.
    current = cache.get("fixtures_results") or {}
    existing_results = [m for m in current.get("results", []) if not (m.get("source") == "manual" and _match_key(m) == _match_key(result))]  # one put right takes its place

    merged_results = merge_manual_results_into_scraped(existing_results, [{**result, "match_key": match_key}])
    merged_results = _group_and_sort_matches(merged_results)

    logo_lookup = build_team_logo_lookup()
    if logo_lookup:
        backfill_match_logos(merged_results, logo_lookup, build_fuzzy_team_records())

    updated = dict(current)
    updated["results"] = merged_results
    updated["total_results"] = len(merged_results)
    updated.setdefault("fixtures", current.get("fixtures", []))
    updated.setdefault("live", current.get("live", []))
    updated["scraped_at"] = current.get("scraped_at", datetime.now().isoformat())

    db.save_fixtures_results(updated, keep_timestamp=True)
    updated["_cache_scraped_at"] = current.get("_cache_scraped_at") or datetime.now().isoformat()
    updated["_cache_success"] = current.get("_cache_success", True)
    cache["fixtures_results"] = updated

    logger.info(f"Manual result added: {result['home_team']} {result['home_score']}-{result['away_score']} {result['away_team']} ({league['short']})")

    # ── Reflect it in the league table ──
    # The recompute is idempotent: this result contributes to the table
    # only while the live scrape hasn't published the same match, and
    # re-running it on every later add/edit/refresh can never double it.
    if league["short"] == _po.SHORT:
        return {"message": "Result added.", "match_key": match_key, "result": result, "table_updated": False, "table_note": "The play-offs have no table."}
    recompute_league_standings(league["key"])

    published = _scraped_result_signatures()
    rows = (cache["standings"].get(league["key"]) or {}).get("standings", [])
    matched_team = any(
        _find_row_index_for_team(rows, name, url) is not None
        for name, url in (
            (result["home_team"], result.get("home_team_url", "")),
            (result["away_team"], result.get("away_team_url", "")),
        )
    )

    theirs = next((s for m in existing_results if m.get("source") != "manual" and _match_key(m) == _match_key(result) and (s := _final_score(m))), None)
    if theirs and theirs != (result["home_score"], result["away_score"]):
        table_updated = False
        table_note = f"KHU has {theirs[0]}-{theirs[1]} for this game, and fans see KHU's score. The admin can correct it."
    elif _result_signature(result) in published:
        table_updated = False
        table_note = "Live standings already publish this match — the table already reflects it."
    elif not matched_team:
        table_updated = False
        table_note = ("Neither team is in the current standings cache yet — the result is saved "
                      "and will reach the table automatically as soon as they appear in a scrape.")
    else:
        table_updated = True
        table_note = "Table updated."

    return {
        "message": "Result added.",
        "match_key": match_key,
        "result": result,
        "table_updated": table_updated,
        "table_note": table_note,
    }


@app.get("/api/admin/results/list")
def list_manual_results(x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """List every manually-entered result currently stored — for review, or to find a match_key to delete. Those of a
    season that is over say which one in `season_over`. Callable by you or any active agent."""
    _authorize_writer(x_admin_token, x_agent_token)
    results = db.load_manual_results(over=True)
    for r in results:
        mk = r.get("match_key")
        if mk in _manual_conflicts:
            r["khu_conflict"] = _manual_conflicts[mk]      # KHU shows a different score: review
        if mk in _manual_kept_for_scorers:
            r["kept_for_scorers"] = True                   # KHU agrees; kept only for its scorers/cards
    return {"results": results, "count": len(results), "recently_retired": _retired_recently[-10:]}


def _purge_deleted_manual_from_views(record: dict) -> int:
    """A deleted manual result must vanish from what fans see RIGHT AWAY, like
    adding one appears right away. Removes our manual copy from the live
    results/fixtures cache and from the permanent archive (History). KHU's own
    copy of the same match, if there is one, is never touched."""
    removed = 0
    try:
        key = _match_key(record)
        current = cache.get("fixtures_results") or {}
        updated = dict(current)
        for bucket in ("results", "fixtures", "live"):
            before = current.get(bucket, []) or []
            after = [m for m in before if not (m.get("source") == "manual" and _match_key(m) == key)]
            if len(after) != len(before):
                removed += len(before) - len(after)
                updated[bucket] = after
        if removed:
            updated["total_results"] = len(updated.get("results", []))
            db.save_fixtures_results(updated, keep_timestamp=True)
            updated["_cache_scraped_at"] = current.get("_cache_scraped_at", datetime.now().isoformat())
            updated["_cache_success"] = current.get("_cache_success", True)
            cache["fixtures_results"] = updated
        db.delete_archive_match_if_manual(key)
    except Exception as e:  # noqa: BLE001 — the delete itself already succeeded
        logger.error(f"Could not purge deleted manual result from views: {type(e).__name__}: {e}")
    return removed


@app.delete("/api/admin/results/{match_key}")
def delete_manual_result(match_key: str, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """
    Remove one manually-entered result (e.g. it was a mistake, or the
    live scrape has now confirmed the real result and the manual entry
    is no longer needed).

    Immediately recomputes the affected league's table, so the result's
    effect disappears from the standings right away instead of lingering
    in the overwrite store until the next scheduled refresh.

    Callable by you or any active agent — not restricted to whoever
    originally entered it, since a mistake often needs fixing by
    whoever spots it, not just its original author.
    """
    _authorize_writer(x_admin_token, x_agent_token)
    removed_now = _take_result_out(match_key)
    if removed_now is None:
        raise HTTPException(status_code=404, detail=f"No manual result found with match_key '{match_key}'.")
    return {"message": "Deleted.", "match_key": match_key, "removed_from_app": removed_now}


def _take_result_out(match_key: str):
    """Delete a result entered by hand. How many copies of it left the app's lists, or None when there is no such result."""
    # Look up the record BEFORE deleting — we need its league to recompute
    # the table it was affecting.
    record = next((r for r in db.load_manual_results(over=True) if r.get("match_key") == match_key), None)
    if not db.delete_manual_result(match_key):
        return None
    removed_now = _purge_deleted_manual_from_views(record) if record else 0
    if (record or {}).get("walkover"):
        _mark_walkover({**record, "walkover": ""}, "")
    league = LEAGUES_BY_SHORT.get((record or {}).get("league_short", "").strip().upper())
    if league:
        recompute_league_standings(league["key"])
    return removed_now


@app.get("/api/admin/results/export-seed")
def export_manual_results_seed(x_admin_token: str = Header(default="")):
    """
    Export every currently-stored manual result as JSON — meant to be
    saved as backend/manual_results_seed.json and committed to git, so
    it survives Render's ephemeral filesystem (same reasoning as
    export_pdf_seed above). Run this after adding/editing/deleting
    manual results if you want those changes to survive a future
    cold start permanently.
    """
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    results = db.load_manual_results(over=True)
    return {"results": results, "exported_at": datetime.now().isoformat(), "count": len(results)}


# ══════════════════════════════════════════════════════
# LIVE FROM THE GROUND — scores somebody enters at the game (ground.py)
# ══════════════════════════════════════════════════════

_ground_lock = threading.RLock()  # one change at a time: the record, the lists everybody sees and the result belong together
_ground_told: dict = {}           # {key: the game as its followers last heard of it}
GROUND_HOLD = 10                  # seconds a goal waits before the alerts go out, so that a slip of the finger can be taken back
_ground_fresh: dict = {}          # {key: when a game last made the Worker throw its copies away}
GROUND_AHEAD = 14                 # days before a game that a link for it can be made


def _ground_show():
    """Bring the lists everybody sees in line with what has been entered at the grounds."""
    with _ground_lock:
        data = dict(cache.get("fixtures_results") or {})
        if data and _ground.lay_over(data, _ground.games(db).values(), _match_key, _ground.clock()):
            data["fixtures"], data["live"] = _group_and_sort_matches(data["fixtures"]), _group_and_sort_matches(data["live"])
            data["total_fixtures"], data["total_live"] = len(data["fixtures"]), len(data["live"])
            cache["fixtures_results"] = data


def _ground_kept(rec: dict) -> dict:
    """The result entered by hand for a game, or None. It can also be the admin's own."""
    return next((r for r in db.load_manual_results(over=True) if _match_key(r) == rec["key"]), None)


def _ground_final(rec: dict, before: dict):
    """After full time the score is a result like any entered by hand: it counts in the table and stays until KHU has the
    game. One that the admin has entered is left alone. A game that goes on after all loses its result again."""
    kept = _ground_kept(rec)
    ours = bool(kept) and str(kept.get("entered_by") or "").startswith(_ground.FROM_HERE)
    if rec["phase"] == "FT" and (ours or not kept):
        when = _parse_match_date(rec["game"]["date"])
        date = when.strftime("%Y-%m-%d %H:%M" if ":" in rec["game"]["date"] else "%Y-%m-%d")
        result = _ground.as_result(rec, date)
        _put_result(_playoff_result(result) if result.get("playoff") else result, LEAGUES_BY_SHORT.get(rec["game"]["league_short"]) or _po.LEAGUE)
    elif rec["phase"] != "FT" and before["phase"] == "FT" and ours:
        _take_result_out(kept["match_key"])


def _ground_tell():
    """Alerts for what has stood for GROUND_HOLD seconds: live now, a goal, full time (rules in matchday_push.py)."""
    now, events = _ground.clock(), []
    with _ground_lock:
        for key, rec in _ground.games(db).items():
            old, state = _ground_told.get(key), (rec["phase"], rec["scored"], len(rec["done"]))
            if not rec["scored"] or (now - datetime.fromisoformat(rec["scored"])).total_seconds() < GROUND_HOLD or (old or {}).get("at") == state:
                continue
            new = {"at": state, "live": [], "results": []}
            if rec["phase"] == "FT":
                new["results"] = [_playoff_result({**_ground.as_result(rec, rec["game"]["date"]), "league": rec["game"]["league"]})]
            elif _ground.is_on(rec, now):
                new["live"] = [{**_ground.as_live(rec), "news": _ground.last_goal(rec)}]
            _ground_told[key] = new
            if old is not None or (now - datetime.fromisoformat(rec["scored"])).total_seconds() < 120:  # after a restart nothing old is news
                events += matchday_push.detect_score_events(old or {"live": [], "results": []}, new, now.replace(tzinfo=None))
    if events:
        try:
            matchday_push.send_events(events, _followed_as)
        except Exception as e:  # noqa: BLE001: an alert that fails must not stop the scores
            logger.error(f"Alerts from the ground failed ({type(e).__name__})")


def _ground_job():
    """Every few seconds: the alerts that are due. Once a minute: games that have gone quiet leave the live list."""
    try:
        if any(r["scored"] for r in _ground.games(db).values()):
            _ground_tell()
            if time.time() - _ground_checked["at"] > 60:
                _ground_checked["at"] = time.time()
                _ground_show()
    except Exception as e:  # noqa: BLE001
        logger.error(f"Live from the ground: {type(e).__name__}: {str(e)[:200]}")


_ground_checked = {"at": 0.0}
scheduler.add_job(_ground_job, "interval", seconds=5, id="ground", replace_existing=True, max_instances=1, coalesce=True)
scheduler.add_job(lambda: _ground.tidy(db, _ground.clock()), "interval", hours=24, id="ground_tidy", replace_existing=True, max_instances=1, coalesce=True,
                  next_run_time=datetime.now() + timedelta(minutes=21))


def _ground_choice(now: datetime) -> dict:
    """{key: game} that a link can be made for: this season's games from yesterday to GROUND_AHEAD days from now without a
    final score, with those that have one already."""
    fr, out = cache.get("fixtures_results") or {}, {}
    first, last = (now - timedelta(days=1)).strftime("%Y-%m-%d"), (now + timedelta(days=GROUND_AHEAD)).strftime("%Y-%m-%d")
    for m in [*_with_status([*(fr.get("live") or []), *(fr.get("fixtures") or [])]), *(m for m in _playoff_fixtures() if m["match_url"])]:
        if first <= match_calendar_date_key(m.get("date", "")) <= last and (m.get("league_short") in LEAGUES_BY_SHORT or m.get("playoff")):
            out.setdefault(_match_key({**m, "date": m.get("original_date") or m["date"]}), m)
    return out


def _ground_line(rec: dict, now: datetime) -> dict:
    """What the admin page shows of a game's record. Never the link itself: only its fingerprint is kept."""
    home, away = _ground.score(rec)
    return {"key": rec["key"], **{f: rec["game"][f] for f in ("home_team", "away_team", "league", "league_short", "date", "venue")}, "video": rec["video"],
            "link": bool(rec["link"]) and rec["until"] >= now.isoformat(), "until": rec["until"], "by": rec["by"], "phase": rec["phase"], "score": [home, away] if rec["phase"] else None,
            "on": _ground.is_on(rec, now), "changed": rec["changed"]}


class GroundGame(BaseModel):
    key: str = Field(min_length=5, max_length=300)


class GroundVideo(GroundGame):
    url: str = Field(default="", max_length=400)


class GroundSteps(BaseModel):
    steps: List[dict] = Field(min_length=1, max_length=60)


@app.get("/api/admin/ground")
def ground_games(x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """Games of the next days, and what has been entered at those that have a link or a video. Admin or agent."""
    _authorize_writer(x_admin_token, x_agent_token)
    now, recs = _ground.clock(), _ground.games(db)
    week_ago = (now - timedelta(days=7)).isoformat()
    lines = {k: _ground_line(r, now) for k, r in recs.items() if r["changed"] >= week_ago or r["until"] >= now.isoformat()}
    for k, m in _ground_choice(now).items():
        lines.setdefault(k, {"key": k, **{f: m.get(f) or "" for f in ("home_team", "away_team", "league", "league_short", "date", "venue")}, "video": "", "link": False, "until": "",
                             "by": "", "phase": "", "score": None, "on": False, "changed": ""})
    return {"games": sorted(lines.values(), key=lambda g: (_parse_match_date(g["date"]), g["home_team"]))}


def _ground_rec(key: str, now: datetime) -> dict:
    """A game's record, or a new one for a game that can be chosen."""
    rec = _ground.games(db).get(key)
    if rec:
        return rec
    m = _ground_choice(now).get(key)
    if not m:
        raise HTTPException(status_code=404, detail="This game is not among the games of the next days.")
    return _ground.new(key, m, now)


@app.post("/api/admin/ground/link")
def ground_link(payload: GroundGame, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """A new link for one game, for the person who enters its score at the ground. It is told once; a new one ends the old."""
    by, now = _authorize_writer(x_admin_token, x_agent_token), _ground.clock()
    with _ground_lock:
        rec = _ground_rec(payload.key, now)
        start = _parse_match_date(rec["game"]["date"]).replace(tzinfo=_ground.EAT)
        rec, token = _ground.give_link(rec, by, start, now)
        _ground.save(db, rec)
    return {"token": token, "game": _ground_line(rec, now)}


@app.post("/api/admin/ground/stop")
def ground_stop(payload: GroundGame, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """Take a link back. A game that is on stops being live, and what was entered goes; a final result stays."""
    _authorize_writer(x_admin_token, x_agent_token)
    now = _ground.clock()
    with _ground_lock:
        rec = _ground.games(db).get(payload.key)
        if not rec:
            raise HTTPException(status_code=404, detail="There is no link for this game.")
        rec = _ground.save(db, _ground.take_back(rec, now))
        _ground_told.pop(rec["key"], None)
        _ground_show()
    return {"game": _ground_line(rec, now)}


@app.post("/api/admin/ground/video")
def ground_video(payload: GroundVideo, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """The live stream of a game (YouTube or Facebook), or none. Fans get a "Watch live" button."""
    _authorize_writer(x_admin_token, x_agent_token)
    url, now = _ground.video_of(payload.url), _ground.clock()
    if url is None:
        raise HTTPException(status_code=400, detail="Paste the address of the video on YouTube or Facebook.")
    with _ground_lock:
        rec = _ground.save(db, {**_ground_rec(payload.key, now), "video": url, "changed": now.isoformat(timespec="seconds")})
        _ground_show()
    return {"game": _ground_line(rec, now)}


def _ground_page(rec: dict, now: datetime) -> dict:
    """The game as its page at the ground has it."""
    seconds = lambda t: int(datetime.fromisoformat(t).timestamp())  # noqa: E731
    kept = _ground_kept(rec) if rec["phase"] == "FT" else None
    fr = cache.get("fixtures_results") or {}
    khu = next((m for m in fr.get("results") or [] if m.get("source") != "manual" and m.get("home_score") is not None and _match_key(m) == rec["key"]), None)
    return {"game": rec["game"], "phase": rec["phase"], "since": seconds(rec["since"]) if rec["since"] else 0,
            "starts": {phase: seconds(t) for phase, t in rec["starts"].items()}, "events": rec["events"], "until": rec["until"], "now": int(now.timestamp()), "video": rec["video"],
            "khu": [khu["home_score"], khu["away_score"]] if khu else None,
            "admin": [kept["home_score"], kept["away_score"]] if kept and not str(kept.get("entered_by") or "").startswith(_ground.FROM_HERE) else None}


def _ground_key(request: Request, token: str) -> dict:
    rec = _ground.find(db, token, _ground.clock())
    if not rec:
        _rate_limit(request, "ground-wrong", 20, 600)
        raise HTTPException(status_code=401, detail="This link does not work any more. Ask for a new one.")
    return rec


@app.get("/api/ground")
def ground_state(request: Request, x_score_key: str = Header(default="")):
    """The game a link is for, with the players of both clubs to choose from. The key travels in a header, never in an address."""
    _rate_limit(request, "ground", 240, 60)
    rec = _ground_key(request, x_score_key)
    names = {}
    for side in ("home", "away"):
        now_, before = _squads(rec["game"][f"{side}_team"], rec["game"]["league_short"])
        names[side] = [[p["player_name"], p["jersey"]] for p in now_] + [[p["player_name"], None] for p in before if not p.get("now_at")][:40]
    return {**_ground_page(rec, _ground.clock()), "players": names}


@app.post("/api/ground")
def ground_steps(payload: GroundSteps, request: Request, response: Response, x_score_key: str = Header(default="")):
    """Steps entered at the ground (ground.step), oldest first. Each has a number of its own, so sending one again is safe."""
    _rate_limit(request, "ground-steps", 90, 60)  # one tap is one request, and the page sends again what was refused
    with _ground_lock:
        now = _ground.clock()
        before = rec = _ground_key(request, x_score_key)
        for s in payload.steps:
            try:
                rec = _ground.step(rec, s, now)
            except ValueError as e:
                logger.info("Step from a ground refused: %s", e)  # the others still count: they may have waited for a connection
        if rec is not before:
            _ground.save(db, rec)
            result = lambda r: _ground.as_result(r, "") if r["phase"] == "FT" else None  # noqa: E731
            if result(rec) != result(before) or (rec["phase"] == "FT" and not _ground_kept(rec)):
                _ground_final(rec, before)
                if time.time() - _ground_fresh.get(rec["key"], 0) > 10:  # going back and forth must not leave the Worker without copies
                    _ground_fresh[rec["key"]] = time.time()
                    response.headers["X-Edge-Refresh"] = "1"  # the Worker's copies of the results and the table are old now
            _ground_show()
        return _ground_page(rec, now)


# ══════════════════════════════════════════════════════
# TEAM STATS — corrections to a team's standings row
# ══════════════════════════════════════════════════════

@app.post("/api/admin/team-stats/set")
def set_team_stats(payload: TeamStatsInput, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """
    Correct one or more fields on a team's standings row. Only send the
    fields you're actually correcting — anything omitted (None) is left
    as the live scrape reported it. Applied immediately to the current
    league standings cache, not just persisted for next refresh.
    """
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")

    league = LEAGUES_BY_SHORT.get(payload.league_short.strip().upper())
    if not league:
        valid = ", ".join(sorted(LEAGUES_BY_SHORT.keys()))
        raise HTTPException(status_code=400, detail=f"Unknown league_short '{payload.league_short}'. Must be one of: {valid}")

    stats = {k: v for k, v in payload.dict(exclude={"league_short", "team_name"}).items() if v is not None}
    if not stats:
        raise HTTPException(status_code=400, detail="Provide at least one field to correct (played, won, drawn, lost, goals_for, goals_against, goal_diff, points, or form).")

    stat_key = db.save_team_stats(league["short"], payload.team_name.strip(), stats)
    summary = recompute_league_standings(league["key"])
    applied_to_table = stat_key in summary.get("matched_correction_keys", set())

    # Report honestly whether the correction actually landed on a row —
    # a typo'd team name previously produced a "success" message while
    # changing nothing.
    if applied_to_table:
        message = f"Applied correction to {payload.team_name}."
    else:
        message = (
            f"Correction saved for {payload.team_name}, but no matching team row was found "
            f"in {league['name']} yet — it will apply automatically once that team appears "
            f"in the standings scrape. Check the team name spelling."
        )

    return {
        "message": message,
        "stat_key": stat_key,
        "fields_corrected": list(stats.keys()),
        "applied_to_table": applied_to_table,
    }


class TableModeInput(BaseModel):
    league_short: str
    from_results: bool


@app.post("/api/admin/table-mode/set")
def set_table_mode(payload: TableModeInput, x_admin_token: str = Header(default="")):
    """Choose how a league's table is built: KHU's own numbers (plus our
    overlays), or computed from the results this app shows so the table
    always agrees with the team pages."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    short = payload.league_short.strip().upper()
    league = LEAGUES_BY_SHORT.get(short)
    if not league:
        raise HTTPException(status_code=400, detail=f"Unknown league '{payload.league_short[:20]}'.")
    db.set_derived_league(short, payload.from_results)
    summary = recompute_league_standings(league["key"])
    _status_changed()
    return {"league_short": short, "from_results": payload.from_results,
            "table_mode": summary.get("table_mode")}


@app.get("/api/admin/table-mode/list")
def list_table_modes(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    on = db.load_derived_leagues()
    return {"leagues": [{"league_short": s, "from_results": s in on} for s in LEAGUES_BY_SHORT]}


@app.get("/api/admin/team-stats/list")
def list_team_stats(x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """List every manual team-stat correction currently stored."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    stats = db.load_team_stats()
    return {"stats": stats, "count": len(stats)}


@app.delete("/api/admin/team-stats/{stat_key}")
def remove_team_stats(stat_key: str, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """
    Remove a team-stat correction — the table reverts to the live-scraped
    value immediately (the recompute runs right here), not on the next
    scheduled refresh.
    """
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    deleted = db.delete_team_stats(stat_key)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"No team-stat correction found with key '{stat_key}'.")

    # stat_key is "LEAGUE|team-name" — the league short tells us which
    # table to rebuild so the revert is visible right away.
    league_short = stat_key.split("|", 1)[0].strip().upper()
    league = LEAGUES_BY_SHORT.get(league_short)
    if league:
        recompute_league_standings(league["key"])

    return {"message": "Deleted.", "stat_key": stat_key}


@app.get("/api/admin/team-stats/export-seed")
def export_team_stats_seed(x_admin_token: str = Header(default="")):
    """Export team-stat corrections for permanent seed-file persistence. Admin-only."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    stats = db.load_team_stats(over=True)
    return {"stats": stats, "exported_at": datetime.now().isoformat(), "count": len(stats)}


# ══════════════════════════════════════════════════════
# MATCH CORRECTIONS — fix a match KHU's site has wrong (our app only)
# ══════════════════════════════════════════════════════

class MatchCorrectionInput(BaseModel):
    """Describe the match EXACTLY as KHU's site shows it today (league, date,
    home, away), then say what is wrong. Send only what changes."""
    league_short: str = Field(max_length=20)
    date: str = Field(max_length=30)             # the date KHU shows, e.g. 2026-10-17 or 17-10-2026
    home_team: str = Field(max_length=120)       # home team as KHU shows it
    away_team: str = Field(max_length=120)       # away team as KHU shows it
    hide: bool = False                           # the match should not exist at all
    new_home_team: Optional[str] = Field(default=None, max_length=120)
    new_away_team: Optional[str] = Field(default=None, max_length=120)
    new_home_score: Optional[int] = Field(default=None, ge=0, le=99)
    new_away_score: Optional[int] = Field(default=None, ge=0, le=99)
    new_date: Optional[str] = Field(default=None, max_length=30)   # YYYY-MM-DD or YYYY-MM-DD HH:MM
    new_venue: Optional[str] = Field(default=None, max_length=120)
    note: str = Field(default="", max_length=300)  # why (shown to admins only)
    adjust_table: bool = True                    # also move the league table (KHU's table counted this match the wrong way)


def _correction_view(c: dict) -> dict:
    out = {k: v for k, v in c.items()}
    out["applied_now"] = c.get("corr_key") in _corrections_applied
    out["khu_matches"] = c.get("corr_key") in _corrections_khu_matches
    return out


@app.post("/api/admin/match-corrections/set")
def set_match_correction(payload: MatchCorrectionInput, x_admin_token: str = Header(default="")):
    """Add or replace one correction and apply it straight away."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    league = LEAGUES_BY_SHORT.get(payload.league_short.strip().upper())
    if not league:
        valid = ", ".join(sorted(LEAGUES_BY_SHORT.keys()))
        raise HTTPException(status_code=400, detail=f"Unknown league_short '{payload.league_short}'. Must be one of: {valid}")
    if _parse_match_date(payload.date) == datetime.min:
        raise HTTPException(status_code=400, detail="date must look like 2026-10-17 or 17-10-2026.")
    changes = [payload.new_home_team, payload.new_away_team, payload.new_home_score,
               payload.new_away_score, payload.new_date, payload.new_venue]
    if not payload.hide and all(c in (None, "") for c in changes):
        raise HTTPException(status_code=400, detail="Say what to change: a team, a score, the date, the venue, or hide the match.")
    if (payload.new_home_score is None) != (payload.new_away_score is None):
        raise HTTPException(status_code=400, detail="Give both scores, or neither.")
    if payload.new_date and _parse_match_date(payload.new_date) == datetime.min:
        raise HTTPException(status_code=400, detail="new_date must look like 2026-10-17 or 2026-10-17 11:00.")
    for label, nm in (("new_home_team", payload.new_home_team), ("new_away_team", payload.new_away_team)):
        if nm and not _resolve_league_team(league["short"], nm):
            raise HTTPException(status_code=400, detail=(
                f"{label} '{nm}' is not a team in {league['name']}. Use the team's name exactly as the league table shows it."))

    corr_key = _correction_key(league["short"], payload.home_team, payload.away_team, payload.date)
    data = {
        "league_short": league["short"],
        "date": match_calendar_date_key(payload.date),
        "home_team": payload.home_team.strip(),
        "away_team": payload.away_team.strip(),
        "hide": bool(payload.hide),
        "adjust_table": bool(payload.adjust_table),
        "note": payload.note.strip(),
    }
    for k in ("new_home_team", "new_away_team", "new_home_score", "new_away_score", "new_date", "new_venue"):
        v = getattr(payload, k)
        if v not in (None, ""):
            data[k] = v.strip() if isinstance(v, str) else v
    replacing = corr_key in {c["corr_key"] for c in db.load_match_corrections()}
    db.save_match_correction(corr_key, data)

    fr = cache.get("fixtures_results")
    changed = apply_match_corrections(fr) if fr else 0
    recompute_league_standings(league["key"])   # the table follows straight away
    if replacing:
        # The cached copy is already corrected the OLD way; rebuild from KHU's page so an edit takes effect fully.
        threading.Thread(target=refresh_fixtures_results, daemon=True).start()
    if replacing:
        msg = "Saved. Rebuilding from KHU's site now; give it a minute."
    elif changed:
        msg = "Applied. Fans see the corrected match, both teams' pages and the table now."
    else:
        msg = ("Saved, but no match on KHU's site looks like that right now (check the date and team names as KHU shows them). "
               "It will apply by itself if that match appears.")
    return {"message": msg, "corr_key": corr_key, "applied_now": bool(changed)}


@app.get("/api/admin/match-corrections/list")
def list_match_corrections(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    items = [_correction_view(c) for c in db.load_match_corrections()]
    return {"corrections": items, "count": len(items)}


@app.delete("/api/admin/match-corrections/{corr_key:path}")
def remove_match_correction(corr_key: str, x_admin_token: str = Header(default="")):
    """Remove a correction. The match goes back to what KHU shows after the
    refresh we start right now (a minute or so)."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if not db.delete_match_correction(corr_key):
        raise HTTPException(status_code=404, detail="No correction with that key.")
    threading.Thread(target=refresh_fixtures_results, daemon=True).start()
    return {"message": "Removed. The match returns to KHU's version after the refresh that just started.", "corr_key": corr_key}


@app.get("/api/admin/match-corrections/export-seed")
def export_match_corrections_seed(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    items = db.load_match_corrections()
    return {"corrections": items, "exported_at": datetime.now().isoformat(), "count": len(items)}


# ══════════════════════════════════════════════════════
# PLAYER STATS — season totals KHU's site doesn't publish
# ══════════════════════════════════════════════════════

@app.post("/api/admin/player-stats/set")
def set_player_stats(payload: PlayerStatsInput, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """Set (replacing any previous line) one player's season-to-date stats."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")

    league = LEAGUES_BY_SHORT.get(payload.league_short.strip().upper())
    if not league:
        valid = ", ".join(sorted(LEAGUES_BY_SHORT.keys()))
        raise HTTPException(status_code=400, detail=f"Unknown league_short '{payload.league_short}'. Must be one of: {valid}")
    if not payload.player_name.strip():
        raise HTTPException(status_code=400, detail="player_name cannot be empty.")

    stats = payload.dict(exclude={"league_short", "team_name", "player_name"})
    stat_key = db.save_player_stats(league["short"], payload.team_name.strip(), payload.player_name.strip(), stats)
    return {"message": f"Saved stats for {payload.player_name}.", "stat_key": stat_key}


def _derive_scorers_from_results() -> dict:
    """
    Goals and cards tallied from this season's results (match sheets of KHU,
    or entered by hand). Key: (league_short, team, player) lower-cased.
    """
    short_by_name = {lg["name"]: lg["short"] for lg in LEAGUES.values()}
    results = (cache.get("fixtures_results") or {}).get("results") or []
    rows = _sstats.tally([{**m, "league_short": m.get("league_short") or short_by_name.get(m.get("league"), "")} for m in results])
    return {(r["league_short"], r["team_name"].lower(), r["player_name"].lower()): {**r, "derived": True} for r in rows}


def _season_people(league_short: str = "") -> list:
    """This season's goals and cards by player, with player_id. A stat line an admin or agent entered stands for all we
    know of that player, whichever way the name is spelt."""
    person = {pid: i for i, p in enumerate(_plists.people(db)) for pid in p["ids"]}
    rows = [{**r, "player_id": r.get("player_id") or _pp.player_id(r.get("league_short", ""), r.get("team_name", ""), r.get("player_name", ""))}
            for r in [*db.load_player_stats(), *_derive_scorers_from_results().values()]
            if not league_short or r.get("league_short", "").upper() == league_short]
    who = lambda r: person.get(r["player_id"], r["player_id"])
    by_hand = {who(r) for r in rows if not r.get("derived")}
    return [r for r in rows if not r.get("derived") or who(r) not in by_hand]


@app.get("/api/players/top-scorers")
def get_top_scorers(league_short: str = ""):
    """
    Public endpoint — player goals leaderboard, sorted by goals desc.
    Optionally filter to one league via ?league_short=PLM.

    Two sources, merged: season-to-date stat lines entered by admin/agents
    (authoritative — they win for the same player) and goals tallied from
    the scorers of individual results. The app itself now uses /api/stats.
    """
    stats = _sstats.by_goals(_season_people(league_short.strip().upper()))
    return {"players": stats, "count": len(stats)}


@app.get("/api/admin/player-stats/list")
def list_player_stats(x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """List every player stat line currently stored (admin/agent view — includes stat_key for deletion)."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    stats = db.load_player_stats()
    return {"players": stats, "count": len(stats)}


@app.delete("/api/admin/player-stats/{stat_key}")
def remove_player_stats(stat_key: str, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """Remove one player's stat line."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    deleted = db.delete_player_stats(stat_key)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"No player stats found with key '{stat_key}'.")
    return {"message": "Deleted.", "stat_key": stat_key}


@app.get("/api/admin/player-stats/export-seed")
def export_player_stats_seed(x_admin_token: str = Header(default="")):
    """Export player stats for permanent seed-file persistence. Admin-only."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    stats = db.load_player_stats(over=True)
    return {"players": stats, "exported_at": datetime.now().isoformat(), "count": len(stats)}


# ══════════════════════════════════════════════════════
# PLAYER PROFILES — details, photo and stats for each squad member
# ══════════════════════════════════════════════════════

class PlayerProfileInput(BaseModel):
    league_short: str = Field(max_length=20)
    team_name: str = Field(max_length=120)
    player_name: str = Field(max_length=80)
    jersey: Optional[int] = Field(default=None, ge=0, le=99)
    position: str = Field(default="", max_length=20)
    nationality: str = Field(default="", max_length=40)
    captain: bool = False
    bio: str = Field(default="", max_length=300)
    photo_data_url: str = Field(default="", max_length=420_000)
    remove_photo: bool = False
    existing_id: str = Field("", max_length=12)


def _player_records() -> dict:
    """Everyone with a stat line (entered by hand), a goal recorded on a result, or a profile. {player_id: record}.
    Hand-entered stat lines win over tallies derived from results."""
    recs: dict = {}
    manual = db.load_player_stats()
    manual_keys = set()
    for sline in manual:
        k = (sline.get("league_short", ""), (sline.get("team_name") or "").lower(), (sline.get("player_name") or "").lower())
        manual_keys.add(k)
        recs[_pp.player_id(*[sline.get(x, "") for x in ("league_short", "team_name", "player_name")])] = {
            **{x: sline.get(x, 0) or 0 for x in ("goals", "appearances", "yellow_cards", "green_cards", "red_cards")},
            "league_short": sline.get("league_short", ""), "team_name": sline.get("team_name", ""),
            "player_name": sline.get("player_name", ""), "has_stat_line": True}
    for k, row in _derive_scorers_from_results().items():
        if k in manual_keys:
            continue
        recs[_pp.player_id(row["league_short"], row["team_name"], row["player_name"])] = {
            **{x: row.get(x, 0) for x in ("goals", "appearances", "yellow_cards", "green_cards", "red_cards")},
            "league_short": row["league_short"], "team_name": row["team_name"], "player_name": row["player_name"],
            "has_stat_line": False}
    for pid, prof in _pp.load_profiles().items():
        base = recs.get(pid) or {"goals": 0, "appearances": 0, "yellow_cards": 0, "green_cards": 0, "red_cards": 0,
                                 "has_stat_line": False}
        recs[pid] = {**base, **prof}
    for pid, r in recs.items():
        r["player_id"] = pid
        r.setdefault("jersey", None); r.setdefault("position", ""); r.setdefault("nationality", "")
        r.setdefault("captain", False); r.setdefault("bio", ""); r.setdefault("has_photo", False)
    return recs


def _listed_record(short: str, club: str, name: str, jersey) -> dict:
    """A player the app knows only from KHU's player lists."""
    return {"player_id": _pp.player_id(short, club, name), "league_short": short, "team_name": club, "player_name": name, "jersey": jersey,
            "goals": 0, "appearances": 0, "yellow_cards": 0, "green_cards": 0, "red_cards": 0, "has_stat_line": False,
            "position": "", "nationality": "", "captain": False, "bio": "", "has_photo": False}


def _same_name(rec: dict, seen: dict) -> bool:
    return rec["player_name"].lower().split() in seen["spelt"]


def _same_shirt(rec: dict, seen: dict) -> bool:
    """One shirt number and a similar name: KHU's "Evason Alulu", number 23, is our "Evanson Alulu"."""
    words = rec["player_name"].lower().split()
    return rec["jersey"] in seen["jerseys"] and any(
        any(len(w) >= 3 and w in name for w in words) or difflib.SequenceMatcher(None, " ".join(words), " ".join(name)).ratio() >= 0.75
        for name in seen["spelt"])


def _near_name(rec: dict, seen: dict) -> bool:
    return any(_plists.alike(rec["player_name"], " ".join(name)) for name in seen["spelt"])


def _club_players(team_name: str, league_short: str, recs: dict) -> tuple:
    """([(who KHU lists for the club, the records we hold of them, best first)], records of the club on no list of KHU's).
    KHU's entries are player_lists.of_club; Wazalendo is not Wazalendo Masters. The surest matches are made first."""
    league_short, by_hand = (league_short or "").strip().upper(), _pp.added_by_hand()
    in_team = functools.lru_cache(maxsize=None)(lambda other: _team_matches_fixture_side(team_name, "", other, ""))
    same_team = functools.lru_cache(maxsize=None)(lambda other: _th_same_team(team_name, other))
    left = [r for r in recs.values() if (not league_short or r["league_short"].upper() in ("", league_short)) and in_team(r["team_name"])]
    pairs = [(seen, []) for seen in _plists.of_club(db, same_team, _th_gender(league_short))]
    for same in (_same_name, _same_shirt, _near_name):
        for seen, mine in pairs:
            found = [r for r in left if same(r, seen)]
            mine += found
            left = [r for r in left if r not in found]
    for _, mine in pairs:
        mine.sort(key=lambda r: (r["goals"], r["player_id"] in by_hand, r["has_photo"]), reverse=True)
    return pairs, left


def _record_of(seen: dict, mine: list, recs: dict = None) -> dict:
    """One player's record: ours if we hold one, with KHU's shirt number unless an admin or agent gave one. With recs,
    somebody who changed clubs keeps the photo they had at the club before (any id of a player opens the same page)."""
    rec = mine[0] if mine else _listed_record(seen["short"], seen["club"], seen["name"], None)
    if seen["jersey"] is not None and (rec["jersey"] is None or rec["player_id"] not in _pp.added_by_hand()):
        rec = {**rec, "jersey": seen["jersey"]}
    photo = "" if rec["has_photo"] else next((i for i in sorted(seen["person"]["ids"]) if (recs or {}).get(i, {}).get("has_photo")), "")
    return {**rec, "player_id": photo, "has_photo": True} if photo else rec


def _squads(team_name: str, league_short: str = "") -> tuple:
    """(this season's players, players of earlier seasons) of a club. This season's are those on KHU's list, anyone
    added by hand and anyone with a goal recorded. Each says the `season` KHU last listed them for the club, and, when
    KHU's lists show it, the club they came `from` this season or the club they are `now_at`."""
    by_hand, recs = _pp.added_by_hand(), _player_records()
    pairs, others = _club_players(team_name, league_short, recs)
    season = _year_of(league_short or (pairs[0][0]["short"] if pairs else ""))
    has_list = any(seen["season"] == season for seen, _ in pairs)
    now, before = [], []
    for seen, mine in pairs + [(None, [r]) for r in others]:
        rec, added = _record_of(seen, mine, recs) if seen else mine[0], any(r["player_id"] in by_hand for r in mine)
        p = {k: rec[k] for k in ("player_id", "player_name", "jersey", "position", "captain", "has_photo", "goals")}
        p["season"] = seen["season"] if seen else ""
        if seen:
            came = next((c for c in _plists.changes(seen["person"]) if c["season"] == season and c["to"] == seen["club"]), None)
            went = next((r["club"] for r in seen["person"]["rows"] if r["season"] == season and r["club"] != seen["club"]), "")
            if came:
                p["from"] = came["from"]
            elif went and seen["season"] != season:
                p["now_at"] = went
        here = p["season"] == season or rec["goals"] or (added and "now_at" not in p) or not (seen or has_list)
        (now if here else before).append(p)
    now.sort(key=lambda p: (p["jersey"] is None, p["jersey"] or 0, p["player_name"].lower()))
    before.sort(key=lambda p: (-int(p["season"] or 0), p["player_name"].lower()))
    return now, before


def _find_player(pid: str) -> tuple:
    """(the record behind a player's page address, their entry on KHU's lists or None), or (None, None). It is the
    player's club of today, also when the address is that of an earlier club or of another spelling."""
    recs = _player_records()
    rec, person = recs.get(pid), next((p for p in _plists.people(db) if pid in p["ids"]), None)
    if rec and not person:  # a name KHU does not have, or spells differently
        person = next((seen["person"] for seen, mine in _club_players(rec["team_name"], rec["league_short"], recs)[0] if rec in mine), None)
    if not person:
        return rec, None
    last = person["rows"][-1]
    club, short = last["club"], last["short"]
    if rec and last["season"] != _year_of(last["short"]) and pid in _pp.added_by_hand():
        club, short = rec["team_name"], rec["league_short"]
    for seen, mine in _club_players(club, short, recs)[0]:
        if seen["person"]["ids"] & person["ids"]:
            return _record_of(seen, mine, recs), seen
    return rec, None


def _badge_of(club: str, league_short: str = "") -> str:
    return (_find_standings_entry_for_team(club, "", league_short) or {}).get("team_logo_url") or _pdata.badge(club)


def _player_events(rec: dict, seen: dict) -> list:
    """Every goal and card on record for a player, in any season and for any club, newest first: [{what: goal, green,
    yellow or red, season, date, opponent, minute, match_url}]. KHU's sheets give the player's page; anybody entered
    by hand is found by name and club."""
    rows = seen["person"]["rows"] if seen else []
    pages = {page for r in rows for page in r["pages"]}
    names = {n.lower() for r in rows for n in r["names"]} | {rec["player_name"].lower()}
    clubs = {_normalize_team_name(c) for c in [rec["team_name"], *(r["club"] for r in rows)]}
    out = []
    for g in {r["key"]: r for r in [*_th.games(db.load_played_archive), *_th_live_rows()]}.values():
        by_name = lambda side, name: name.strip().lower() in names and _normalize_team_name(g[f"{side}_team"]) in clubs
        if (g["scorers"] or g["cards"]) and g["scorers_from"] != "khu":
            events = [(x["team"], x.get("card_type") or "goal", x.get("minute")) for x in g["scorers"] + g["cards"] if by_name(x["team"], x["player_name"])]
        else:
            events = [(side, what, minute) for side, what, minute, name, page in _sheets.events(db, g)
                      if (page in pages if page else by_name(side, name))]
        out += [{"what": what, "season": g["season"], "date": f"{g['date']} {g['time']}".strip(), "minute": minute, "match_url": g["match_url"],
                 "opponent": g["away_team" if side == "home" else "home_team"]} for side, what, minute in events]
    return sorted(out, key=lambda e: (e["date"], e["minute"] or 0), reverse=True)


@app.get("/api/players/moves")
def player_moves(season: str = ""):
    """Players KHU lists for a new club in one season (this one by default). Worked out from KHU's player lists; not an official transfer list."""
    if season and not re.fullmatch(r"\d{4}", season):
        raise HTTPException(status_code=422, detail="Season must be a year, e.g. 2026.")
    moves = [m for m in _plists.moves(db, season) if season or m["season"] == _year_of(m["short"])]
    return {"season": season or _seo.current_year(LEAGUES), "moves": [
        {"player_id": _pp.player_id(m["short"], m["to"], m["name"]), "player_name": m["name"], "league_short": m["short"], "season": m["season"],
         "from": m["from"], "from_season": m["from_season"], "from_badge": _badge_of(m["from"], m["from_short"]),
         "to": m["to"], "to_badge": _badge_of(m["to"], m["short"])} for m in moves]}


@app.get("/api/players/{player_id}")
def get_player_profile(player_id: str, request: Request):
    _rate_limit(request, "player", 90, 60)
    if not re.fullmatch(r"[0-9a-f]{12}", player_id):
        raise HTTPException(status_code=404, detail="Player not found.")
    rec, seen = _find_player(player_id)
    if not rec:
        raise HTTPException(status_code=404, detail="Player not found.")
    entry = _find_standings_entry_for_team(rec["team_name"], "", rec["league_short"])
    league = LEAGUES_BY_SHORT.get(rec["league_short"], {})
    clubs = [{"season": r["season"], "team": r["club"], "team_logo_url": _badge_of(r["club"], r["short"])}
             for r in reversed(seen["person"]["rows"] if seen else [])]
    events, this = _player_events(rec, seen), _year_of(rec["league_short"])
    totals = collections.Counter((e["season"], "goals" if e["what"] == "goal" else f"{e['what']}_cards") for e in events)
    count = lambda season: {k: totals[(season, k)] for k in ("goals", "green_cards", "yellow_cards", "red_cards")}
    if not rec["has_stat_line"]:
        rec = {**rec, **count(this)}
    if not rec["position"]:
        rec = {**rec, "position": _fantasy.position(db, seen["person"]["ids"] if seen else {rec["player_id"]})}
    return {**rec, "ids": sorted(seen["person"]["ids"]) if seen else [rec["player_id"]], "league": league.get("name", rec["league_short"]),
            "team_url": (entry or {}).get("team_url", "") or _pdata.page(rec["team_name"]),
            "team_logo_url": (entry or {}).get("team_logo_url", "") or _pdata.badge(rec["team_name"]),
            "goals_log": [e for e in events if e["what"] == "goal" and e["season"] == this], "clubs": clubs,
            "seasons": [{"season": s, **count(s)} for s in sorted({e["season"] for e in events}, reverse=True)],
            "awards": [{"season": a["season"], "award": a["award"], "league": _past.league_meta()[a["short"]]["name"]}
                       for a in _awards() if seen and a["player_id"] in seen["person"]["ids"]],
            "kenya": _for_kenya(seen)}


def _for_kenya(seen: dict) -> dict:
    """A player's time in Kenya's teams: {caps, events: [{id, team, short, event, start, games, goals}]}; {} for the others."""
    events = _kenya.of_player({page for r in seen["person"]["rows"] for page in r["pages"]}, _kenya_events()) if seen else []
    if not events:
        return {}
    side = events[0]["team"].split("-")[0]
    return {"caps": max(_kenya.caps(side, e["name"]) for e in events), "events": [{k: v for k, v in e.items() if k != "name"} for e in events]}


@app.get("/api/players/{player_id}/photo")
def get_player_photo(player_id: str, request: Request):
    if not re.fullmatch(r"[0-9a-f]{12}", player_id):
        raise HTTPException(status_code=404, detail="No photo.")
    return _image_response(request, "player", player_id, _pp.get_photo, 86400)


@app.get("/api/admin/players/list")
def admin_list_players(league: str = "", team: str = "", x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """Players the app knows for one team (for the profile form), those only on KHU's lists too. Admin or agent.
    `last_listed` marks somebody KHU has not named for this team this season."""
    _authorize_writer(x_admin_token, x_agent_token)
    if not team:
        return {"players": []}
    pairs, recs = _club_players(team[:120], league[:10], _player_records())
    season = _year_of(league[:10] or (pairs[0][0]["short"] if pairs else ""))
    for seen, mine in pairs:
        recs += mine or [{**_record_of(seen, mine), "last_listed": "" if seen["season"] == season else seen["season"]}]
    recs.sort(key=lambda r: (r.get("last_listed", "") != "", r["player_name"].lower()))
    return {"players": recs}


@app.post("/api/admin/players/profile")
def admin_save_player_profile(payload: PlayerProfileInput, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """Add or update a player's profile (shirt number, position, nationality, captain, bio, photo).
    Only add a photo with the player's permission (a parent/guardian's for under-18s)."""
    who = _authorize_writer(x_admin_token, x_agent_token)
    league = LEAGUES_BY_SHORT.get(payload.league_short.strip().upper())
    if not league:
        raise HTTPException(status_code=400, detail="Unknown league.")
    try:
        pid = _pp.save_profile(league["short"], payload.team_name, payload.player_name, payload.jersey, payload.position,
                               payload.nationality, payload.captain, payload.bio, payload.photo_data_url,
                               payload.remove_photo, who, payload.existing_id if re.fullmatch(r"[0-9a-f]{12}", payload.existing_id or "") else "")
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    _plists.set_hidden(db, pid, False)
    _search_list.cache_clear()
    if league["short"] in _fantasy.LEAGUES:
        _fantasy_profile_saved(payload.existing_id, pid, league["short"])
    logger.info(f"Player profile saved by {who}: {pid}")
    return {"message": f"Saved the profile for {payload.player_name.strip()}.", "player_id": pid}


@app.delete("/api/admin/players/profile/{player_id}")
def admin_delete_player_profile(player_id: str, x_admin_token: str = Header(default="")):
    """Take a player off the app: profile, photo, and the name on KHU's lists. Admin only. Goals recorded on results stay."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    pid = player_id[:12]
    listed = any(pid in p["ids"] for p in _plists.people(db))
    if not _pp.delete_profile(pid) and not listed:
        raise HTTPException(status_code=404, detail="That player is not on the app.")
    _plists.set_hidden(db, pid, True)
    for game in _fantasy.LEAGUES:
        _fantasy.put(db, [{**r, "inside": 0} for r in _fantasy.players(db, game).values() if r["player_id"] == pid], game)
    _season_index["at"] = 0
    _search_list.cache_clear()
    return {"message": "Removed from the app. If KHU's website still names this player, the app leaves the name out. To show them again, save them with the form."}


# ── Import squads (names, shirt numbers, photos) from the KHU website ──────────
_squad_job = {"running": False}
_squad_job_lock = threading.Lock()


class SquadImportInput(BaseModel):
    league_short: str = Field("", max_length=12)


def _fetch_khu_photo(url: str):
    """One KHU image, or None when it is missing, not an image, or too big."""
    import scraper as _sc
    if not is_allowed_khu_url(url):
        return None
    resp = safe_get(_sc._scraper, url, headers=SCRAPER_HEADERS, timeout=20)
    if resp.status_code != 200 or not (resp.headers.get("Content-Type", "").lower().startswith("image/")):
        return None
    if len(resp.content) > _khusquads.MAX_PHOTO_BYTES:
        return None
    return resp.content


def _run_squad_import(league_short: str):
    import scraper as _sc
    job = _squad_job
    job.update({"running": True, "league": league_short or "ALL", "teams_total": 0, "teams_done": 0,
                "created": 0, "updated": 0, "unchanged": 0, "photos": 0, "photos_skipped": 0,
                "failed_teams": [], "started": datetime.now().isoformat(), "finished": "", "message": ""})
    try:
        teams = []
        for blk in _leagues_in_scope(league_short):
            short = (blk.get("short") or "").upper()
            for row in blk.get("standings", []) or []:
                if row.get("team_url") and row.get("team"):
                    teams.append((short, row["team"], row["team_url"]))
        job["teams_total"] = len(teams)
        removed = _plists.hidden(db)
        add = lambda lg, team, player, *rest: "unchanged" if _pp.player_id(lg, team, player) in removed else _pp.add_from_source(lg, team, player, *rest)
        for short, name, url in teams:
            try:
                polite_delay()
                soup = _sc.fetch_page(url)
                if soup is None:
                    job["failed_teams"].append(name)
                    continue
                _khusquads.import_team(soup, short, name, url, lambda u: (polite_delay(), _fetch_khu_photo(u))[1],
                                       add, job)
            except Exception as e:  # noqa: BLE001 - keep going with the next team
                logger.warning("Squad import failed for %s: %s", name, type(e).__name__)
                job["failed_teams"].append(name)
            finally:
                job["teams_done"] += 1
        job["message"] = "Finished."
    except Exception as e:  # noqa: BLE001
        logger.warning("Squad import stopped: %s", type(e).__name__)
        job["message"] = "The import stopped early. Run it again to continue."
    finally:
        job["running"] = False
        job["finished"] = datetime.now().isoformat()


@app.post("/api/admin/players/import-khu")
def admin_import_squads(payload: SquadImportInput, request: Request, background: BackgroundTasks,
                        x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _rate_limit(request, "squadimport", 4, 600)
    league = (payload.league_short or "").strip().upper()
    if league and league not in {lg["short"] for lg in LEAGUES.values()}:
        raise HTTPException(status_code=400, detail="Unknown league.")
    with _squad_job_lock:
        if _squad_job.get("running"):
            raise HTTPException(status_code=409, detail="An import is already running. Wait for it to finish.")
        _squad_job["running"] = True
    background.add_task(_run_squad_import, league)
    return {"message": "Import started. This takes a few minutes; the numbers below update as it goes."}


@app.get("/api/admin/players/import-khu/status")
def admin_import_squads_status(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return dict(_squad_job)


# ── Shop: stores, products, orders, M-Pesa ─────────────────────────────────────
class ShopItemIn(BaseModel):
    product_id: str = Field(max_length=20)
    qty: int = Field(ge=1, le=10)


class ShopOrderIn(BaseModel):
    store_id: str = Field(max_length=20)
    items: List[ShopItemIn] = Field(min_length=1, max_length=10)
    customer_name: str = Field(max_length=80)
    phone: str = Field(max_length=20)
    town: str = Field(max_length=60)
    address: str = Field(max_length=200)
    note: str = Field(default="", max_length=200)
    # The phone app's name for this one checkout, sent again unchanged if Pay is tapped again after a lost answer.
    attempt_id: str = Field(default="", max_length=64)


class ShopStoreIn(BaseModel):
    store_id: str = Field(default="", max_length=20)
    name: str = Field(max_length=60)
    tagline: str = Field(default="", max_length=120)
    whatsapp: str = Field(default="", max_length=20)
    delivery_fee: int = Field(default=0, ge=0, le=20000)
    delivery_note: str = Field(default="", max_length=200)
    active: bool = True
    sort: int = Field(default=0, ge=0, le=1000)
    logo_data_url: str = Field(default="", max_length=420_000)
    remove_logo: bool = False


class ShopProductIn(BaseModel):
    product_id: str = Field(default="", max_length=20)
    store_id: str = Field(max_length=20)
    name: str = Field(max_length=100)
    brand: str = Field(default="", max_length=40)
    category: str = Field(default="", max_length=40)
    description: str = Field(default="", max_length=600)
    price: int = Field(ge=1, le=1_000_000)
    stock: int = Field(ge=0, le=100_000)
    active: bool = True


class ShopImageIn(BaseModel):
    image_data_url: str = Field(max_length=420_000)


class ShopFulfilIn(BaseModel):
    status: str = Field(max_length=20)
    note: str = Field(default="", max_length=200)


def _safe_id(v: str, n: int = 20) -> str:
    return re.sub(r"[^A-Za-z0-9-]", "", v or "")[:n]


def _image_response(request: Request, kind: str, of: str, read, seconds: int = 3600):
    """A picture from the database: read(of) gives (mime, bytes) or None. Those already asked for are in memory (pictures.py);
    only the others count towards a limit, which also stops somebody who goes through all of them again and again."""
    found = pictures.get((kind, of))
    if not found:
        _rate_limit(request, "picture-read", 200, 600)
        asked = pictures.round_()
        found = read(of)
        if not found:
            raise HTTPException(status_code=404, detail="No picture.")
        pictures.keep((kind, of), found, asked)
    mime, raw = found
    return Response(content=raw, media_type=mime, headers={
        "Cache-Control": f"public, max-age={seconds}", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox"})


@app.get("/api/shop/status")
def shop_status():
    return {"payments_ready": _mpesa.configured(), "stores": len(_shop.list_stores())}


@app.get("/api/shop/stores")
def shop_stores(request: Request):
    _rate_limit(request, "shopread", 120, 60)
    return {"stores": _shop.list_stores(), "payments_ready": _mpesa.configured()}


@app.get("/api/shop/stores/{store_id}")
def shop_store(store_id: str, request: Request):
    _rate_limit(request, "shopread", 120, 60)
    store = _shop.get_store(_safe_id(store_id))
    if not store:
        raise HTTPException(status_code=404, detail="Store not found.")
    return {"store": store, "products": _shop.list_products(store["store_id"]), "payments_ready": _mpesa.configured()}


@app.get("/api/shop/stores/{store_id}/logo")
def shop_store_logo(store_id: str, request: Request):
    return _image_response(request, "store", _safe_id(store_id), _shop.get_store_logo)


@app.get("/api/shop/images/{image_id}")
def shop_image(image_id: str, request: Request):
    return _image_response(request, "shop", _safe_id(image_id), _shop.get_image)


@app.get("/api/shop/products/{product_id}")
def shop_product(product_id: str, request: Request):
    _rate_limit(request, "shopread", 120, 60)
    p = _shop.get_product(_safe_id(product_id))
    if not p:
        raise HTTPException(status_code=404, detail="Product not found.")
    return p


class _HideCallbackSecret(logging.Filter):
    """The M-Pesa callback URL contains a secret; never let it reach the request log. Nor a customer's phone number, or
    the address that alerts to a phone are sent to, which is all it takes to change what that phone follows."""
    HIDE = re.compile(r"(/api/shop/mpesa/callback/|[?&](?:phone|endpoint)=)[^\s?&\"]+", re.I)

    def filter(self, record):
        try:
            if isinstance(record.args, tuple):
                record.args = tuple(self.HIDE.sub(r"\1***", a) if isinstance(a, str) else a for a in record.args)
        except Exception:  # noqa: BLE001
            pass
        return True


logging.getLogger("uvicorn.access").addFilter(_HideCallbackSecret())


_shop_open_orders: dict = {}  # ip -> recent order ids (memory only)


@app.post("/api/shop/orders")
def shop_create_order(payload: ShopOrderIn, request: Request):
    """Create an order and send the M-Pesa PIN request to the customer's phone."""
    _rate_limit(request, "shoporder", 6, 600)
    if not _mpesa.configured():
        raise HTTPException(status_code=503, detail="Payments are not switched on yet. Please try again later.")
    # One visitor cannot tie up the stock with unpaid orders (they hold items for 15 minutes each).
    ip = _client_ip(request)
    if _shop.count_open(_shop_open_orders.get(ip, [])) >= 2:
        raise HTTPException(status_code=429, detail="You already have payments waiting. Finish or wait for them to time out first.")
    try:
        order = _shop.create_order(_safe_id(payload.store_id), [i.model_dump() for i in payload.items], payload.customer_name,
                                   payload.phone, payload.town, payload.address, payload.note, attempt_id=payload.attempt_id)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    if order.get("reused"):
        # The same checkout again: its order already exists (and its M-Pesa request was already sent). Never send a second.
        waiting = order["status"] == "pending_payment"
        return {"order_id": order["order_id"], "total": order["total"], "status": order["status"],
                "message": "Check your phone and enter your M-Pesa PIN to pay." if waiting else "This order is already paid."}
    try:
        res = _mpesa.stk_push(order["phone"], order["total"], order["order_id"], "Order")
        _shop.attach_checkout(order["order_id"], res["checkout_request_id"], res["merchant_request_id"])
    except Exception as e:  # noqa: BLE001
        logger.warning("STK push failed for %s: %s", order["order_id"], type(e).__name__)
        _shop.fail_order(order["order_id"], "We could not send the M-Pesa request.")
        raise HTTPException(status_code=502, detail="We could not send the M-Pesa request to your phone. Please try again.")
    _shop_open_orders[ip] = (_shop_open_orders.get(ip, []) + [order["order_id"]])[-10:]
    if len(_shop_open_orders) > 20000:
        _shop_open_orders.pop(next(iter(_shop_open_orders)))
    return {"order_id": order["order_id"], "total": order["total"], "status": "pending_payment",
            "message": "Check your phone and enter your M-Pesa PIN to pay."}


@app.get("/api/shop/orders/{order_id}")
def shop_order_status(order_id: str, request: Request, phone: str = ""):
    """The customer's own order, found only with the order code AND the phone used. Re-asks Safaricom if the callback is late."""
    _rate_limit(request, "shopstatus", 60, 60)
    order, pending_checkout = _shop.get_order_for_customer(_safe_id(order_id, 12), phone)
    if not order:
        raise HTTPException(status_code=404, detail="We could not find that order. Check the code and phone number.")
    if pending_checkout and _mpesa.configured():
        try:
            q = _mpesa.stk_query(pending_checkout)
            if q["state"] != "pending":
                _shop.apply_payment_result(pending_checkout, q["state"] == "paid", q.get("reason", ""), q.get("receipt", ""), None)
                order, _ = _shop.get_order_for_customer(_safe_id(order_id, 12), phone)
        except Exception as e:  # noqa: BLE001 - the callback may still arrive
            logger.info("STK query skipped: %s", type(e).__name__)
    return order


# Seconds to wait before each question to Safaricom about a reported payment. Right after a payment it can still
# answer "being processed", so it is asked again a little later; after that the every-minute check takes over.
_MPESA_CONFIRM_WAITS = (0, 4, 10)
_mpesa_wait = time.sleep  # tests swap this for a no-op


def _confirm_mpesa_report(parsed: dict) -> str:
    """Act on a payment report only once Safaricom itself confirms it. Returns paid / failed / ignored /
    amount_mismatch, or "unconfirmed" when Safaricom has not decided yet (the every-minute check settles those)."""
    cid = parsed["checkout_request_id"]
    for wait in _MPESA_CONFIRM_WAITS:
        if wait:
            _mpesa_wait(wait)
        try:
            q = _mpesa.stk_query(cid)
        except Exception as e:  # noqa: BLE001 - Safaricom busy: ask again, or leave it to the minute check
            logger.info("M-Pesa confirm for %s skipped: %s", cid[:12], type(e).__name__)
            continue
        state = q.get("state")
        if state == "paid":
            if parsed["ok"]:
                # Confirmed: keep the report's receipt, and its amount must still match the order.
                result = _shop.apply_payment_result(cid, True, "", parsed["receipt"], parsed["amount"], require_amount=True)
            else:
                result = _shop.apply_payment_result(cid, True, "", q.get("receipt", ""), None)
        elif state == "failed":
            if parsed["ok"]:
                logger.warning("M-Pesa report for %s said paid but Safaricom says it was not", cid[:12])
            result = _shop.apply_payment_result(cid, False, q.get("reason") or parsed["reason"], "", None)
        else:
            continue
        logger.info("M-Pesa report %s confirmed by Safaricom -> %s", cid[:12], result)
        return result
    logger.info("M-Pesa report %s not confirmed yet; the every-minute check will settle it", cid[:12])
    return "unconfirmed"


@app.post("/api/shop/mpesa/callback/{secret}")
async def shop_mpesa_callback(secret: str, request: Request, background: BackgroundTasks):
    """Safaricom reports the payment here. Only the secret URL we gave them is accepted.
    Safaricom does not sign these reports, so the secret address is all that shows where one came from. A report is
    therefore never believed on its word: Safaricom is asked about that payment request after we answer (it expects
    an answer within seconds), and only its own answer marks an order paid or failed."""
    if not _mpesa.callback_secret() or not hmac.compare_digest(secret.encode("utf-8"), _mpesa.callback_secret().encode("utf-8")):
        raise HTTPException(status_code=404, detail="Not found.")
    try:
        raw = await request.body()
        if len(raw) > 20_000:
            raise ValueError("too large")
        parsed = _mpesa.parse_callback(json.loads(raw))
    except Exception:  # noqa: BLE001
        parsed = None
    if parsed and _mpesa.configured():
        background.add_task(_confirm_mpesa_report, parsed)
    return {"ResultCode": 0, "ResultDesc": "Accepted"}


def _admin_only(x_admin_token: str):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")


@app.get("/api/admin/shop/overview")
def admin_shop_overview(x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    return {"stores": _shop.list_stores(admin=True), "settlement": _shop.settlement_summary(), "payments_ready": _mpesa.configured(),
            "mpesa_env": os.environ.get("MPESA_ENV", "sandbox")}


@app.post("/api/admin/shop/stores")
def admin_shop_save_store(payload: ShopStoreIn, x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    try:
        sid = _shop.save_store(_safe_id(payload.store_id), payload.name, payload.tagline, payload.whatsapp, payload.delivery_fee,
                               payload.delivery_note, payload.active, payload.sort, payload.logo_data_url, payload.remove_logo)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"message": f"Saved {payload.name.strip()}.", "store_id": sid}


@app.delete("/api/admin/shop/stores/{store_id}")
def admin_shop_delete_store(store_id: str, x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    res = _shop.delete_store(_safe_id(store_id))
    if res == "missing":
        raise HTTPException(status_code=404, detail="Store not found.")
    return {"message": "Store removed." if res == "deleted" else "This store has orders, so it was hidden instead of deleted."}


@app.get("/api/admin/shop/stores/{store_id}/products")
def admin_shop_products(store_id: str, x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    return {"products": _shop.list_products(_safe_id(store_id), admin=True)}


@app.post("/api/admin/shop/products")
def admin_shop_save_product(payload: ShopProductIn, x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    try:
        pid = _shop.save_product(_safe_id(payload.product_id), _safe_id(payload.store_id), payload.name, payload.brand, payload.category,
                                 payload.description, payload.price, payload.stock, payload.active)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"message": f"Saved {payload.name.strip()}.", "product_id": pid}


@app.delete("/api/admin/shop/products/{product_id}")
def admin_shop_delete_product(product_id: str, x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    if not _shop.delete_product(_safe_id(product_id)):
        raise HTTPException(status_code=404, detail="Product not found.")
    return {"message": "Product removed."}


@app.post("/api/admin/shop/products/{product_id}/images")
def admin_shop_add_image(product_id: str, payload: ShopImageIn, x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    try:
        iid = _shop.add_image(_safe_id(product_id), payload.image_data_url)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"message": "Picture added.", "image_id": iid}


@app.delete("/api/admin/shop/images/{image_id}")
def admin_shop_delete_image(image_id: str, x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    if not _shop.delete_image(_safe_id(image_id)):
        raise HTTPException(status_code=404, detail="Picture not found.")
    return {"message": "Picture removed."}


@app.get("/api/admin/shop/orders")
def admin_shop_orders(status: str = "", store_id: str = "", x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    return {"orders": _shop.list_orders(status[:20], _safe_id(store_id))}


@app.post("/api/admin/shop/orders/{order_id}/status")
def admin_shop_order_status(order_id: str, payload: ShopFulfilIn, x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    try:
        st = _shop.set_fulfilment(_safe_id(order_id, 12), payload.status, payload.note)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"message": f"Order marked {st}."}


@app.post("/api/admin/players/merge-duplicates")
def admin_merge_duplicate_players(x_admin_token: str = Header(default="")):
    """Players of one team who share a shirt number are one person: merge them (admin only)."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    merged = _pp.merge_duplicate_jerseys()
    return {"message": f"Merged {len(merged)} duplicate player(s)." if merged else "No duplicates found: every shirt number is used once per team.",
            "merged": merged}


@app.get("/api/admin/players/profiles/export")
def admin_export_player_profiles(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {"player_profiles": _pp.export_all(), "player_lists": _plists.saved(db), "players_removed": sorted(_plists.hidden(db)),
            "match_sheets": _sheets.saved(db)}


# ══════════════════════════════════════════════════════
# AGENTS — accounts for people who help enter results
# ══════════════════════════════════════════════════════

@app.post("/api/admin/agents/create")
def admin_create_agent(payload: AgentCreateInput, x_admin_token: str = Header(default="")):
    """Create a new agent account. Admin-only — agents can't create other agents."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if len(payload.password) < 10:
        raise HTTPException(status_code=400, detail="Password must be at least 10 characters.")
    created = db.create_agent(payload.username.strip(), payload.password, payload.display_name.strip())
    if not created:
        raise HTTPException(status_code=409, detail=f"Username '{payload.username}' already exists.")
    return {"message": f"Agent '{payload.display_name}' created.", "username": payload.username}


@app.get("/api/admin/agents/list")
def admin_list_agents(x_admin_token: str = Header(default="")):
    """List every agent account (active or deactivated). Admin-only."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {"agents": db.list_agents()}


@app.get("/api/admin/agents/export-seed")
def admin_export_agents_seed(x_admin_token: str = Header(default="")):
    """
    Export agent accounts (including password HASHES) as JSON. Paste the
    value of "agents" — as one line of JSON — into the AGENTS_SEED env var
    on Render so accounts survive cold starts. Treat the output as a
    secret; never commit it to the repo. Admin-only.
    """
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {"agents": db.export_agents_raw()}


@app.post("/api/admin/agents/{username}/deactivate")
def admin_deactivate_agent(username: str, x_admin_token: str = Header(default="")):
    """
    Deactivate an agent — takes effect immediately, including for any
    session they're already logged into (every write re-checks
    agents.active, not just login time). Doesn't delete their past
    entered_by history. Admin-only.
    """
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    updated = db.set_agent_active(username, False)
    if not updated:
        raise HTTPException(status_code=404, detail=f"No agent found with username '{username}'.")
    # The links they made for games are ways in too. What was entered with them stays.
    name, ended = next((a["display_name"] for a in db.list_agents() if a["username"] == username), None), 0
    with _ground_lock:
        for rec in _ground.games(db).values():
            if rec["link"] and rec["by"] == name:
                _ground.save(db, {**rec, "link": "", "until": ""})
                ended += 1
    return {"message": f"Agent '{username}' deactivated.", "links_ended": ended}


@app.post("/api/admin/agents/{username}/reactivate")
def admin_reactivate_agent(username: str, x_admin_token: str = Header(default="")):
    """Reactivate a previously-deactivated agent. Admin-only."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    updated = db.set_agent_active(username, True)
    if not updated:
        raise HTTPException(status_code=404, detail=f"No agent found with username '{username}'.")
    return {"message": f"Agent '{username}' reactivated."}


@app.post("/api/agent/login")
def agent_login(payload: AgentLoginInput, request: Request):
    """
    Public endpoint — an agent logs in with their username/password and
    gets back a session token (valid 3 days) to use as the
    x-agent-token header on every subsequent write. Deliberately gives
    the same error for "no such user" and "wrong password" so a login
    attempt can't be used to discover valid usernames.
    """
    ip = _client_ip(request)
    acct = "agent:" + payload.username.strip().lower()[:80]
    _login_check_allowed(ip, acct, 10)
    display_name = db.verify_agent_login(payload.username.strip(), payload.password)
    if not display_name:
        _login_record_failure(ip, acct)
        raise HTTPException(status_code=401, detail="Incorrect username or password.")
    token = db.create_agent_session(payload.username.strip())
    return {"token": token, "display_name": display_name}


@app.post("/api/agent/logout", status_code=204)
def agent_logout(request: Request, x_agent_token: str = Header(default="")):
    """End an agent session on the SERVER. Before this, 'Log out' only forgot the token in the browser, so a token copied
    from a shared phone kept working until it ran out."""
    _rate_limit(request, "agent-logout", 30, 60)
    db.revoke_agent_session(x_agent_token)
    return Response(status_code=204)


@app.post("/api/admin/login")
def admin_login(payload: AgentLoginInput, request: Request):
    """
    Public endpoint — YOU log in with a human-memorable username/
    password (ADMIN_USERNAME/ADMIN_PASSWORD env vars) and get back the
    actual ADMIN_TOKEN to use for every subsequent request. This means
    the raw token never needs to be typed, pasted, or visibly stored in
    the admin page itself — only these credentials do, exactly like the
    agent login already works. Deliberately gives the same error for
    wrong username or wrong password, so a login attempt can't be used
    to guess which part was correct. Fails closed if ADMIN_USERNAME/
    ADMIN_PASSWORD aren't set in the environment yet.
    """
    if not ADMIN_USERNAME or not ADMIN_PASSWORD:
        raise HTTPException(status_code=503, detail="Admin login isn't configured yet — set ADMIN_USERNAME and ADMIN_PASSWORD in the environment.")
    ip = _client_ip(request)
    _login_check_allowed(ip, "admin:global", 30)
    username_ok = secrets.compare_digest(payload.username.strip().encode("utf-8"), ADMIN_USERNAME.encode("utf-8"))
    password_ok = secrets.compare_digest(payload.password.encode("utf-8"), ADMIN_PASSWORD.encode("utf-8"))
    if not (username_ok and password_ok):
        _login_record_failure(ip, "admin:global")
        raise HTTPException(status_code=401, detail="Incorrect username or password.")
    # Hand the browser a short-lived signed session, NOT the permanent master token.
    return {"admin_token": _make_admin_session(), "expires_in": ADMIN_SESSION_TTL_SECONDS}


@app.post("/api/admin/session")
def admin_session_from_token(request: Request, x_admin_token: str = Header(default="")):
    """Emergency way in: swap the master ADMIN_TOKEN for an 8-hour browser session. The username/password login has a
    site-wide lockout (30 wrong tries in 15 minutes from anywhere) so nobody can guess the password from many
    addresses, but that also let anyone lock YOU out on purpose. The master token is a long random secret that cannot
    be guessed, so this route is not part of that lockout (it is still limited per address)."""
    _rate_limit(request, "admin-session", 10, 900)
    if not ADMIN_TOKEN or not secrets.compare_digest((x_admin_token or "").encode("utf-8"), ADMIN_TOKEN.encode("utf-8")):
        raise HTTPException(status_code=401, detail="That is not the admin token.")
    return {"admin_token": _make_admin_session(), "expires_in": ADMIN_SESSION_TTL_SECONDS}


# ══════════════════════════════════════════════════════
# TOURNAMENTS — separate from league data
# ══════════════════════════════════════════════════════

class TournamentInput(BaseModel):
    id: Optional[str] = Field(default=None, max_length=80)
    name: str = Field(max_length=150)
    start_date: str = Field(default="", max_length=32)
    end_date: str = Field(default="", max_length=32)
    venue: str = Field(default="", max_length=150)
    description: str = Field(default="", max_length=2000)
    status: str = Field(default="upcoming", max_length=20)


class TournamentMatchInput(BaseModel):
    match_id: Optional[str] = Field(default=None, max_length=80)
    stage: str = Field(default="", max_length=80)
    group_name: str = Field(default="", max_length=80)
    home_team: str = Field(max_length=120)
    away_team: str = Field(max_length=120)
    home_score: Optional[int] = Field(default=None, ge=0, le=99)
    away_score: Optional[int] = Field(default=None, ge=0, le=99)
    # Shoot-out goals, only kept for a level game (the database drops them otherwise).
    home_so: Optional[int] = Field(default=None, ge=0, le=99)
    away_so: Optional[int] = Field(default=None, ge=0, le=99)
    date: str = Field(default="", max_length=32)
    venue: str = Field(default="", max_length=150)
    # The score the page showed, [home, away, shoot-out home, shoot-out away]. When another has been saved since, nothing is.
    seen: Optional[List[Optional[int]]] = Field(default=None, max_length=4)


def _tournament_summary(t: dict, matches: list) -> dict:
    mine = [m for m in matches if m["tournament_id"] == t["id"]]
    return {**t, "matches_total": len(mine), "winners": _seot.winners_short(mine),
            "matches_played": sum(1 for m in mine if tn.match_state(m) == "FT")}


@app.get("/api/tournaments")
def list_tournaments():
    """Public: all tournaments, newest first. Never includes league data."""
    all_matches = db.load_tournament_matches()
    items = [_tournament_summary(t, all_matches) for t in db.load_tournaments()]
    items.sort(key=lambda t: (t.get("start_date") or ""), reverse=True)
    return {"tournaments": items}


@app.get("/api/tournaments/{tournament_id}")
def get_tournament_detail(tournament_id: str, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """Public: one tournament with matches, stages and computed group tables. Who entered a score (an agent's own name)
    is told to the admin and the agents only."""
    detail = _tournament_detail(tournament_id)
    if not _is_admin(x_admin_token) and not db.verify_agent_session(x_agent_token):
        for m in detail["matches"]:
            m.pop("entered_by", None)
    return detail


def _tournament_detail(tournament_id: str) -> dict:
    t = db.get_tournament(tournament_id)
    if not t:
        raise HTTPException(status_code=404, detail="Tournament not found.")
    detail = tn.build_tournament_detail(t, db.load_tournament_matches(tournament_id))
    detail["tournament"] = {**detail["tournament"], "ground": _mplan.ground(t.get("venue"))}
    # Fill crest logos where a team name confidently matches a league team
    # (same conservative matching as everywhere else); otherwise no logo.
    logo_lookup = build_team_logo_lookup()
    if logo_lookup:
        backfill_match_logos(detail["matches"], logo_lookup, build_fuzzy_team_records())
    # Live scores from the FIH feed (memory only — never saved as a result until FIH says it's finished).
    live_n = 0
    for m in detail["matches"]:
        lv = fih_feed.live_for(m["match_id"]) if m.get("home_score") is None else None
        if lv:
            m["live"] = lv; live_n += 1
    detail["live_count"] = live_n
    # Goal scorers named in the organisers' sheet (where the tournament reads one).
    try:
        detail["top_scorers"] = tn.top_scorers(detail["matches"], db.load_sheet_scorers(tournament_id))
        if tms_feed.linked(db, tournament_id):
            detail["scorers_from"] = "fih"
    except Exception as e:  # never let scorers break the tournament page
        logger.warning("Top scorers failed: %s", type(e).__name__)
        detail["top_scorers"] = []
    detail["kenya"] = [{"team": e["team"], "id": e["id"], "name": _kenya.TEAMS[e["team"]][0]} for e in _kenya_events() if e.get("tid") == tournament_id]
    hl = {h["match_id"]: h for h in db.load_highlights(tournament_id)}
    for m in detail["matches"]:
        h = hl.get(m["match_id"])
        if h:
            m["highlight"] = {"youtube_id": h["youtube_id"], "credit": h.get("credit") or ""}
    return detail


@app.post("/api/admin/tournaments/save")
def admin_save_tournament(payload: TournamentInput, x_admin_token: str = Header(default="")):
    """Create (no id) or update (with id) a tournament. Admin-only."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Tournament name is required.")
    if payload.status not in tn.VALID_STATUS:
        raise HTTPException(status_code=400, detail=f"Status must be one of {', '.join(tn.VALID_STATUS)}.")
    for label, v in (("Start date", payload.start_date), ("End date", payload.end_date)):
        if v and not tn.parse_date(v):
            raise HTTPException(status_code=400, detail=f"{label} must look like 2026-10-10.")
    tid = payload.id or tn.slugify(name)
    if not payload.id and db.get_tournament(tid):
        tid = f"{tid}-{secrets.token_hex(2)}"
    db.init_tournament_tables()
    db.save_tournament({"id": tid, "name": name, "start_date": payload.start_date.strip(),
                        "end_date": payload.end_date.strip(), "venue": payload.venue.strip(),
                        "description": payload.description.strip(), "status": payload.status})
    _search_list.cache_clear()
    return {"message": f"Tournament '{name}' saved.", "id": tid}


@app.delete("/api/admin/tournaments/{tournament_id}")
def admin_delete_tournament(tournament_id: str, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if not db.delete_tournament(tournament_id):
        raise HTTPException(status_code=404, detail="Tournament not found.")
    tms_feed.forget(db, tournament_id)
    _search_list.cache_clear()
    return {"message": "Tournament and its matches deleted."}


@app.post("/api/admin/tournaments/{tournament_id}/matches/save")
def save_tournament_match_endpoint(tournament_id: str, payload: TournamentMatchInput,
                                   x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """Add/edit a tournament match. Admin: anything. Agent: only enter or correct
    an EXISTING fixture's score; the fixture itself (stage, date, venue) is locked
    and team names must come from the tournament's own roster (no free typing)."""
    entered_by = _authorize_writer(x_admin_token, x_agent_token)
    is_admin = _is_admin(x_admin_token)
    if not db.get_tournament(tournament_id):
        raise HTTPException(status_code=404, detail="Tournament not found.")
    data = payload.dict(exclude={"seen"})
    now_ = next((x for x in db.load_tournament_matches(tournament_id) if x["match_id"] == payload.match_id), None) if payload.match_id and payload.seen is not None else None
    if now_:
        score = lambda x: [x.get(k) for k in ("home_score", "away_score", "home_so", "away_so")]  # noqa: E731
        if score(now_) not in ([*payload.seen, None, None, None, None][:4], score(data)):
            has = f"is {now_['home_score']}-{now_['away_score']} now" if now_.get("home_score") is not None else "has been taken out"
            raise HTTPException(status_code=409, detail=f"Somebody changed this game while you had it open: the score {has}. Look at it again, then save.")
    data = {k: (v.strip() if isinstance(v, str) else v) for k, v in data.items()}

    if not is_admin:
        all_ms = db.load_tournament_matches(tournament_id)
        existing = next((x for x in all_ms if x["match_id"] == payload.match_id), None) if payload.match_id else None
        if not existing:
            raise HTTPException(status_code=403, detail="Agents can only enter scores for fixtures that already exist. Ask the admin to add new fixtures.")
        roster = {n.lower() for n in tn.build_rosters(all_ms).get(tn.stage_prefix(existing.get("stage") or existing.get("group_name") or ""), [])}
        for side in ("home_team", "away_team"):
            nm = data[side]
            if nm.lower() != existing[side].strip().lower() and nm.lower() not in roster:
                raise HTTPException(status_code=400, detail=f"'{nm}' isn't a team in this tournament — pick one from the list.")
        for k in ("stage", "group_name", "date", "venue"):
            data[k] = existing.get(k) or ""

    err = tn.validate_match(data)
    if err:
        raise HTTPException(status_code=400, detail=err)
    data["match_id"] = payload.match_id or secrets.token_hex(6)
    data["tournament_id"] = tournament_id
    data["entered_by"] = entered_by
    db.save_tournament_match(data)
    return {"message": "Match saved.", "match_id": data["match_id"]}


@app.get("/api/admin/fih-feed/status")
def fih_feed_status(x_admin_token: str = Header(default="")):
    """Admin: when the FIH feed last ran, what it saved, and any scores it refused to overwrite."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {**{k: v for k, v in fih_feed.STATUS.items() if not k.startswith("_")}, "live_now": len(fih_feed.LIVE),
            "checked_every_seconds": 20}


@app.post("/api/admin/fih-feed/run")
def fih_feed_run(request: Request, x_admin_token: str = Header(default="")):
    """Admin: fetch from FIH right now (ignores the match-day time window)."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _rate_limit(request, "fihrun", 6, 60)
    return fih_feed.run_once(db, force=True)


# ── Kenya's national teams (kenya.py), filled in from FIH's match system (tms_feed.py) ──
_khu_of = {}  # {(name, men or women): KHU's page of the one player on its lists with that name}, for the lists in "lists"


def _khu_page_of(name: str, side: str) -> str:
    """KHU's page of a player new to Kenya's squad: somebody on KHU's lists of that side with all words of the name in theirs,
    and nobody else like that."""
    people = _plists.people(db)
    if _khu_of.get("lists") is not people:
        _khu_of.clear()
        _khu_of["lists"] = people
    if (name, side) not in _khu_of:
        words = set(name.lower().split())
        found = [p for p in people if len(words) > 1 and any(words <= set(n.lower().split()) for r in p["rows"] if _th.league_gender(r["short"]) == side for n in r["names"])]
        _khu_of[(name, side)] = sorted(found[0]["rows"][-1]["pages"])[0] if len(found) == 1 else ""
    return _khu_of[(name, side)]


def _kenya_extra(tid: str) -> dict:
    """What FIH's match system says about Kenya's teams at one tournament, with the names the players go by here."""
    senior = not _kenya.age((db.get_tournament(tid) or {}).get("name") or "")
    return {side: {**x, "squad": _kenya.dress(x.get("squad") or [], side, senior, _khu_page_of), "prizes": [{**p, "name": _kenya.known_as(p["name"], side)} for p in x.get("prizes") or []]}
            for side, x in tms_feed.extra(db, tid).items()}


def _kenya_events() -> list:
    """Every event of Kenya's teams, newest first."""
    every = [t for t in _seo_tournaments() if _kenya.national(*t)]
    return _kenya.events(every, _seo_today().isoformat(), _kenya_extra, fih_feed.live_for, lambda tid, mid: tms_feed.number(db, tid, mid))


def _player_page(khu: str):
    """KHU's page of a player -> the id of their page in the app: "" when there is none, None when the admin took them off."""
    known = _plists.by_page(db)
    return "" if khu not in known else known[khu] and known[khu][1]


@app.get("/api/kenya")
def kenya_teams():
    """Kenya's national teams and what each plays next."""
    return _kenya.front(_kenya_events(), _seo_today().isoformat())


@app.get("/api/kenya/umpires")
def kenya_umpires():
    """Kenya's umpires and officials at international tournaments: internationals, and every tournament they worked at."""
    return officials.page(db)


@app.get("/api/kenya/clubs")
def kenya_clubs():
    """Kenyan clubs at Africa's club cup: medals by club, and every edition."""
    return africa_clubs.page(_seo_today().isoformat(), _club_link)


def _club_link(club: str, side: str) -> dict:
    """{url, badge, league} for opening a club's page here; {} for a club that has none."""
    url, short = _pdata.page(club), "PLW" if side == "women" else "PLM"
    return {"url": url, "badge": _badge_of(club, short), "league": short} if url else {}


@app.get("/api/kenya/{team}")
def kenya_team(team: str):
    """One national team: next game, world ranking, the road to the next big tournaments, every tournament with its games and
    squad, finishes, opponents, scorers, caps, records and prizes."""
    if team not in _kenya.TEAMS:
        raise HTTPException(status_code=404, detail="Team not found.")
    page = _kenya.team_page(team, _kenya_events(), _seo_today().isoformat(), _player_page, rankings.current(db))
    game = (page["next"] or {}).get("game")
    if game:
        page["next"]["game"] = {**game, **_cup_ballot(game["id"])}
    return page


@app.get("/api/kenya/game/{number}")
def kenya_game(number: int):
    """One of Kenya's games in full: scorers, cards, the shoot-out, line-ups and umpires. number: the one it has at FIH, `fih` in the
    lists of games. The page of a past game nobody has opened yet is read from FIH now (tms_games.py)."""
    found = _kenya.find_game(_kenya_events(), number)
    if not found:
        raise HTTPException(status_code=404, detail="Game not found.")
    return _kenya.game_page(*found, tms_games.sheet(db, number, found[1]), _player_page, rankings.current(db))


@app.get("/api/admin/tms-feed/status")
def tms_feed_status(x_admin_token: str = Header(default="")):
    """Admin: which of Kenya's tournaments FIH's match system fills in, when it was last read, and what went wrong."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return _tms_status()


def _tms_status() -> dict:
    return {**tms_feed.STATUS, "past_games": {**tms_games.STATUS, "all": len(_kenya.past_games())}, "new": tms_new.STATUS, "officials": officials.STATUS}


@app.get("/api/admin/rankings/status")
def rankings_status(x_admin_token: str = Header(default="")):
    """Admin: when each of FIH's world rankings was last read, and what went wrong."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {**rankings.STATUS, "shown": {k: {x: r[x] for x in ("updated", "rank", "of")} for k, r in rankings.current(db).items()}}


@app.post("/api/admin/rankings/run")
def rankings_run(request: Request, x_admin_token: str = Header(default="")):
    """Admin: read all six rankings right now."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _rate_limit(request, "rankrun", 3, 300)
    return rankings.run_once(db, force=True)


@app.post("/api/admin/tms-feed/run")
def tms_feed_run(request: Request, x_admin_token: str = Header(default="")):
    """Admin: look at FIH's match system right now. The look for new tournaments starts within a minute and takes some fifteen."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _rate_limit(request, "tmsrun", 6, 60)
    tms_feed.run_once(db, force=True)
    tms_new.look_now()
    return _tms_status()


class TmsLinkInput(BaseModel):
    tournament_id: str = Field(max_length=80)
    men: int = Field(default=0, ge=0, le=999999)
    women: int = Field(default=0, ge=0, le=999999)


@app.post("/api/admin/tms-feed/link")
def tms_feed_link(payload: TmsLinkInput, x_admin_token: str = Header(default="")):
    """Admin: say which competitions at tms.fih.ch are this tournament's, when they were not found by name and dates."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if not db.get_tournament(payload.tournament_id):
        raise HTTPException(status_code=404, detail="Tournament not found.")
    for side, number in (("men", payload.men), ("women", payload.women)):
        tms_feed.link(db, payload.tournament_id, side, number)
    return {"message": "Saved. The games come with the next look, within a minute."}


@app.get("/api/admin/sheet-feed/status")
def sheet_feed_status(x_admin_token: str = Header(default="")):
    """Admin: which tournaments read scores from a Google Sheet, when each last ran, and what it couldn't use."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {"feeds": {tid: {**sheet_feed.STATUS.get(tid, {}), "configured": True} for tid in sheet_feed.feeds()},
            "checked_every_seconds": 60}


@app.post("/api/admin/sheet-feed/run")
def sheet_feed_run(request: Request, x_admin_token: str = Header(default="")):
    """Admin: read the sheet(s) right now (ignores the match-day time window)."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _rate_limit(request, "sheetrun", 6, 60)
    return sheet_feed.run_once(db, force=True)


_YT_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def youtube_id_from(text: str):
    """A YouTube link (watch?v=, youtu.be/, shorts/, live/, embed/) or a bare id -> the 11-character
    video id, or None. Only youtube.com / youtu.be hosts are accepted."""
    t = (text or "").strip()
    if _YT_ID.match(t):
        return t
    try:
        from urllib.parse import urlparse, parse_qs
        u = urlparse(t if "://" in t else "https://" + t)
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    if u.scheme not in ("http", "https"):
        return None
    vid = None
    if host == "youtu.be":
        vid = u.path.strip("/").split("/")[0]
    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtube-nocookie.com", "www.youtube-nocookie.com"):
        if u.path == "/watch":
            vid = (parse_qs(u.query).get("v") or [""])[0]
        else:
            parts = [p for p in u.path.split("/") if p]
            if len(parts) >= 2 and parts[0] in ("shorts", "live", "embed", "v"):
                vid = parts[1]
    return vid if vid and _YT_ID.match(vid) else None


def _clean_credit(c) -> str:
    return re.sub(r"[\x00-\x1f<>]", "", str(c or "")).strip()[:60]


class HighlightInput(BaseModel):
    match_id: str = Field(max_length=80)
    url: str = Field(max_length=300)
    credit: str = Field(default="", max_length=60)


@app.post("/api/admin/tournaments/{tournament_id}/highlights")
def save_match_highlight(tournament_id: str, payload: HighlightInput, x_admin_token: str = Header(default="")):
    """Admin: attach a YouTube highlights video to one game of this tournament (replaces any earlier one)."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if not any(m["match_id"] == payload.match_id for m in db.load_tournament_matches(tournament_id)):
        raise HTTPException(status_code=404, detail="That game isn't in this tournament.")
    vid = youtube_id_from(payload.url)
    if not vid:
        raise HTTPException(status_code=400, detail="Paste a YouTube link (youtube.com/watch?v=..., youtu.be/..., or youtube.com/shorts/...).")
    db.save_highlight({"match_id": payload.match_id, "tournament_id": tournament_id, "youtube_id": vid,
                       "credit": _clean_credit(payload.credit), "added_by": "Admin"})
    return {"message": "Highlights saved.", "youtube_id": vid}


@app.delete("/api/admin/tournaments/highlights/{match_id}")
def delete_match_highlight(match_id: str, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if not db.delete_highlight(match_id):
        raise HTTPException(status_code=404, detail="No highlights for that game.")
    return {"message": "Highlights removed."}


@app.get("/api/admin/yt-highlights/status")
def yt_highlights_status(x_admin_token: str = Header(default="")):
    """Admin: last automatic highlights check — what was attached, and titles it couldn't place."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {**yt_highlights.STATUS, "channels": yt_highlights.channels()}


@app.post("/api/admin/yt-highlights/run")
def yt_highlights_run(request: Request, x_admin_token: str = Header(default="")):
    """Admin: check the channel(s) now."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _rate_limit(request, "ytrun", 6, 60)
    return yt_highlights.run_once(db, force=True)


@app.get("/api/tournaments/{tournament_id}/match/{match_id}")
def tournament_match_centre(tournament_id: str, match_id: str):
    """Public: one game's match centre — goal scorers with minutes, cards, strokes, score by half; line-ups and umpires of a game
    that FIH's match system fills in."""
    m = next((x for x in db.load_tournament_matches(tournament_id) if x["match_id"] == match_id), None)
    if not m:
        raise HTTPException(status_code=404, detail="Game not found.")
    return {"match_id": match_id, "details": db.load_match_detail(match_id), **_cup_sheet(tournament_id, m), **_cup_ballot(match_id)}


def _cup_sheet(tid: str, m: dict) -> dict:
    """{sheet: {kicks, lineups, officials}} of a tournament's game, the teams in our order; {} when it has none."""
    number = tms_feed.number(db, tid, m["match_id"])
    sheet = tms_games.load(db, number) if number else {}
    if not sheet:
        return {}
    if sheet["home"] != m["home_team"]:
        sheet = tms_pages.turned(sheet)
    event = next((e for e in _kenya_events() if any(g.get("fih") == number for g in e["games"])), None)
    if event:
        sheet = _kenya.named(sheet, event, _player_page)
    return {"sheet": {k: sheet[k] for k in ("kicks", "lineups", "officials")}}


@app.get("/api/admin/match-centre/status")
def match_centre_status(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {**match_centre.STATUS, "linked_games": len(db.load_match_detail_links())}


class PasteResultsInput(BaseModel):
    text: str = Field(max_length=6000)
    apply: bool = False
    gender: Optional[str] = Field(default=None, max_length=10)


@app.post("/api/admin/tournaments/{tournament_id}/paste-results")
def paste_tournament_results(tournament_id: str, payload: PasteResultsInput, request: Request,
                             x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """Fill scores for EXISTING tournament games from pasted lines like 'Kenya 3-1 Poland (Women)'.
    apply=false previews; apply=true saves. Never changes a game that already has a score and never
    creates a game or team. Admin or an active agent."""
    _rate_limit(request, "paste", 30, 60)
    entered_by = _authorize_writer(x_admin_token, x_agent_token)
    if not db.get_tournament(tournament_id):
        raise HTTPException(status_code=404, detail="Tournament not found.")
    rows, problems = ti.parse_pasted(payload.text, payload.gender)
    report, updates = ti.plan_updates(rows, db.load_tournament_matches(tournament_id), source="paste")
    saved = ti.apply_updates(updates, entered_by, db.save_tournament_match) if payload.apply else 0
    return {"applied": bool(payload.apply), "saved": saved, "would_save": len(updates), "report": problems + report}


@app.delete("/api/admin/tournaments/matches/{match_id}")
def delete_tournament_match_endpoint(match_id: str, x_admin_token: str = Header(default="")):
    # Admin only: agents correct scores, they never remove fixtures.
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if not db.delete_tournament_match(match_id):
        raise HTTPException(status_code=404, detail="Match not found.")
    return {"message": "Match deleted."}


@app.get("/api/admin/tournaments/export-seed")
def admin_export_tournaments_seed(x_admin_token: str = Header(default="")):
    """Save this JSON as backend/tournaments_seed.json and commit it so
    tournaments survive Render cold starts. Admin-only."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {"tournaments": db.load_tournaments(), "matches": db.load_tournament_matches(), "highlights": db.load_highlights()}


@app.post("/api/admin/restore")
async def admin_restore_backup(request: Request, x_admin_token: str = Header(default="")):
    """
    Restore a backup file made by the admin page's "Download backup" button
    (agents, manual results, team/player stats, tournaments + their matches).
    The backup is treated as the latest truth, so tournament matches in it
    replace what is currently stored. Agents that already exist are kept as is.
    Admin-only. Use after moving to a new database, or to recover data.
    """
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    raw = await request.body()
    if len(raw) > 25_000_000:
        raise HTTPException(status_code=413, detail="Backup file is too large.")
    try:
        data = json.loads(raw)
    except ValueError:
        raise HTTPException(status_code=400, detail="That file is not valid JSON.")
    if not isinstance(data, dict):
        raise HTTPException(status_code=400, detail="That does not look like a KHU backup file.")

    report = {}
    errors = []

    def run(name, items, fn):
        n = 0
        for it in (items if isinstance(items, list) else []):
            try:
                fn(it)
                n += 1
            except Exception as e:  # keep going; report what could not be restored
                errors.append(f"{name}: {type(e).__name__}")
        report[name] = n

    try:
        report["agents"] = db.import_agents_raw(data.get("agents") or []) if isinstance(data.get("agents"), list) else 0
    except Exception as e:
        errors.append(f"agents: {type(e).__name__}")
    run("results", data.get("results"), db.save_manual_result)
    run("team_stats", data.get("stats"), lambda s: db.save_team_stats(
        s["league_short"], s["team_name"], {k: v for k, v in s.items() if k not in ("league_short", "team_name", "stat_key")}))
    def _restore_correction(c):
        cleaned = clean_correction(c)   # a damaged or edited backup must not store something that breaks refreshes
        if cleaned is None:
            raise ValueError("invalid correction")
        db.save_match_correction(
            _correction_key(cleaned["league_short"], cleaned["home_team"], cleaned["away_team"], cleaned["date"]), cleaned)
    run("match_corrections", data.get("match_corrections"), _restore_correction)
    def _restore_fixture(f):
        rec = _build_admin_fixture(f.get("league_short", ""), f.get("home_team", ""), f.get("away_team", ""),
                                   f.get("home_team_url", ""), f.get("away_team_url", ""), f.get("date", ""),
                                   f.get("venue", ""), f.get("added_by", "Admin"))
        db.save_pdf_fixtures([rec], source_file=db.ADMIN_FIXTURE_SOURCE)
    run("added_fixtures", data.get("added_fixtures"), _restore_fixture)
    run("derived_leagues", [x for x in (data.get("derived_leagues") or []) if isinstance(x, str) and x.upper() in LEAGUES_BY_SHORT],
        lambda x: db.set_derived_league(x.upper(), True))
    run("player_stats", data.get("players"), lambda p: db.save_player_stats(
        p["league_short"], p["team_name"], p["player_name"],
        {k: v for k, v in p.items() if k not in ("league_short", "team_name", "player_name", "stat_key")}))
    db.init_tournament_tables()
    run("tournaments", data.get("tournaments"), db.save_tournament)
    run("tournament_matches", data.get("matches"), db.save_tournament_match)
    def _restore_highlight(h):
        vid = youtube_id_from(str(h.get("youtube_id") or ""))
        if not vid or not isinstance(h.get("match_id"), str) or not isinstance(h.get("tournament_id"), str):
            raise ValueError("invalid highlight")
        db.save_highlight({"match_id": h["match_id"][:80], "tournament_id": h["tournament_id"][:80], "youtube_id": vid,
                           "credit": _clean_credit(h.get("credit")), "added_by": str(h.get("added_by") or "")[:60]})
    run("highlights", data.get("highlights"), _restore_highlight)
    try:
        report["match_archive"] = db.import_match_archive(data.get("match_archive") or []) if isinstance(data.get("match_archive"), list) else 0
        report["match_statuses"] = db.import_match_statuses(data.get("match_statuses")) if isinstance(data.get("match_statuses"), dict) else 0
        _status_changed()
    except Exception as e:
        errors.append(f"archive/statuses: {type(e).__name__}")
    try:
        report.update(_insights.import_all(data))
        report.update(_shop.import_all(data.get("shop")))
    except Exception as e:
        errors.append(f"analytics/sponsors: {type(e).__name__}")
    try:
        report["player_profiles"] = _pp.import_all(data.get("player_profiles"))
        report["player_lists"] = _plists.restore(db, data.get("player_lists"))
        report["match_sheets"] = _sheets.restore(db, data.get("match_sheets"))
        report["fantasy_players"] = _fantasy.restore(db, data.get("fantasy"))
        for pid in data.get("players_removed") or []:
            if re.fullmatch(r"[0-9a-f]{12}", str(pid)):
                _plists.set_hidden(db, pid, True)
    except Exception as e:
        errors.append(f"player_profiles: {type(e).__name__}")
    run("roundups", data.get("roundups"), db.restore_roundup)
    # Frozen seasons are append-only: existing labels are never overwritten.
    run("seasons", data.get("seasons"), lambda sn: db.save_season_snapshot(
        str(sn["label"])[:40], str(sn.get("title") or sn["label"])[:120], sn["data"], str(sn.get("source", ""))[:200]))
    _season_index["at"] = 0
    logger.info(f"Backup restored: {report}; {len(errors)} item(s) skipped")
    return {"message": "Backup restored.", "restored": report, "skipped": errors[:20]}


class MatchStatusPayload(BaseModel):
    match_key: str = Field(max_length=200)
    status: str = Field(max_length=20)
    reason: str = Field(default="", max_length=200)
    new_date: str = Field(default="", max_length=30)
    minute: Optional[int] = Field(default=None, ge=0, le=130)
    home_score: Optional[int] = Field(default=None, ge=0, le=99)
    away_score: Optional[int] = Field(default=None, ge=0, le=99)
    note: str = Field(default="", max_length=300)


@app.get("/api/admin/matches/search")
def admin_search_matches(request: Request, league: str = "", team: str = "", date_from: str = "", date_to: str = "",
                         limit: int = 30, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """Find a match (and its match_key) to attach a status to. Admin or agent."""
    _authorize_writer(x_admin_token, x_agent_token)
    _rate_limit(request, "match-search", 60, 60)
    r = db.query_match_archive(league[:10], team[:60], date_from[:10], date_to[:10], "", max(1, min(limit, 100)), 0)
    sts = _statuses()
    for m in r["matches"]:
        if m["match_key"] in sts:
            m["status_info"] = sts[m["match_key"]]
    return r


@app.post("/api/admin/matches/status")
def admin_set_match_status(payload: MatchStatusPayload, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    """Tell fans what happened to a match: postponed, rescheduled (needs new_date),
    suspended, abandoned (minute + score at the stop), cancelled, or awarded.
    This is a notice only — it never changes the table. Enter a real score the
    usual way if the result stands or is awarded. Admin or agent."""
    who = _authorize_writer(x_admin_token, x_agent_token)
    if payload.status not in db.MATCH_STATUSES:
        raise HTTPException(status_code=422, detail=f"Status must be one of: {', '.join(db.MATCH_STATUSES)}.")
    if not db.get_archived_match(payload.match_key):
        raise HTTPException(status_code=404, detail="Unknown match. Find it with the match search first.")
    new_date = payload.new_date.strip()
    if payload.status == "rescheduled":
        if not new_date or _parse_match_date(new_date) == datetime.min:
            raise HTTPException(status_code=422, detail="A rescheduled match needs a valid new date, e.g. 2026-11-08 15:00.")
    else:
        new_date = new_date if _parse_match_date(new_date) != datetime.min else ""
    db.set_match_status(payload.match_key, payload.status, payload.reason.strip(), new_date, payload.minute,
                        payload.home_score, payload.away_score, payload.note.strip(), who)
    _status_changed()
    logger.info(f"Match status set by {who}: {payload.match_key} -> {payload.status}")
    return {"message": f"Marked as {payload.status}.", "match_key": payload.match_key}


@app.get("/api/admin/matches/export")
def admin_export_match_history(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {"match_archive": db.load_match_archive(), "match_statuses": db.load_match_statuses(),
            **__import__("insights").export_all()}


@app.delete("/api/admin/matches/status")
def admin_clear_match_status(match_key: str, x_admin_token: str = Header(default=""), x_agent_token: str = Header(default="")):
    who = _authorize_writer(x_admin_token, x_agent_token)
    if not db.clear_match_status(match_key[:200], who):
        raise HTTPException(status_code=404, detail="That match has no status notice.")
    _status_changed()
    return {"message": "Status notice removed."}


@app.get("/api/match-notices")
def match_notices():
    """Public: recent status notices (postponed, abandoned, ...) for a banner."""
    out, scored = [], {_match_key(r): r for r in (cache.get("fixtures_results") or {}).get("results") or []}
    for key, info in _statuses().items():
        if not _recent(info.get("updated_at"), 45):
            continue
        m = db.get_archived_match(key)
        moved = m and info["status"] == "rescheduled" and _match_key({**m, "date": info.get("new_date") or ""}) in scored
        if m and not moved and not _played_since(scored.get(key, m), info):
            out.append({**m, "match_key": key, "status_info": info})
    out.sort(key=lambda m: m["status_info"].get("updated_at", ""), reverse=True)
    return {"notices": out[:30]}


@functools.lru_cache(maxsize=2000)
def _table_name(name: str, short: str, clubs: tuple) -> str:
    """A club as its league's table names it, however KHU's calendar spells it."""
    name = _correct_pdf_team_name(name, short)
    return name if name in clubs else next((c for c in clubs if _th_same_team(c, name)), name)


_due_kept: dict = {}  # {league, "" for all: (when it was read, its games)}
_due_lock = threading.Lock()
DUE_SECONDS = 60


def _due_games(league: str, today: str) -> list:
    """This season's games before today that were never played, read once a minute: it is a whole season's list, and the
    database counts what it sends."""
    league = league.upper()
    if league and league not in LEAGUES_BY_SHORT and league != _po.SHORT:
        return []
    with _due_lock:
        at, games = _due_kept.get(league, (0, []))
        if time.time() - at > DUE_SECONDS:
            games = db.query_match_archive(league, "", "", "", {lg["short"]: lg["year"] for lg in LEAGUES.values()}, 2000, 0, "fixtures", today)["matches"]
            _due_kept[league] = (time.time(), games)
        return games


def _without_score(league: str, team: str, date_from: str, date_to: str, limit: int, offset: int, today: str) -> dict:
    """This season's games that were due and have no score, newest first.

    The archive also keeps the days KHU's calendar gave for a game before it was moved, some under another spelling of a
    club. So a game counts as played once these two clubs have a result with the same home side, or two results in all;
    and of several days for one game only the last is shown."""
    due = _due_games(league, today)
    clubs = {b.get("short"): tuple(r.get("team") or "" for r in b.get("standings") or []) for b in cache["standings"].values()}

    def pair(m):
        short = m.get("league_short") or ""
        return short, *(_table_name(m.get(f"{side}_team") or "", short, clubs.get(short, ())) for side in ("home", "away"))

    played = collections.Counter(pair(m) for m in (cache.get("fixtures_results") or {}).get("results") or [] if m.get("home_score") is not None)
    out, seen = [], set()
    for m in due:  # the newest first
        short, home, away = p = pair(m)
        if p not in seen and not played[p] and played[(short, away, home)] < 2:
            seen.add(p)
            out.append({**m, "home_team": home, "away_team": away})
    like = team.lower()
    out = [m for m in out if like in f"{m['home_team']}|{m['away_team']}".lower() and (not date_from or match_calendar_date_key(m["date"]) >= date_from)
           and (not date_to or match_calendar_date_key(m["date"]) <= date_to)]
    return {"total": len(out), "matches": out[offset:offset + limit]}


@app.get("/api/matches/history")
def match_history(request: Request, league: str = "", team: str = "", season: str = "", date_from: str = "",
                  date_to: str = "", limit: int = 50, offset: int = 0, kind: str = ""):
    """Permanent record, newest first. kind=results -> only played matches (with a score);
    kind=fixtures -> only matches that were never played and whose date has passed;
    empty -> everything. season: a year, or "now" for the one each league shows."""
    if kind not in ("", "results", "fixtures"):
        raise HTTPException(status_code=422, detail="kind must be results or fixtures.")
    _rate_limit(request, "history", 60, 60)
    if season and not re.fullmatch(r"\d{4}|now", season):
        raise HTTPException(status_code=422, detail="Season must be a year, e.g. 2026.")
    today = datetime.now(timezone(timedelta(hours=3))).strftime("%Y-%m-%d")
    if kind == "fixtures" and season == "now":
        r = _without_score(league[:10], team[:60], date_from[:10], date_to[:10], max(1, min(limit, 100)), max(0, min(offset, 100000)), today)
    else:
        r = db.query_match_archive(league[:10], team[:60], date_from[:10], date_to[:10],
                                   {lg["short"]: lg["year"] for lg in LEAGUES.values()} if season == "now" else season,
                                   max(1, min(limit, 100)), max(0, min(offset, 100000)), kind, today)
    r["matches"] = [_with_sheet(m) if m.get("home_score") is not None else m for m in r["matches"]]
    for m in r["matches"]:
        for side in ("home", "away"):
            m[f"{side}_logo_url"] = m.get(f"{side}_logo_url") or _badge_of(m.get(f"{side}_team", ""), m.get("league_short", ""))
    sts = _statuses()
    for m in r["matches"]:
        if m["match_key"] in sts and not _played_since(m, sts[m["match_key"]]):
            m["status_info"] = sts[m["match_key"]]
    r["seasons"] = db.archive_seasons()
    return r


# ── Team history (every season) and head-to-head (team_history.py) ───────────
import club_records as _crec
import match_plan as _mplan
import search_list as _slist
import match_sheets as _sheets
import past_data as _pdata
import player_lists as _plists
import season_stats as _sstats
import team_history as _th


def _th_aliases(name: str) -> set:
    """Other names of the same club: KHU's own spellings, and an earlier name (Telkom Orange became Blazers)."""
    n = _normalize_team_name(name)
    return set(_alias_group_for(n)).union(*(g for g in _pdata.former_names() if n in g))


def _th_same_team(a: str, b: str) -> bool:
    na, nb = _normalize_team_name(a), _normalize_team_name(b)
    return na == nb or nb in _th_aliases(a) or _same_team_other_spelling(a, b)


def _th_live_rows() -> list:
    """This season's played matches from the cache (the archive copy can be a few minutes behind)."""
    out = []
    for m in (cache.get("fixtures_results") or {}).get("results", []) or []:
        k = _match_key(m)
        r = _th._row(k, _season_of(m), m.get("league_short", ""), k.rsplit("|", 1)[1], m)
        if r:
            out.append(r)
    return out


def _title_won(short: str) -> dict:
    """{club, points, badge} of the club that has won the season a league is playing, once nobody can catch it; else None."""
    table = next((b.get("standings") for b in cache["standings"].values() if b.get("short") == short), None) or []
    fr, listed = cache.get("fixtures_results") or {}, collections.Counter()
    for m in (m for bucket in ("fixtures", "results", "live") for m in fr.get(bucket) or []):
        if m.get("league_short") == short and m.get("source") not in ("pdf", "manual"):
            listed.update((m.get("home_team"), m.get("away_team")))
    won = _crec.champion([r for r in table if not r.get("is_placeholder")], max(listed.values(), default=0))
    return {"club": won["team"], "points": won["points"], "badge": won.get("team_logo_url") or _pdata.badge(won["team"])} if won else None


def _with_places(block: dict) -> dict:
    """A league's table with what its places lead to (`zones`; not before the first game: all on 0 means nothing yet) and
    its champion once the title is decided."""
    short, rows = block.get("short") or "", block.get("standings") or []
    return {**block, "zones": _crec.zones(short, len(rows)) if _started(rows) else [], "champion": _title_won(short)}


def _titles_now() -> list:
    """The titles already won in the season being played, in the form of past_data.index()."""
    now = {}
    for lg in LEAGUES.values():
        won = _title_won(lg["short"])
        if won:
            s = now.setdefault(lg["year"], {"label": lg["year"], "title": f"{lg['year']} season", "note": "", "leagues": []})
            s["leagues"].append({"short": lg["short"], "name": lg["name"], "gender": lg["gender"], "tier": lg.get("tier", 1),
                                 "table": False, "results": 0, "won": {**won, "by": "", "url": "", "now": ""}})
    playoffs = _playoff_title(_playoff_season(), (cache.get("fixtures_results") or {}).get("results") or [])
    if playoffs:
        year = _playoff_season()
        now.setdefault(year, {"label": year, "title": f"{year} season", "note": "", "leagues": []})["leagues"].append(playoffs)
    return [now[y] for y in sorted(now, reverse=True)]


def _playoff_title(season: str, results: list) -> dict:
    """The play-offs of a season with their winner, in the form of past_data.index(), once the final is over; else None."""
    final = next((r for r in results if r.get("league_short") == _po.SHORT and r.get("playoff") == "FINAL" and _season_of(r) == season), {})
    side, meta = _po.winner(final), _past.league_meta()[_po.SHORT]
    return {"short": _po.SHORT, "name": meta["name"], "gender": meta["gender"], "tier": meta["tier"], "table": False, "results": 0, "won": {
        "club": final[f"{side}_team"], "points": "", "badge": final.get(f"{side}_logo_url") or _pdata.badge(final[f"{side}_team"]), "by": "", "url": "", "now": ""}} if side else None


def _th_gender(league: str) -> str:
    """League short code or key -> 'men' / 'women' / '' (unknown)."""
    lg = (league or "").strip()
    blk = cache["standings"].get(lg) or next((b for b in cache["standings"].values()
                                              if (b.get("short") or "").upper() == lg.upper()), None)
    if blk and blk.get("gender") in ("men", "women"):
        return blk["gender"]
    return _th.league_gender(lg)


def _th_refresh_job():
    _th.refresh(db.load_played_archive, db.count_played_archive)


def _player_lists_job():
    """Read this season's player lists from KHU again, once a day (player_lists.py)."""
    import scraper as _sc
    try:
        photos = []
        done = _plists.refresh(db, LEAGUES.values(), _sc.fetch_page, polite_delay, photos)
        _season_index["at"] = 0
        logger.info(f"Player lists: {done}; new photos: {_new_photos(photos)} of {len(photos)}")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Player lists could not be read: {type(e).__name__}: {e}")


def _new_photos(photos: list) -> int:
    """Save KHU's photo of every player who has none here (player_lists.refresh: photos). The list shows a small copy;
    the whole picture is tried first. What cannot be read is tried again the next night."""
    seen, saved = _plists.photos_seen(db), 0
    for short, club, name, jersey, url in photos:
        if url in seen:
            continue
        rec, _ = _find_player(_pp.player_id(short, club, name))
        if rec and not rec["has_photo"]:
            try:
                polite_delay()
                raw = _fetch_khu_photo(re.sub(r"-\d+x\d+(\.\w+)$", r"\1", url)) or _fetch_khu_photo(url)
            except Exception as e:  # noqa: BLE001 - one photo must not stop the others
                logger.warning(f"Photo of {name}: {type(e).__name__}")
                continue
            if not raw:
                continue
            saved += _pp.add_from_source(short, club, name, jersey, raw) != "unchanged"
        _plists.photo_seen(db, url)
    return saved


def _match_sheets_job():
    """Look for goal scorers and cards on KHU's pages of this season's finished games (match_sheets.py)."""
    import scraper as _sc
    if not db.should_attempt_scrape(cooldown_seconds=300):
        return  # KHU's site is not answering
    fr = cache.get("fixtures_results") or {}
    try:
        done = _sheets.refresh(db, [{**m, "played": _parse_match_date(m.get("date", ""))} for m in fr.get("results") or []],
                               _sc.fetch_page, polite_delay)
        if done["new"]:
            add_match_sheets(cache["fixtures_results"])
            _scorer_alerts()
        if done["read"] or done["failed"]:
            logger.info(f"Match sheets: {done}")
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Match sheets could not be read: {type(e).__name__}: {e}")


# ── The next season (league_seasons.py) ──────────────────────────────────────
_TABLE_KEYS = ("position", "team", "team_url", "team_logo_url", "played", "won", "drawn", "lost", "goals_for", "goals_against", "goal_diff", "points")


def _games_left(short: str) -> int:
    """How many games with a date a league still has to play in the season it shows."""
    today, fr = datetime.now(_seo.EAT).strftime("%Y-%m-%d"), cache.get("fixtures_results") or {}
    return sum(1 for bucket in ("fixtures", "live") for m in fr.get(bucket) or []
               if (m.get("league_short") or "").upper() == short and match_calendar_date_key(m.get("date", "")) >= today)


def _change_season(key: str, season: dict) -> bool:
    """Make a league show another season, inside _refresh_lock. Its games leave the live lists (the archive has them;
    the next refresh brings the other season's), and what was entered by hand goes or comes back with its season.
    Nothing changes, and the answer is False, when KHU's page has no table to show."""
    league = LEAGUES[key]
    table = scrape_standings(key, season)
    if table.get("error") or not table.get("standings"):
        return False
    archive_current_matches()
    db.set_aside(league["short"], league["year"])
    db.set_aside(league["short"], season["year"], back=True)
    _lseasons.show(key, season, LEAGUES_BY_SHORT[league["short"]])
    _khu_games.pop(key, None)
    fr = dict(cache.get("fixtures_results") or {})
    for bucket in ("fixtures", "results", "live"):
        fr[bucket] = [m for m in fr.get(bucket) or [] if (m.get("league_short") or "").upper() != league["short"]]
        fr[f"total_{bucket}"] = len(fr[bucket])
    cache["fixtures_results"] = fr
    db.save_fixtures_results(fr, keep_timestamp=True)
    refresh_standings_for(key, table)
    _season_index["at"] = 0
    return True


def _start_season(key: str, season: dict) -> str:
    """Go on to KHU's next season of a league (season: league_seasons.look). The table of the old one is saved with the
    past seasons. Returns "", or why it cannot be done yet."""
    league, today = LEAGUES[key], datetime.now(_seo.EAT).date().isoformat()
    with _refresh_lock:
        old, left = _lseasons.of(league), _games_left(league["short"])
        rows = [{k: r.get(k, "") for k in _TABLE_KEYS} for r in (cache["standings"].get(key) or {}).get("standings") or [] if not r.get("is_placeholder")]
        if not _change_season(key, {**season, "since": season.get("first") or today, "before": old["year"]}):
            return "KHU has no table for it yet"
        if _started(rows):
            db.add_imported_league(old["year"], f"{old['year']} season", {
                "league": league["name"], "short": league["short"], "gender": league["gender"], "tier": league.get("tier", 1), "zone": league.get("zone"),
                "sid": int(old["sid"]), "standings": rows, "table_from": "khu", "final": not left, "source": "khu-live",
                "imported_at": datetime.now().isoformat(), **({"as_of": today} if left else {})}, "khu-live")
        _lseasons.save(db, key, {"now": {**_lseasons.of(league), "name": season.get("name", "")}, "old": old, "found": None, "skip": []})
    logger.info(f"{league['short']} goes on to the {league['year']} season (KHU season {league['sid']})")
    return ""


def _season_back(key: str) -> str:
    """The admin takes a league back to the season before; the newer one does not start by itself again. Returns "", or
    why it cannot be done."""
    state, gone = _lseasons.load(db)[key], int(LEAGUES[key]["sid"])
    if not state["now"] or not state["old"]:
        return "there is no season before this one to go back to"
    with _refresh_lock:
        if not _change_season(key, state["old"]):
            return "KHU's page of the season before does not answer; try again in a minute"
        base = int(state["old"]["sid"]) <= int(_lseasons.BASE[key]["sid"])
        _lseasons.save(db, key, {"now": None if base else state["old"], "old": None, "found": None, "skip": [*state["skip"], gone]})
    return ""


def _season_job():
    """Look at KHU's list of seasons and start those whose time has come."""
    fr = cache.get("fixtures_results") or {}
    if not db.should_attempt_scrape(cooldown_seconds=300) or not (fr.get("fixtures") or fr.get("results")):
        return  # KHU's site is not answering, or we do not know yet what is left to play
    try:
        feed, states = _lseasons.read_feed(), _lseasons.load(db)
    except Exception as e:  # noqa: BLE001 - the app goes on with the seasons it shows
        logger.warning(f"KHU's list of seasons could not be read: {type(e).__name__}: {e}")
        return
    today = datetime.now(_seo.EAT).date()
    logger.info(f"KHU's list of seasons: {len(feed)} of our leagues, the newest {feed[0]['name'] if feed else '-'}")
    for key, league in LEAGUES.items():
        state = states[key]
        found = _lseasons.newer([*feed, *([state["found"]] if state["found"] else [])], league, state["skip"])
        if not found:
            continue
        try:
            polite_delay()
            found = _lseasons.look(found, scrape_league_calendar(key, found["url"]).get("matches") or [], today)
            waits = _lseasons.waits_for(found, _games_left(league["short"]), today) or _start_season(key, found)
            if waits and {**found, "waits": waits} != state["found"]:
                _lseasons.save(db, key, {**state, "found": {**found, "waits": waits}})
                logger.info(f"{league['short']}: KHU has a {found['year']} season; it waits: {waits}")
        except Exception as e:  # noqa: BLE001 - one league must not stop the others
            logger.warning(f"{league['short']}: the {found['year']} season could not be read: {type(e).__name__}: {e}")


@app.get("/api/admin/league-seasons")
def admin_league_seasons(x_admin_token: str = Header(default="")):
    """The season each league shows, and a newer one of KHU's that waits to start."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    states = _lseasons.load(db)
    return {"leagues": [{"key": key, "name": lg["name"], "short": lg["short"], "year": lg["year"], "sid": lg["sid"], "since": lg.get("since", ""),
                         "found": states[key]["found"], "back_to": (states[key]["old"] or {}).get("year", "") if states[key]["now"] else ""}
                        for key, lg in LEAGUES.items()]}


@app.post("/api/admin/league-seasons/{key}/{action}")
def admin_change_league_season(key: str, action: str, x_admin_token: str = Header(default="")):
    """action: start (the season that waits, now) or back (to the season before)."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if key not in LEAGUES or action not in ("start", "back"):
        raise HTTPException(status_code=404, detail="Unknown league or action.")
    name = LEAGUES[key]["name"]
    found = _lseasons.load(db)[key]["found"]
    if action == "start" and not found:
        raise HTTPException(status_code=409, detail=f"KHU has no newer season of {name}.")
    problem = _start_season(key, found) if action == "start" else _season_back(key)
    if problem:
        raise HTTPException(status_code=409, detail=f"Not changed: {problem}.")
    return {"message": f"{name} shows the {LEAGUES[key]['year']} season now. Its games follow with the next refresh, within 15 minutes."}


scheduler.add_job(_season_job, "interval", hours=6, id="league_seasons", replace_existing=True, max_instances=1,
                  coalesce=True, next_run_time=datetime.now() + timedelta(minutes=12))
scheduler.add_job(_match_sheets_job, "interval", minutes=15, id="match_sheets", replace_existing=True, max_instances=1,
                  coalesce=True, next_run_time=datetime.now() + timedelta(minutes=8))
scheduler.add_job(_player_lists_job, "cron", hour=1, minute=25, id="player_lists", replace_existing=True, max_instances=1,
                  coalesce=True, misfire_grace_time=3600)
scheduler.add_job(_th_refresh_job, "interval", minutes=10, id="team_history", replace_existing=True,
                  max_instances=1, coalesce=True, next_run_time=datetime.now() + timedelta(seconds=30))


@app.get("/api/teams/history")
def team_history(request: Request, name: str = "", league: str = ""):
    """Every played match of a team in every season we hold, newest season first, with the record per season."""
    _rate_limit(request, "history", 60, 60)
    name = re.sub(r"[\x00-\x1f]", "", name or "").strip()[:80]
    if len(name) < 2:
        raise HTTPException(status_code=422, detail="Give a team name.")
    gender = _th_gender(league[:20])
    out = _th.team_history(db.load_played_archive, name, gender, _th_same_team, extra=_th_live_rows(), aliases=_th_aliases(name))
    return {**out, **_club_records(name, gender, out["seasons"])}


def _club_records(name: str, gender: str, seasons: list) -> dict:
    """{titles, best_finish, records} of a club (club_records.py), and its medals in Africa. seasons: those of team_history."""
    mine = lambda club, of: (not gender or not of or gender == of) and (club.strip().lower() == name.lower() or _th_same_team(name, club))
    places, listed = [], collections.Counter()  # its row in every table we have, and how many games those say it played
    for season, short, league, tier, of, rows, final in _saved_tables():
        for i, r in enumerate(rows, 1):
            if mine(r.get("team", ""), of):
                listed[season] += int(r.get("played") or 0)
                if final:
                    places.append((season, league, tier, i))
    held = {s["season"]: s["played"] for s in seasons}
    games = [{**g, "season": s["season"], "opponent_logo_url": _badge_of(g["opponent"], g["league_short"])} for s in seasons for g in s["matches"]]
    return {"titles": _crec.titles([*_titles_now(), *_all_seasons()], mine), "best_finish": _crec.best_finish(places), "africa": africa_clubs.of_club(mine),
            "records": _crec.records(games, {s for s, n in listed.items() if n and held.get(s, 0) >= n},
                                     {g["season"] for g in games if g["season"] == _year_of(g["league_short"])})}


def _saved_tables() -> list:
    """[(season, league code, name, tier, gender, rows, final)] of every league table we have, this season's too. A table
    of groups is left out of the places (final False): a place in a group is no place in the league."""
    _all_seasons()  # brings _season_index up to date
    out = []
    for snap in _season_index["saved"]:
        for lg in (snap.get("data") or {}).get("leagues") or []:
            if _is_over(lg.get("short"), snap["label"]):
                m, found = _past.league_meta().get(lg.get("short"), {}), _pdata.tables(lg)
                out += [(snap["label"], lg.get("short"), lg.get("league") or m.get("name", ""), lg.get("tier") or m.get("tier", 1), lg.get("gender") or m.get("gender", ""),
                         rows, lg.get("final", True) and len(found) == 1) for _, rows in found]
    for key, block in cache["standings"].items():
        lg = LEAGUES.get(key)
        if lg:
            out.append((lg["year"], lg["short"], lg["name"], lg.get("tier", 1), lg["gender"], block.get("standings") or [], False))
    return out


@app.get("/api/on-this-day")
def on_this_day(day: str = ""):
    """Games played on this day of the year (Kenya time) in earlier years, the biggest first: the highest league, then the
    widest result. day: "MM-DD" for another day."""
    today = datetime.now(_seo.EAT).date()
    if day and not re.fullmatch(r"(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01])", day):
        raise HTTPException(status_code=422, detail="day must be MM-DD, e.g. 05-23.")
    tier = lambda g: (_past.league_meta().get(g["league_short"]) or {}).get("tier", 9)
    games = sorted(_th.on_day(db.load_played_archive, day or f"{today:%m-%d}", str(today.year)),
                   key=lambda g: (tier(g), -abs(g["home_score"] - g["away_score"]), -g["home_score"] - g["away_score"], g["date"]))
    return {"day": day or f"{today:%m-%d}", "total": len(games), "games": [{
        **{k: g[k] for k in ("season", "league_short", "date", "home_team", "away_team", "home_score", "away_score", "match_url")},
        "league": g["league"] or (_past.league_meta().get(g["league_short"]) or {}).get("name", ""), "score_note": g["note"],
        "home_logo_url": _badge_of(g["home_team"], g["league_short"]), "away_logo_url": _badge_of(g["away_team"], g["league_short"])} for g in games[:12]]}


@app.get("/api/matches/h2h")
def head_to_head(request: Request, a: str = "", b: str = "", league: str = "", before: str = ""):
    """Past meetings of two teams (newest first), with wins, draws and goals counted from team a's side.
    before=YYYY-MM-DD keeps only meetings before that day (e.g. before the match being looked at)."""
    _rate_limit(request, "history", 60, 60)
    a = re.sub(r"[\x00-\x1f]", "", a or "").strip()[:80]
    b = re.sub(r"[\x00-\x1f]", "", b or "").strip()[:80]
    if len(a) < 2 or len(b) < 2:
        raise HTTPException(status_code=422, detail="Give both team names.")
    if before and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", before):
        raise HTTPException(status_code=422, detail="before must be a date like 2026-12-19.")
    return _th.head_to_head(db.load_played_archive, a, b, _th_gender(league[:20]), _th_same_team,
                            before=before, extra=_th_live_rows(), aliases=_th_aliases(a))


@app.get("/api/stats")
def league_stats(request: Request, league: str = "", season: str = ""):
    """What one league's results add up to in a season (this one by default): goals and cards by player, the clubs'
    attack, defence, clean sheets and unbeaten runs, and the games that stand out."""
    _rate_limit(request, "stats", 60, 60)
    short = league.strip().upper()[:10]
    this = _year_of(short)
    season = season or this
    if not re.fullmatch(r"\d{4}", season):
        raise HTTPException(status_code=422, detail="Season must be a year, e.g. 2026.")
    if season == this:
        games = [g for g in _th_live_rows() if g["league_short"] == short]
        people, whole = _season_people(short), 0
        table = next((b.get("standings") for b in cache["standings"].values() if b.get("short") == short), None) or []
    else:
        games = [_with_sheet(g) for g in _th.games(db.load_played_archive) if g["season"] == season and g["league_short"] == short]
        people = [{"player_id": "", **p} for p in _sstats.tally(games)]
        saved = [lg for lg in ((db.get_season_snapshot(season) or {}).get("data") or {}).get("leagues") or [] if lg.get("short") == short]
        table, whole = [row for lg in saved for _, rows in _pdata.tables(lg) for row in rows], sum(lg.get("games") or 0 for lg in saved)
    if not games and not _started(table):
        raise HTTPException(status_code=404, detail="Nothing on record for this league and season.")

    club = functools.lru_cache(maxsize=None)(lambda name: {
        "team_logo_url": next((r.get("team_logo_url") for r in table if r.get("team") == name), "") or _badge_of(name, short),
        "team_url": next((r.get("team_url") for r in table if r.get("team") == name), "") or _pdata.page(name)})
    teams = _sstats.team_figures(games, table, whole)
    for key in ("attack", "defence", "clean_sheets", "unbeaten", "home", "away"):
        teams[key] = [{**r, **club(r["team"])} for r in teams[key]]
    figures = _sstats.game_figures(games)
    for key in ("biggest_wins", "most_goals"):
        figures[key] = [{**{k: g[k] for k in ("date", "home_team", "away_team", "home_score", "away_score", "match_url")},
                         "home_logo_url": club(g["home_team"])["team_logo_url"], "away_logo_url": club(g["away_team"])["team_logo_url"]}
                        for g in figures[key]]
    line = lambda p: {**{k: p.get(k) or 0 for k in ("goals", "green_cards", "yellow_cards", "red_cards")},
                      **{k: p[k] for k in ("player_id", "player_name", "team_name")}, "team_logo_url": club(p["team_name"])["team_logo_url"]}
    return {"season": season, "league_short": short, "teams": teams, "games": figures, "named": _sstats.named(games),
            "scorers": [line(p) for p in _sstats.by_goals(people)], "cards": [line(p) for p in _sstats.by_cards(people)]}


# ══════════════════════════════════════════════════════
# ANALYTICS, SPONSOR SLOT, SEASON HISTORY
# ══════════════════════════════════════════════════════
import insights as _insights


class HitPayload(BaseModel):
    view: str = Field(max_length=20)


def _tracking_refused(request: Request) -> bool:
    """Respect Do Not Track and Global Privacy Control."""
    return request.headers.get("dnt") == "1" or request.headers.get("sec-gpc") == "1"


@app.post("/api/analytics/hit", status_code=204)
def analytics_hit(payload: HitPayload, request: Request, background: BackgroundTasks):
    """Count one screen view. No cookies, no stored IP (see insights.py)."""
    _rate_limit(request, "analytics", 120, 60)
    if _tracking_refused(request) or payload.view not in _insights.VIEWS:
        return Response(status_code=204)
    background.add_task(_insights.record_hit, payload.view, _client_ip(request), request.headers.get("user-agent", ""))
    return Response(status_code=204)


@app.post("/api/analytics/install", status_code=204)
def analytics_install(request: Request, background: BackgroundTasks):
    _rate_limit(request, "analytics-install", 10, 600)
    if not _tracking_refused(request):
        background.add_task(_insights.record_event, "installs")
    return Response(status_code=204)


@app.get("/api/admin/analytics/summary")
def admin_analytics_summary(days: int = 30, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    out = _insights.summary(days)
    try:
        out["push_subscribers"] = push.count_subscriptions()
    except Exception:  # noqa: BLE001
        out["push_subscribers"] = None
    return out


class SponsorPayload(BaseModel):
    id: Optional[str] = Field(default=None, max_length=20)
    name: str = Field(max_length=80)
    tagline: str = Field(default="", max_length=120)
    link_url: str = Field(max_length=300)
    logo_data_url: str = Field(default="", max_length=620_000)
    active: bool = True
    start_date: str = Field(default="", max_length=10)
    end_date: str = Field(default="", max_length=10)


@app.get("/api/admin/sponsors")
def admin_list_sponsors(days: int = 30, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    stats = _insights.summary(days)["sponsor_stats"]
    sponsors = _insights.list_sponsors(admin=True)
    for sp in sponsors:
        st = stats.get(sp["id"], {"impressions": 0, "clicks": 0})
        sp["impressions"], sp["clicks"] = st["impressions"], st["clicks"]
        sp["click_rate"] = round(100.0 * st["clicks"] / st["impressions"], 2) if st["impressions"] else 0.0
    return {"sponsors": sponsors, "days": days}


@app.post("/api/admin/sponsors")
def admin_save_sponsor(payload: SponsorPayload, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    try:
        sid = _insights.save_sponsor(payload.id, payload.name, payload.tagline, payload.link_url,
                                     payload.logo_data_url, payload.active, payload.start_date, payload.end_date)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    return {"message": "Sponsor saved.", "id": sid}


@app.delete("/api/admin/sponsors/{sponsor_id}")
def admin_delete_sponsor(sponsor_id: str, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if not _insights.delete_sponsor(sponsor_id[:20]):
        raise HTTPException(status_code=404, detail="Sponsor not found.")
    return {"message": "Sponsor removed."}


@app.get("/api/sponsors/active")
def active_sponsors(response: Response):
    response.headers["Cache-Control"] = "public, max-age=60"
    return {"sponsors": _insights.list_sponsors(admin=False)}


@app.get("/api/sponsors/{sponsor_id}/logo")
def sponsor_logo(sponsor_id: str, request: Request):
    return _image_response(request, "sponsor", sponsor_id[:20], _insights.get_logo)


@app.post("/api/sponsors/{sponsor_id}/{event}", status_code=204)
def sponsor_event(sponsor_id: str, event: str, request: Request, background: BackgroundTasks):
    """Count a sponsor view ('impression') or click. Only for sponsors that are showing now."""
    if event not in ("impression", "click"):
        raise HTTPException(status_code=404, detail="Not found.")
    _rate_limit(request, "sponsor-" + event, 60, 60)
    # Per visitor AND per sponsor over an hour, so nobody can inflate a sponsor's numbers (clicks are what sponsors judge).
    _rate_limit(request, f"sponsor-{event}-{sponsor_id[:20]}", 3 if event == "click" else 40, 3600)
    if _tracking_refused(request) or not _insights.sponsor_is_live(sponsor_id[:20]):
        return Response(status_code=204)
    background.add_task(_insights.record_event, ("sponsor_imp:" if event == "impression" else "sponsor_click:") + sponsor_id[:20])
    return Response(status_code=204)


@app.get("/api/history/honours")
def history_honours():
    """Champions of each saved season. Kept for phones still on an older copy of the app; the app now uses /api/seasons."""
    out = [{"label": s["label"], "title": s["title"],
            "champions": [{"league": lg["name"], "short": lg["short"], "champion": lg["won"]["club"], "points": lg["won"]["points"]}
                          for lg in s["leagues"] if lg["won"]]}
           for s in _all_seasons() if any(lg["table"] or lg["results"] for lg in s["leagues"])]
    return {"seasons": out}


# ══════════════════════════════════════════════════════
# OFF-SITE BACKUPS + SEASON HISTORY
# ══════════════════════════════════════════════════════
import backup as _backup

# 02:00 East Africa Time = 23:00 UTC. Does nothing unless BACKUP_S3_* is set.
def _reconcile_shop_payments():
    """Every minute: settle orders whose M-Pesa result never reached us. Does nothing until M-Pesa is set up."""
    if not _mpesa.configured():
        return
    try:
        res = _shop.reconcile(_mpesa.stk_query)
        if res["paid"] or res["failed"]:
            logger.info("Shop reconcile: %s", res)
    except Exception as e:  # noqa: BLE001
        logger.warning("Shop reconcile failed: %s", type(e).__name__)


scheduler.add_job(_reconcile_shop_payments, "interval", minutes=1, id="shop_reconcile", replace_existing=True, max_instances=1, coalesce=True)
scheduler.add_job(lambda: fih_feed.run_once(db), "interval", seconds=20, id="fih_feed", replace_existing=True, max_instances=1, coalesce=True)
scheduler.add_job(lambda: sheet_feed.run_once(db), "interval", seconds=60, id="sheet_feed", replace_existing=True, max_instances=1, coalesce=True)


_kenya_before = {}  # Kenya's games as they were a minute ago


def _kenya_job():
    """Every minute: Kenya's tournaments from FIH's match system, then the alerts for those who follow Kenya: starting soon,
    live, goals and full time. With no game of Kenya around, the second part costs nothing. Last, one page of the daily look for new
    tournaments, the page of one past game, until all of them have been read once, and every three hours that of an umpire."""
    try:
        tms_feed.run_once(db)
        now = _kenya.alert_data(_kenya_events())
        found = matchday_push.detect_score_events(_kenya_before.get("games"), now) + matchday_push.detect_kickoff_events(now)
        _kenya_before["games"] = now
        matchday_push.send_events(found, lambda m: [_kenya.KENYA])
        tms_new.look(db)
        tms_games.fill(db, _kenya.past_games())
        officials.look(db, tms_games.KENYANS)
    except Exception as e:  # noqa: BLE001: a failed look or alert must never stop the scheduler
        logger.error(f"Kenya's games skipped ({type(e).__name__}: {str(e)[:120]})")


scheduler.add_job(_kenya_job, "interval", seconds=60, id="kenya", replace_existing=True, max_instances=1, coalesce=True)
scheduler.add_job(lambda: rankings.run_once(db), "interval", minutes=10, id="rankings", replace_existing=True, max_instances=1, coalesce=True)
scheduler.add_job(lambda: yt_highlights.run_once(db), "interval", minutes=10, id="yt_highlights", replace_existing=True, max_instances=1, coalesce=True)
scheduler.add_job(lambda: match_centre.run_once(db, live_ids=set(fih_feed.LIVE)), "interval", seconds=30, id="match_centre", replace_existing=True, max_instances=1, coalesce=True)
scheduler.add_job(_backup.run_scheduled_backup, "cron", hour=23, minute=0, id="nightly_backup", replace_existing=True)


def _kickoff_alerts_job():
    """'Starting soon' alerts from the fixtures already in memory (no scraping). A game that was moved counts at its new
    time; one that is postponed or called off is not starting."""
    try:
        coming = [m for m in [*_with_status((cache.get("fixtures_results") or {}).get("fixtures") or []), *(m for m in _playoff_fixtures() if m["match_url"])]
                  if (m.get("status_info") or {}).get("status") in (None, "rescheduled")]
        matchday_push.send_events(matchday_push.detect_kickoff_events({"fixtures": coming}), _followed_as)
    except Exception as e:  # noqa: BLE001 — a failed alert must never crash the scheduler
        logger.error(f"Kick-off alerts skipped ({type(e).__name__})")


scheduler.add_job(_kickoff_alerts_job, "interval", minutes=5, id="kickoff_alerts", replace_existing=True,
                  max_instances=1, coalesce=True)


@app.get("/api/admin/backup/status")
def admin_backup_status(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return _backup.status()


@app.get("/api/admin/backup/download")
def admin_backup_download(request: Request, x_admin_token: str = Header(default="")):
    """Everything there is to restore, in one file: the same as the nightly copy. The admin page used to put it together from
    nine lists and left out the shop, the fixtures added by hand and which tables are worked out from the results."""
    _admin_only(x_admin_token)
    _rate_limit(request, "backup-download", 10, 600)
    return _backup.build_backup()


@app.post("/api/admin/backup/run")
def admin_backup_run(request: Request, x_admin_token: str = Header(default="")):
    """Make an off-site backup right now (also what the nightly job does)."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _rate_limit(request, "backup-run", 5, 600)
    if not _backup.is_configured():
        raise HTTPException(status_code=400, detail="Off-site backup is not set up yet (BACKUP_S3_* variables).")
    _backup.run_scheduled_backup()
    st = _backup.status()
    if not st["ok"]:
        raise HTTPException(status_code=502, detail=st["detail"])
    return st


_SEASON_LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{1,38}$")


class SeasonImportPayload(BaseModel):
    label: str = Field(max_length=40)
    title: str = Field(default="", max_length=120)
    source: str = Field(default="", max_length=200)
    data: dict


def _season_label_or_400(label: str) -> str:
    if not _SEASON_LABEL_RE.fullmatch(label or ""):  # fullmatch: "$" would let a trailing newline through
        raise HTTPException(status_code=400, detail="Season label must be like 2025-26 (letters, numbers, - . _).")
    return label


@app.post("/api/admin/seasons/snapshot")
def admin_snapshot_season(label: str, title: str = "", x_admin_token: str = Header(default="")):
    """Freeze the CURRENT tables, results and tournaments as a finished season.
    Append-only: refuses a label that already exists."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    label = _season_label_or_400(label)
    fr = cache.get("fixtures_results") or {}
    data = {
        "leagues": [
            {"league": blk.get("league", k), "short": blk.get("short", ""), "standings": blk.get("standings", [])}
            for k, blk in cache["standings"].items()
        ],
        "results": fr.get("results", []),
        "tournaments": db.load_tournaments(),
        "tournament_matches": db.load_tournament_matches(),
    }
    if not data["leagues"] and not data["results"]:
        raise HTTPException(status_code=409, detail="No league data is loaded yet — try again after the first refresh.")
    if not db.save_season_snapshot(label, (title or f"Season {label}")[:120], data, "snapshot of live data"):
        raise HTTPException(status_code=409, detail=f"Season {label} is already saved and cannot be overwritten.")
    _season_index["at"] = 0
    return {"message": f"Season {label} saved.", "leagues": len(data["leagues"]), "results": len(data["results"])}


@app.post("/api/admin/seasons/import")
def admin_import_season(payload: SeasonImportPayload, x_admin_token: str = Header(default="")):
    """Add a PAST season from a file (e.g. data supplied by the KHU).
    Shape of data: {"leagues": [{"league","short","standings":[...]}], "results": [...]}"""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    label = _season_label_or_400(payload.label)
    if len(json.dumps(payload.data)) > 4_000_000:
        raise HTTPException(status_code=413, detail="Season file is too large.")
    if not db.save_season_snapshot(label, payload.title or f"Season {label}", payload.data, payload.source or "imported"):
        raise HTTPException(status_code=409, detail=f"Season {label} is already saved and cannot be overwritten.")
    _season_index["at"] = 0
    return {"message": f"Season {label} imported."}


@app.get("/api/admin/seasons/export")
def admin_export_seasons(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {"seasons": db.load_season_snapshots()}


_season_index = {"at": 0.0, "seasons": [], "saved": []}  # saved: the season tables themselves


def _awards() -> list:
    """Season awards, with the winner's page in the app and the club KHU listed them for that season ("" if it did not)."""
    clubs = {(page, r["season"]): r["club"] for p in _plists.people(db) for r in p["rows"] for page in {x for y in p["rows"] for x in y["pages"]}}
    out = []
    for a in _pdata.awards():
        page = a.pop("page")
        name, pid = _plists.by_page(db).get(page) or (a["player"], "")
        out.append({**a, "player": name, "player_id": pid, "club": clubs.get((page, a["season"]), "")})
    return out


def _is_over(league_short: str, season: str) -> bool:
    """Is a season a past one for a league? Not while the league still shows it on the Table page."""
    return (LEAGUES_BY_SHORT.get((league_short or "").upper()) or {}).get("year") != season


def _all_seasons() -> list:
    """Past seasons for the season picker and the champions list (past_data.index). They hardly ever change, so they
    are read once an hour, or straight after a season is saved (which sets `at` to 0)."""
    if time.time() - _season_index["at"] > 3600:
        saved, counts = db.load_season_snapshots(), db.archive_counts()
        _pdata.learn(saved)
        seasons = _pdata.index(saved, counts)
        by_hand = db.load_manual_results(over=True) if any(s["label"] in _po.GAMES for s in seasons) else []
        for s in seasons:  # play-offs that are history are kept in their games (playoffs.py), not in a table
            title = s["label"] != _playoff_season() and _playoff_title(s["label"], by_hand)
            if title:
                s["leagues"] = sorted([*s["leagues"], {**title, "results": counts.get((s["label"], _po.SHORT), 0)}], key=lambda lg: _past.ORDER.index(lg["short"]) if lg["short"] in _past.ORDER else 99)
        over = [[lg for lg in s["leagues"] if _is_over(lg["short"], s["label"])] for s in seasons]
        seasons = [{**s, "leagues": lgs} for s, lgs in zip(seasons, over) if lgs or not s["leagues"]]
        moved, awards = collections.Counter((m["season"], m["short"]) for m in _plists.moves(db)), _awards()
        for s in seasons:
            for lg in s["leagues"]:
                lg["moves"] = moved[(s["label"], lg["short"])]
                # the National League's awards are for all its zones together
                lg["awards"] = [a for a in awards if a["season"] == s["label"] and a["short"] in (lg["short"], lg["short"].split("-")[0])]
        _season_index.update(seasons=seasons, saved=saved, at=time.time())
    return _season_index["seasons"]


@app.get("/api/seasons")
def list_seasons():
    """Past seasons, newest first, with their leagues and champions (past_data.index); `current`: this season's year;
    `decided`: the titles of the season being played that are already won."""
    return {"seasons": _all_seasons(), "current": _seo.current_year(LEAGUES), "decided": _titles_now()}


@app.get("/api/seasons/{label}")
def get_season(label: str):
    """One past season: each league's table and where it comes from (past_data.season_page)."""
    snap = db.get_season_snapshot(_season_label_or_400(label))
    if not snap:
        raise HTTPException(status_code=404, detail="Season not found.")
    page = _pdata.season_page(snap)
    page["data"]["leagues"] = [lg for lg in page["data"]["leagues"] if _is_over(lg.get("short"), label)]
    for lg in page["data"]["leagues"]:
        for r in [*lg["standings"], *(r for g in lg["groups"] for r in g["standings"])]:
            r["team_logo_url"] = r.get("team_logo_url") or _badge_of(r.get("team", ""), lg.get("short", ""))
    return page


# ── Search-engine pages (seo_pages.py) ───────────────────────────────────────
import seo_pages as _seo
import seo_kenya as _seok
import seo_tournaments as _seot

_SEO_HEADERS = {"Cache-Control": "public, max-age=300", "X-Content-Type-Options": "nosniff"}


def _seo_html(text: str, status: int = 200):
    from fastapi.responses import HTMLResponse
    return HTMLResponse(text, status_code=status, headers=_SEO_HEADERS)


def _seo_leagues() -> list:
    """(key, block) for every current league with a table, in LEAGUES order."""
    return [(k, cache["standings"][k]) for k in LEAGUES if cache["standings"].get(k, {}).get("standings")]


def _seo_teams() -> dict:
    """slug -> {name, url, logo, key, league, short, row} for every team in a current table."""
    teams, taken = {}, {}
    for key, blk in _seo_leagues():
        for r in blk["standings"]:
            name = r.get("team", "")
            if not name or name in taken:
                continue
            sl = _seo.slug(name)
            if not sl:
                continue
            if sl in teams:
                sl = f"{sl}-{_seo.slug(blk.get('short', key))}"
            taken[name] = sl
            teams[sl] = {"name": name, "url": r.get("team_url", ""), "logo": r.get("team_logo_url", ""), "key": key,
                         "league": blk.get("league") or LEAGUES[key]["name"], "short": blk.get("short") or LEAGUES[key]["short"],
                         "row": r}
    return teams


def _seo_matches():
    """(results newest first, fixtures soonest first), both [] when nothing is cached yet."""
    try:
        res = sorted(get_results()["results"], key=lambda m: _parse_match_date(m.get("date", "")), reverse=True)
    except HTTPException:
        res = []
    try:
        fix = get_fixtures()["fixtures"]
    except HTTPException:
        fix = []

    def day(m):  # a game may have been given a new day; one without a day comes last
        d = _parse_match_date(m.get("date", ""))
        return d == datetime.min, d
    return res, sorted((m for m in fix if isinstance(m, dict) and m.get("home_team")), key=day)


def _seo_not_found(what: str):
    return _seo_html(_seo.page(
        path="/", title="Not found | KHU Live", description="This page does not exist.", h1=f"{what} not found",
        crumbs=[("KHU Live", "/")], body='<p class="lead">It may have moved. Try the <a href="/leagues/">league tables</a> '
        'or the <a href="/teams/">teams</a>.</p>', noindex=True), 404)


def _seo_logos() -> dict:
    """team name -> crest address, from the current tables."""
    return {r.get("team"): r.get("team_logo_url", "") for _, blk in _seo_leagues()
            for r in blk["standings"] if r.get("team") and r.get("team_logo_url")}


def _seo_mh(items: list, team_slugs: dict, results: bool) -> str:
    return _seo.matches_html(items, _parse_match_date, team_slugs, results, logos=_seo_logos())


def _app_league_link(key: str) -> str:
    return f"/#/table/{key}"


@app.get("/api/seo/leagues")
def seo_leagues_index():
    year = _seo.current_year(LEAGUES)
    teams = {t["name"]: s for s, t in _seo_teams().items()}
    leagues = [{"slug": _seo.league_slug(key), "name": blk.get("league") or LEAGUES[key]["name"], "tier": LEAGUES[key].get("tier"),
                "gender": LEAGUES[key].get("gender"), "zone": LEAGUES[key].get("zone"), "rows": blk["standings"]}
               for key, blk in _seo_leagues()]
    return _seo_html(_seo.page(
        path="/leagues/", title=f"Kenya hockey league tables {year} — all leagues | KHU Live",
        description=f"Every Kenya hockey league table for {year}: Premier League Men and Women, Super League and National League zones, with results and fixtures.",
        h1=f"Kenya hockey league tables {year}", crumbs=[("KHU Live", "/"), ("League tables", "/leagues/")],
        body=_seo.top_tables_html(leagues, teams), app_link="/#/table", kicker=f"{year} season",
        lead="Live tables for every Kenya Hockey Union league, updated through the day: Premier League, Super League "
             "and the National League zones, for men and women.",
        chips=[(len(leagues), "leagues"), (len(teams), "teams")], updated=_seo_updated()))


def _seo_updated(*league_keys):
    """When the facts on a page were last read from KHU: the newest scrape of the given leagues' tables
    (all leagues when none are given) and of the fixtures/results."""
    keys = league_keys or tuple(cache["standings"].keys())
    stamps = [(cache["standings"].get(k) or {}).get("_cache_scraped_at") for k in keys]
    stamps.append((cache.get("fixtures_results") or {}).get("_cache_scraped_at"))
    out = []
    for x in stamps:
        try:
            dt = datetime.fromisoformat(x) if isinstance(x, str) and x else None
        except ValueError:
            dt = None
        if dt:
            # Scrape stamps are written with datetime.now(): the server's own clock, which is UTC on Render.
            # astimezone() reads a naive value as server-local time, so the page shows real Kenya time.
            out.append(dt.astimezone(timezone.utc))
    return max(out) if out else None


_SEO_NOT_OFFICIAL = ("No. KHU Live is an unofficial fan app, not affiliated with or endorsed by the Kenya Hockey Union; "
                     "its results and tables come from the public kenyahockeyunion.org website.")


def _seo_refresh_answer(updated) -> str:
    """How fresh the page is, in one sentence an answer engine can quote."""
    when = _seo._as_eat(updated)
    base = f"KHU Live reads results and tables from kenyahockeyunion.org every {REFRESH_INTERVAL_MINUTES} minutes"
    base += f", and every {LIVE_WATCH_MINUTES} minutes while games are on" if LIVE_WATCH_MINUTES > 0 else ""
    return f"{base}; this page was last updated {_seo._nice_when(when)} (Kenya time)." if when else base + "."


def _seo_said(m: dict, played: bool) -> str:
    """One match as a plain sentence fragment: "Butali Warriors 3–1 Kenya Police on Sun 06 Dec 2026"."""
    when = _seo._nice_date(_parse_match_date(m.get("date", ""))) or m.get("date", "")
    if played:
        core = f"{m.get('home_team')} {m.get('home_score')}–{m.get('away_score')} {m.get('away_team')}" + (f" ({m['score_note']})" if m.get("playoff") and m.get("score_note") else "")
    else:
        core = f"{m.get('home_team')} v {m.get('away_team')}"
    where = f" at {m['venue']}" if m.get("venue") else ""
    return f"{core} on {when}{where}" if when else core + where


@app.get("/api/seo/leagues/{league_slug}")
def seo_league(league_slug: str):
    key = re.sub(r"[^a-z0-9-]", "", league_slug.lower())[:60].replace("-", "_")
    blk = cache["standings"].get(key) if key in LEAGUES else None
    if not blk or not blk.get("standings"):
        return _seo_not_found("League")
    year = LEAGUES[key]["year"]
    name = blk.get("league") or LEAGUES[key]["name"]
    short = (blk.get("short") or LEAGUES[key]["short"]).upper()
    rows = blk["standings"]
    team_slugs = {t["name"]: s for s, t in _seo_teams().items()}
    res, fix = _seo_matches()
    res = [m for m in res if (m.get("league_short") or "").upper() == short][:12]
    fix = [m for m in fix if (m.get("league_short") or "").upper() == short][:12]
    top, started = rows[0], _started(rows)
    lead = (f"{top.get('team')} top the {name} table with {top.get('points')} points from {top.get('played')} games"
            if top.get("team") else f"The {name} table")
    second = rows[1] if len(rows) > 1 else None
    if not started:
        lead = f"The {name} {year} season has not started yet; {len(rows)} teams play in it."
    elif second:
        lead += f", ahead of {second.get('team')} on {second.get('points')}."
    else:
        lead += "."
    latest = f"The latest was {_seo_said(res[0], True)}." if res else f"No {name} results have been recorded yet this season."
    nxt = next((m for m in fix if not _seo.off(m)), None)
    upcoming = f"Next up: {_seo_said(nxt, False)}." if nxt else f"No {name} matches are scheduled right now."
    body = (_seo.qa(f"Who is top of the {name} table?", lead, _seo.table_html(rows, team_slugs))
            + _seo.qa(f"What are the latest {name} results?", latest, _seo_mh(res, team_slugs, True) if res else "")
            + _seo.qa(f"When is the next {name} match?", upcoming, _seo_mh(fix, team_slugs, False) if fix else "")
            + '<h2>Other Kenya hockey leagues</h2><ul class="links">'
            + "".join(f'<li><a href="/leagues/{_seo.league_slug(k)}">{_seo.e(b.get("league") or LEAGUES[k]["name"])}</a></li>'
                      for k, b in _seo_leagues() if k != key) + "</ul>")
    ld = [{"@type": "SportsOrganization", "name": f"{name} {year}", "sport": "Field hockey",
           "parentOrganization": {"@type": "SportsOrganization", "name": "Kenya Hockey Union", "url": "https://www.kenyahockeyunion.org/"},
           "member": [{"@type": "SportsTeam", "name": r.get("team", ""),
                       **({"url": f"{_seo.SITE}/teams/{team_slugs[r['team']]}"} if r.get("team") in team_slugs else {})}
                      for r in rows]}]
    ld += [_seo.event_ld(m, _parse_match_date, name) for m in fix[:8]]
    ko = list(_playoffs()[1].values()) if key.startswith("national_league_men") else []
    when = {g["round"]: _parse_match_date(g["date"]) for g in ko}  # the last game of each round
    on = lambda d: f"{d:%A} {d.day} {d:%B %Y}"  # noqa: E731
    return _seo_html(_seo.page(
        path=f"/leagues/{_seo.league_slug(key)}", title=f"{name} table, results & fixtures {year} | Kenya Hockey | KHU Live",
        description=f"{lead} See the full {name} {year} table, latest scores and next fixtures.",
        h1=f"{name} {year}: table, results and fixtures",
        crumbs=[("KHU Live", "/"), ("League tables", "/leagues/"), (name, f"/leagues/{_seo.league_slug(key)}")],
        body=body, jsonld=ld, app_link=_app_league_link(key), kicker=f"{short} · {year} season",
        lead=f"{lead} Live standings, latest results and upcoming fixtures.",
        chips=[(len(rows), "teams")] + ([(top.get("points", "–"), f"pts for {top.get('team', 'the leader')}")] if started else []),
        updated=_seo_updated(key), faq=[
            (f"How many teams are in the {name}?",
             f"{len(rows)} teams this season: " + ", ".join(str(r.get("team", "")) for r in rows[:4] if r.get("team"))
             + (" and others." if len(rows) > 4 else ".")),
            (f"How often is the {name} table updated?", _seo_refresh_answer(_seo_updated(key))),
            *([("When are the National League play-offs?", f"The quarter-finals are on {on(when['Quarter-final'])}, the semi-finals on {on(when['Semi-final'])} and the final on "
                f"{on(when['Final'])} at {when['Final']:%H:%M} at {ko[-1]['venue']}. The first two clubs of each zone play in them.")] if ko else []),
            ("Is KHU Live the official Kenya Hockey Union website?", _SEO_NOT_OFFICIAL),
        ]))


@app.get("/api/seo/teams")
def seo_teams_index():
    teams = _seo_teams()
    by_league = {}
    for s, t in teams.items():
        by_league.setdefault(t["league"], []).append((t["name"], s))
    body = []
    for league, lst in by_league.items():
        body.append(f"<h2>{_seo.e(league)}</h2><ul class=\"links\">"
                    + "".join(f'<li><a href="/teams/{_seo.e(s)}">{_seo.e(n)}</a></li>' for n, s in sorted(lst)) + "</ul>")
    if not teams:
        body.append('<p class="lead">Teams are loading, check back in a minute.</p>')
    return _seo_html(_seo.page(
        path="/teams/", title="Kenya hockey teams — fixtures, results & positions | KHU Live",
        description="All Kenya hockey clubs in the Premier League, Super League and National League: positions, results and fixtures.",
        h1="Kenya hockey teams", crumbs=[("KHU Live", "/"), ("Teams", "/teams/")], body="".join(body),
        kicker="This season", lead="Every club in this season's Kenya hockey leagues, with each team's league position, recent results and next matches.",
        chips=[(len(teams), "teams"), (len(by_league), "leagues")]))


@app.get("/api/seo/teams/{team_slug}")
def seo_team(team_slug: str):
    teams = _seo_teams()
    # The cleaned name from here on: the page names its own address for search engines, and must not repeat what a link added
    team_slug = re.sub(r"[^a-z0-9-]", "", team_slug.lower())[:90]
    t = teams.get(team_slug)
    if not t:
        return _seo_not_found("Team")
    team_slugs = {x["name"]: s for s, x in teams.items()}
    name, r, short = t["name"], t["row"], t["short"].upper()
    me = team_loose_key(name)
    res, fix = _seo_matches()

    def mine(m):  # the play-offs too, but not a game whose other club is still a place in a table
        return ((m.get("league_short") or "").upper() in ("", short) or m.get("playoff") and m.get("match_url") and short.startswith("NLM")) and me in (
            team_loose_key(m.get("home_team", "")), team_loose_key(m.get("away_team", "")))
    res = [m for m in res if mine(m)][:10]
    fix = [m for m in fix if mine(m)][:8]
    blk = cache["standings"].get(t["key"], {})
    table, year = blk.get("standings", []) or [], LEAGUES[t["key"]]["year"]
    pos = _seo.ordinal(r.get("position")) if _started(table) else ""
    lead = (f"{name} are {pos} in the {t['league']} with {r.get('points')} points from {r.get('played')} games "
            f"({r.get('won')} won, {r.get('drawn')} drawn, {r.get('lost')} lost).")
    where = f"{name} are {pos} with {r.get('points')} points from {r.get('played')} games."
    if not pos:
        lead = where = f"{name} play in the {t['league']}. The {year} season has not started yet."
    nxt = next((m for m in fix if not _seo.off(m)), None)
    if nxt:
        opp = nxt["away_team"] if team_loose_key(nxt.get("home_team", "")) == me else nxt["home_team"]
        lead += f" Next match: against {opp}, {_seo._nice_date(_parse_match_date(nxt.get('date', ''))) or nxt.get('date', '')}."
    from urllib.parse import quote
    app_link = (f"/#/table/{t['key']}?o=team&n={quote(name)}&l={t['key']}"
                + (f"&u={quote(t['url'], safe='')}" if t["url"] else ""))
    at = next((i for i, row in enumerate(table) if team_loose_key(row.get("team", "")) == me), None)
    near = [table[i] for i in (at - 1 if at is not None else -1, at + 1 if at is not None else -1) if 0 <= i < len(table)]
    related = [(f"/leagues/{_seo.league_slug(t['key'])}", f"{t['league']} table, results and fixtures")] + [
        (f"/teams/{team_slugs[row['team']]}", row["team"] + (f" ({_seo.ordinal(row.get('position'))})" if pos else "")) for row in near if row.get("team") in team_slugs]
    body = (_seo.qa(f"How did {name} do in their last match?",
                    f"{_seo_said(res[0], True)}." if res else f"{name} have no recorded results yet this season.",
                    _seo_mh(res, team_slugs, True) if res else "")
            + _seo.qa(f"When do {name} play next?",
                      f"{_seo_said(nxt, False)}." if nxt else f"{name} have no matches scheduled right now.",
                      _seo_mh(fix, team_slugs, False) if fix else "")
            + _seo.qa(f"Where are {name} in the {t['league']} table?",
                      where, _seo.table_html(table, team_slugs))
            + f'<h2>More from the {_seo.e(t["league"])}</h2><ul class="links">'
            + "".join(f'<li><a href="{_seo.e(href)}">{_seo.e(text)}</a></li>' for href, text in related) + "</ul>")
    ld = [{"@type": "SportsTeam", "name": name, "sport": "Field hockey",
           "url": f"{_seo.SITE}/teams/{team_slug}",
           "memberOf": {"@type": "SportsOrganization", "name": t["league"]},
           "location": {"@type": "Place", "address": {"@type": "PostalAddress", "addressCountry": "KE"}}}]
    ld += [_seo.event_ld(m, _parse_match_date, m["league"] if m.get("playoff") else t["league"]) for m in fix[:5]]
    return _seo_html(_seo.page(
        path=f"/teams/{team_slug}",
        title=(f"{name}: {pos} in the {t['league']} {year}, results & fixtures | KHU Live" if pos
               else f"{name} — fixtures, results & {t['league']} position | KHU Live"),
        description=lead, h1=f"{name}: fixtures, results and table",
        crumbs=[("KHU Live", "/"), ("Teams", "/teams/"), (name, f"/teams/{team_slug}")],
        body=body, jsonld=ld, app_link=app_link, kicker=t["league"], lead=lead,
        chips=[(pos or "–", "position"), (r.get("points", "–"), "points"), (r.get("played", "–"), "played")],
        updated=_seo_updated(t["key"]), faq=[
            (f"Which league do {name} play in?",
             f"{name} play in the {t['league']}, where they have won {r.get('won')}, drawn {r.get('drawn')} and lost {r.get('lost')} this season."),
            (f"How often are {name}'s results updated?", _seo_refresh_answer(_seo_updated(t["key"]))),
            ("Is KHU Live the official Kenya Hockey Union website?", _SEO_NOT_OFFICIAL),
        ]))


@app.get("/api/seo/seasons")
def seo_seasons_index():
    """Champions year by year, back to the first season we know, with a link to each season that has tables. The season
    being played is there as soon as a Premier League title is won."""
    rows, years = [], []
    for s in [*(x for x in _titles_now() if any(lg["tier"] == 1 for lg in x["leagues"])), *_all_seasons()]:
        won = [next((lg["won"] for lg in s["leagues"] if lg["gender"] == g and lg["tier"] == 1 and lg["won"]), None) for g in ("men", "women")]
        year = _seo.e(s["label"])
        if any(lg["table"] for lg in s["leagues"]):
            year = f'<a href="/seasons/{year}">{year}</a>'
        if any(won):
            years.append(s["label"])
            rows.append(f'<tr><td class="t">{year}</td>' + "".join(
                f'<td class="t">{_seo.e(w["club"]) + _seo_source(w) if w else "–"}</td>' for w in won) + "</tr>")
        else:
            rows.append(f'<tr><td class="t">{year}</td><td class="t" colspan="2">{_seo.e(s["note"] or "–")}</td></tr>')
    body = ('<h2>Champions by year</h2><table><thead><tr><th class="t">Season</th><th class="t">Men</th><th class="t">Women</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table><p class="lead">Tap a year for its tables. A newspaper\'s name links to its report.</p>'
            if rows else "<p>No past seasons saved yet.</p>")
    span = f" from {years[-1]} to {years[0]}" if len(years) > 1 else ""
    return _seo_html(_seo.page(
        path="/seasons/", title="Past Kenya hockey seasons — final tables & champions | KHU Live",
        description=f"Kenya hockey champions{span}, men and women, and final league tables from past seasons.",
        h1="Past Kenya hockey seasons", crumbs=[("KHU Live", "/"), ("Past seasons", "/seasons/")],
        body=body, app_link="/#/tournaments/past", kicker="History",
        lead="Final tables and champions of past Kenya hockey seasons."))


def _seo_source(won: dict) -> str:
    """" (Nation)" linked to the report that names a champion; empty when the league table itself says it."""
    if not str(won.get("url") or "").startswith("https://"):
        return ""
    return f' <small><a href="{_seo.e(won["url"])}" rel="nofollow noopener">{_seo.e(won.get("by") or "source")}</a></small>'


@app.get("/api/seo/seasons/{label}")
def seo_season(label: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,20}", label or ""):
        return _seo_not_found("Season")
    snap = db.get_season_snapshot(label)
    if not snap:
        return _seo_not_found("Season")
    title = snap.get("title") or f"{label} season"
    saved = {lg.get("short"): lg for lg in _pdata.season_page(snap)["data"]["leagues"]}
    known = next((s["leagues"] for s in _all_seasons() if s["label"] == label), [])
    body, champs = [], []
    for lg in known:
        name, won, tab = lg["name"], lg["won"], saved.get(lg["short"], {})
        tables, about = _pdata.tables(tab), tab.get("about", "")
        if won:
            points = f" with {won['points']} points" if won["points"] not in (None, "") else ""
            body.append(_seo.qa(f"Who won the {name} in the {title}?", f"{won['club']} won the {name}{points}."))
            champs.append(f"{won['club']} won the {name}")
        elif tables:
            body.append(f"<h2>{_seo.e(name)}</h2>")
        else:
            continue
        if about or (won or {}).get("url"):
            body.append(f'<p class="lead">{_seo.e(about)}{_seo_source(won or {})}</p>')
        for group, rows in tables:
            if group and len(tables) > 1:
                body.append(f'<p class="lead">{_seo.e(group)}</p>')
            body.append(_seo.table_html(rows, {}))
    lead = ("; ".join(champs[:3]) + ".") if champs else f"Final tables from the Kenya hockey {label} season."
    others = [s for s in _all_seasons() if s["label"] != label and any(lg["table"] for lg in s["leagues"])]
    if others:
        body.append('<h2>Other seasons</h2><ul class="links">' + "".join(
            f'<li><a href="/seasons/{_seo.e(s["label"])}">{_seo.e(s["title"])}</a></li>' for s in others) + "</ul>")
    # Some old seasons have only an early table (KHU's site kept no more), so they are not called final.
    kind = "final tables" if all(lg.get("final", True) for lg in saved.values()) else "league tables"
    return _seo_html(_seo.page(
        path=f"/seasons/{label}", title=f"Kenya hockey {title} — {kind} & champions | KHU Live",
        description=f"{lead} {'Final standings' if kind == 'final tables' else 'League tables'} for every league in the {title}.",
        h1=f"Kenya hockey {title}: {kind}",
        crumbs=[("KHU Live", "/"), ("Past seasons", "/seasons/"), (title, f"/seasons/{label}")],
        body="".join(body), app_link=f"/#/table/{label}", kicker="Past season", lead=lead,
        noindex=not any(lg["table"] for lg in known)))


def _seo_tournaments() -> list:
    """[(tournament, matches)], newest first."""
    every = db.load_tournament_matches()
    items = [(t, [m for m in every if m["tournament_id"] == t["id"]]) for t in db.load_tournaments()]
    return sorted(items, key=lambda x: (x[0].get("start_date") or ""), reverse=True)


def _seo_today():
    return datetime.now(_seo.EAT).date()


@app.get("/api/seo/tournaments")
def seo_tournaments_index():
    return _seo_html(_seo.page(**_seot.index_page(_seo_tournaments(), _seo_today())))


@app.get("/api/seo/tournaments/{tournament_id}")
def seo_tournament(tournament_id: str):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", tournament_id or ""):
        return _seo_not_found("Tournament")
    try:
        detail = _tournament_detail(tournament_id)
    except HTTPException:
        return _seo_not_found("Tournament")
    others = [t for t, _ in _seo_tournaments() if t["id"] != tournament_id][:5]
    kw = _seot.tournament_page(detail["tournament"], detail["matches"], detail["group_tables"], detail.get("top_scorers") or [],
                               _seo_today(), others)
    # While it is on, the page is as fresh as this moment; once it is over, no made-up "updated" time.
    if _seot.phase(detail["tournament"], detail["matches"], _seo_today()) == "ongoing":
        kw["updated"] = datetime.now(timezone.utc)
    return _seo_html(_seo.page(**kw))


@app.get("/api/seo/kenya")
def seo_kenya_index():
    every, today = _kenya_events(), _seo_today()
    return _seo_html(_seo.page(**_seok.index_page([_kenya.team_page(t, every, today.isoformat(), _player_page, rankings.current(db)) for t in _kenya.TEAMS], today)))


@app.get("/api/seo/kenya/umpires")
def seo_kenya_umpires():
    return _seo_html(_seo.page(**_seok.umpires_page(officials.page(db))))


@app.get("/api/seo/kenya/clubs")
def seo_kenya_clubs():
    return _seo_html(_seo.page(**_seok.clubs_page(africa_clubs.page(_seo_today().isoformat()), {t["name"]: s for s, t in _seo_teams().items()})))


@app.get("/api/seo/kenya/{team}")
def seo_kenya_team(team: str):
    if team not in _kenya.TEAMS:
        return _seo_not_found("Team")
    others = [(t, _seok.TITLE[t]) for t in _kenya.TEAMS if t != team]
    return _seo_html(_seo.page(**_seok.team_page(_kenya.team_page(team, _kenya_events(), _seo_today().isoformat(), _player_page, rankings.current(db)), others)))


@app.get("/api/seo/results")
def seo_results():
    res, fix = _seo_matches()
    leagues = {LEAGUES[k]["short"].upper(): (i, LEAGUES[k]["name"], _seo.league_slug(k)) for i, k in enumerate(LEAGUES)}
    team_slugs = {t["name"]: s for s, t in _seo_teams().items()}
    kw = _seot.results_page(res, fix, _parse_match_date, leagues, team_slugs, [t for t, _ in _seo_tournaments()], _seo_today())
    return _seo_html(_seo.page(**kw, updated=_seo_updated()))


def _seo_fixtures_page() -> dict:
    res, fix = _seo_matches()
    leagues = {LEAGUES[k]["short"].upper(): (i, LEAGUES[k]["name"], _seo.league_slug(k)) for i, k in enumerate(LEAGUES)}
    team_slugs = {t["name"]: s for s, t in _seo_teams().items()}
    today = _seo_today()
    played = [d for d in (_parse_match_date(m.get("date", "")).date() for m in res) if 2000 <= d.year and d <= today]
    return _seot.fixtures_page(fix, _parse_match_date, leagues, team_slugs, _seo_tournaments(), today, max(played, default=None))


@app.get("/api/seo/fixtures")
def seo_fixtures():
    return _seo_html(_seo.page(**_seo_fixtures_page(), updated=_seo_updated()))


@app.get("/api/seo/llms.txt")
def seo_llms_txt():
    """A plain summary of the site for AI answer tools (the llms.txt convention): what KHU Live is, who leads
    each league right now, and where the full pages are. Text only, no app shell."""
    from fastapi.responses import Response
    S = _seo.SITE
    year = _seo.current_year(LEAGUES)
    upd = _seo._as_eat(_seo_updated())
    lines = ["# KHU Live", "",
             "> Live scores, fixtures, results and league tables for Kenya field hockey (Kenya Hockey Union leagues). "
             "Unofficial fan app, not affiliated with or endorsed by the Kenya Hockey Union; data comes from the "
             "public kenyahockeyunion.org website.", ""]
    if upd:
        lines += [f"Facts below were last read on {_seo._nice_when(upd)} Kenya time (UTC+3).", ""]
    lines += [f"## League tables {year}", ""]
    for k, blk in _seo_leagues():
        name = blk.get("league") or LEAGUES[k]["name"]
        top = blk["standings"][0] if blk.get("standings") else {}
        lead = f": {top.get('team')} lead with {top.get('points')} points from {top.get('played')} games" if top.get("team") and _started(blk["standings"]) else ""
        lines.append(f"- [{name}]({S}/leagues/{_seo.league_slug(k)}){lead}")
    upcoming = _seo_fixtures_page()["description"].removesuffix(_seot.FIXTURES_ABOUT)
    lines += ["", "## Fixtures, results and tournaments", "", f"- [Fixtures]({S}/fixtures/): {upcoming}",
              f"- [Latest results]({S}/results/): scores from every league, newest first"]
    for t, ms in _seo_tournaments()[:5]:
        won = " ".join(x for x in (_seot.title_sentence(d, f) for d, f in _seot.finals(ms)) if x)
        lines.append(f"- [{_seot.full_name(t)}]({S}/tournaments/{t['id']})" + (f": {won}" if won else f": {_seot.date_range(t)}"))
    home = _kenya.front(_kenya_events(), _seo_today().isoformat())["next"]
    lines += ["", "## Kenya's national teams", "", f"- [Men, women, under-21 and under-18]({S}/kenya/): results on FIH's record since the 1956 Olympic Games, squads and finishes",
              *([f"- Next: {_seok.next_answer(home, _seok.WHO[home['team']])}"] if home else [])]
    lines += ["", "## Teams", "", f"- [All teams]({S}/teams/): every club's position, results and next matches", "",
              "## Weekly round-ups", ""]
    rups = db.list_roundups(published_only=True, limit=5)
    lines += [f"- [{_roundup_view(r)['title']}]({S}/news/{r['slug']})" for r in rups] \
        or ["- None published yet"]
    lines += ["", "## Past seasons", "", f"- [Final tables and champions]({S}/seasons/)", "",
              "## Optional", "", f"- [About KHU Live]({S}/about.html)", f"- [Install the app]({S}/install.html)",
              f"- [Sitemap]({S}/sitemap.xml)", ""]
    return Response("\n".join(lines), media_type="text/plain; charset=utf-8", headers=_SEO_HEADERS)


@app.get("/api/seo/sitemap.xml")
def seo_sitemap():
    from fastapi.responses import Response
    return Response(_seo.sitemap(_seo_sitemap_urls()), media_type="application/xml", headers=_SEO_HEADERS)


def _seo_sitemap_urls() -> list:
    """Every public page. Each <lastmod> is the day that page's content last changed: the newest result shown on
    a league or team page, the day a past season was saved, the day a round-up was published. Pages with no such
    date (static pages, or before the first scrape) get no <lastmod> rather than a made-up one."""
    def day(dt):
        return dt.date().isoformat() if isinstance(dt, datetime) and dt.year >= 2000 else None

    def newest(*days):
        days = [d for d in days if d]
        return max(days) if days else None

    res, _ = _seo_matches()
    played = [(m, day(_parse_match_date(m.get("date", "")))) for m in res]
    today = datetime.now(_seo.EAT).date().isoformat()
    played = [(m, d) for m, d in played if d and d <= today]  # a typo'd future date never becomes a lastmod

    league_urls = []
    for k, blk in _seo_leagues():
        short = (blk.get("short") or LEAGUES[k]["short"]).upper()
        last = newest(*(d for m, d in played if (m.get("league_short") or "").upper() == short))
        league_urls.append((f"/leagues/{_seo.league_slug(k)}", "hourly", "0.9", last))
    team_urls = []
    for s, t in _seo_teams().items():
        me, short = team_loose_key(t["name"]), (t["short"] or "").upper()
        last = newest(*(d for m, d in played if (m.get("league_short") or "").upper() in ("", short)
                        and me in (team_loose_key(m.get("home_team", "")), team_loose_key(m.get("away_team", "")))))
        team_urls.append((f"/teams/{s}", "daily", "0.7", last))
    with_tables = {s["label"] for s in _all_seasons() if any(lg["table"] for lg in s["leagues"])}
    season_urls = [(f"/seasons/{m['label']}", "monthly", "0.5", (m.get("created_at") or "")[:10] or None)
                   for m in db.list_season_snapshots() if m["label"] in with_tables and re.fullmatch(r"[A-Za-z0-9_-]{1,20}", m["label"])]
    news_urls = [(f"/news/{r['slug']}", "monthly", "0.7", (r.get("published_at") or r.get("created_at") or "")[:10] or None)
                 for r in db.list_roundups(published_only=True, limit=200)]

    cup_urls = [(f"/tournaments/{t['id']}", "daily", "0.8", _seot.last_scored_day(ms, _seo_today()))
                for t, ms in _seo_tournaments() if re.fullmatch(r"[A-Za-z0-9_-]{1,80}", t["id"])]

    kenya_days = {}  # the last day each of Kenya's teams played
    for ev in _kenya_events():
        kenya_days.setdefault(ev["team"], newest(*(g["date"] for g in ev["games"] if g.get("for") is not None and g["date"] <= today)))
    kenya_urls = [(f"/kenya/{t}", "weekly", "0.8", kenya_days.get(t)) for t in _kenya.TEAMS] + [("/kenya/umpires", "monthly", "0.6", None), ("/kenya/clubs", "monthly", "0.6", None)]

    any_result = newest(*(d for _, d in played))
    urls = [("/", "hourly", "1.0", any_result),
            ("/leagues/", "hourly", "0.9", newest(*(u[3] for u in league_urls))),
            ("/teams/", "daily", "0.8", newest(*(u[3] for u in team_urls))),
            ("/seasons/", "weekly", "0.6", newest(*(u[3] for u in season_urls)))]
    urls += [("/fixtures/", "hourly", "0.9"), ("/results/", "hourly", "0.9", any_result), ("/tournaments/", "daily", "0.8", newest(*(u[3] for u in cup_urls)))]
    urls += [("/kenya/", "weekly", "0.8", newest(*(u[3] for u in kenya_urls)))] + kenya_urls
    urls += league_urls + cup_urls + team_urls + season_urls
    urls += [("/news/", "weekly", "0.8", newest(*(u[3] for u in news_urls)))] + news_urls
    urls += [("/install.html", "monthly", "0.5"), ("/about.html", "yearly", "0.3"), ("/privacy.html", "yearly", "0.2"),
             ("/terms.html", "yearly", "0.2"), ("/refunds.html", "yearly", "0.2")]
    return urls


# ── Tell Bing about new and changed pages (indexnow.py) ──────────────────────
import indexnow as _indexnow


def _indexnow_job():
    try:
        _indexnow.run_once(_seo_sitemap_urls(), db)
    except Exception as e:  # noqa: BLE001 - announcing pages must never disturb the app
        logger.warning("IndexNow failed: %s", type(e).__name__)


if os.environ.get("RENDER"):  # the live server only
    scheduler.add_job(_indexnow_job, "interval", hours=1, id="indexnow", replace_existing=True, max_instances=1, coalesce=True)


# ── Highlight videos for the home screen (home_videos.py) ────────────────────
import home_videos as _hv


def _hv_team_names() -> list:
    return [r.get("team") for blk in cache["standings"].values() for r in blk.get("standings", []) or [] if r.get("team")]


def _hv_refresh_job():
    try:
        _hv.refresh_channels(_hv_team_names(), db)
    except Exception as e:  # noqa: BLE001 - the home screen must never depend on YouTube
        logger.warning("Home videos refresh failed: %s", type(e).__name__)


scheduler.add_job(_hv_refresh_job, "interval", minutes=20, id="home_videos", replace_existing=True,
                  max_instances=1, coalesce=True, next_run_time=datetime.now() + timedelta(seconds=45))


class HomeVideoIn(BaseModel):
    url: str = Field(min_length=11, max_length=300)
    title: str = Field(default="", max_length=120)
    subtitle: str = Field(default="", max_length=80)
    credit: str = Field(default="", max_length=80)


class HomeVideoHide(BaseModel):
    youtube_id: str = Field(min_length=11, max_length=11)


@app.get("/api/highlights/latest")
def highlights_latest():
    """Highlight videos for the top of the home screen (newest first, at most 8)."""
    return {"videos": _hv.latest(db)}


@app.get("/api/yt-thumb/{video_id}.jpg")
def yt_thumbnail(video_id: str, request: Request):
    """A video's thumbnail, fetched by the server so the viewer's phone never contacts YouTube before play."""
    _rate_limit(request, "yt-thumb", 240, 60)
    try:
        body, ctype = _hv.thumbnail(video_id, db)
    except ValueError:
        raise HTTPException(status_code=404, detail="No such video.")
    except LookupError:
        raise HTTPException(status_code=404, detail="No thumbnail.")
    return Response(content=body, media_type=ctype, headers={
        "Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox"})


@app.get("/api/admin/home-videos")
def admin_home_videos(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {"showing": _hv.latest(db), "saved": db.list_home_videos(),
            "channel": {k: v for k, v in _hv.CHANNEL.items() if k != "videos"}}


@app.post("/api/admin/home-videos")
def admin_home_video_add(payload: HomeVideoIn, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    vid = _hv.youtube_id_from(payload.url)
    if not vid:
        raise HTTPException(status_code=400, detail="That is not a YouTube link.")
    clean = lambda t, n: re.sub(r"[\x00-\x1f\x7f]", "", t or "").strip()[:n]
    db.save_home_video(vid, clean(payload.title, 120), clean(payload.subtitle, 80), clean(payload.credit, 80))
    return {"message": "Added to the home screen.", "youtube_id": vid}


@app.post("/api/admin/home-videos/hide")
def admin_home_video_hide(payload: HomeVideoHide, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if not _hv.VID_RE.match(payload.youtube_id):
        raise HTTPException(status_code=400, detail="Bad video id.")
    db.save_home_video(payload.youtube_id, hidden=True)
    return {"message": "Hidden from the home screen."}


@app.post("/api/admin/home-videos/remove")
def admin_home_video_delete(payload: HomeVideoHide, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if not db.delete_home_video(payload.youtube_id):
        raise HTTPException(status_code=404, detail="Not in the list.")
    return {"message": "Removed. (An automatic video that was hidden shows again.)"}


# ── KHU's magazine and news (khu_news.py) ────────────────────────────────────
import khu_news as _knews


def _khu_json(url: str):
    resp = safe_get(_KHU_SCRAPER, url, headers=SCRAPER_HEADERS, timeout=25)
    resp.raise_for_status()
    return resp.json()


def _khu_file_size(url: str) -> int:
    """How big a file on KHU's site is, without downloading it; 0 when it does not say."""
    try:
        polite_delay()
        resp = _KHU_SCRAPER.head(url, headers=SCRAPER_HEADERS, timeout=15, allow_redirects=False)
        return int(resp.headers.get("Content-Length") or 0) if resp.status_code == 200 else 0
    except Exception:  # noqa: BLE001 - asked again at the next reading
        return 0


def _khu_picture(url: str) -> bytes:
    if not _is_khu_logo_url(url):
        raise ValueError("not the address of a picture")
    polite_delay()
    return _download_logo(url)[0]


def _news_pictures_job():
    try:
        kept = _knews.keep_pictures(db, _khu_picture)
        if kept:
            logger.info(f"KHU news: {kept} new pictures")
    except Exception as e:  # noqa: BLE001 - tried again at the next reading
        logger.warning(f"The pictures of KHU's news could not be kept: {type(e).__name__}: {e}")


def _news_job(accept: bool = False) -> str:
    """Read KHU's posts. Returns "" or what went wrong; what the app shows stays as it was then."""
    try:
        done = _knews.refresh(db, _khu_json, _khu_file_size, accept)
        if any(done.values()):
            logger.info(f"KHU news: {done}")
        # On its own: the first time that is two dozen pictures from a slow website, and the admin's button waits for this.
        scheduler.add_job(_news_pictures_job, id="khu_news_pictures", replace_existing=True, max_instances=1, misfire_grace_time=None)
        return ""
    except Exception as e:  # noqa: BLE001
        logger.warning(f"KHU's news could not be read: {type(e).__name__}: {e}")
        return "KHU's website did not answer as expected. The app keeps showing what it has."


scheduler.add_job(_news_job, "interval", hours=6, id="khu_news", replace_existing=True, max_instances=1,
                  coalesce=True, next_run_time=datetime.now() + timedelta(minutes=5))


@app.get("/api/news")
def khu_news():
    """What KHU published on its website, newest first (khu_news.parse): title, date, picture, the first lines of a news
    text, and the address on KHU's site where the rest is. pic: the name of our own copy of the picture, once there is one."""
    return {"items": _knews.shown(db)}


@app.get("/api/news/pic/{name}")
def khu_news_picture(name: str, request: Request):
    """Our copy of a post's picture: "<pic>-small.webp" or "<pic>-cover.webp". The address changes when the picture does."""
    _rate_limit(request, "news-pic", 240, 60)
    asked = re.fullmatch(r"([0-9]{1,9}-[0-9a-f]{8})-(small|cover)\.webp", name)
    picture = asked and _knews.picture_file(db, *asked.groups())
    if not picture:
        raise HTTPException(status_code=404, detail="No picture.")
    return Response(content=picture, media_type="image/webp", headers={
        "Cache-Control": "public, max-age=604800", "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; sandbox"})


@app.get("/api/admin/news")
def admin_news(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return {"items": _knews.every(db), "held": _knews.held}


@app.post("/api/admin/news/read")
def admin_read_news(request: Request, x_admin_token: str = Header(default="")):
    """Read KHU's website now, and show whatever is new, also a lot at once."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _rate_limit(request, "newsread", 6, 600)
    problem = _news_job(accept=True)
    if problem:
        raise HTTPException(status_code=502, detail=problem)
    return {"message": f"Read. The app has {len(_knews.shown(db))} posts of KHU."}


@app.post("/api/admin/news/{post_id}/{action}")
def admin_hide_news(post_id: int, action: str, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    if action not in ("hide", "show") or not _knews.hide(db, post_id, action == "hide"):
        raise HTTPException(status_code=404, detail="Unknown post.")
    return {"message": "Hidden from the app." if action == "hide" else "Shown in the app again."}


# ── Weekly round-up articles (roundups.py) ───────────────────────────────────
import roundups as _rup

ROUNDUP_AUTO_PUBLISH_HOURS = float(os.environ.get("ROUNDUP_AUTO_PUBLISH_HOURS", "8"))


def _roundup_build(week_start=None):
    """Write (or rewrite) the draft for one week. Returns (data or None, 'created'|'updated'|'kept'|'none')."""
    if week_start is None:
        week_start, _ = _rup.last_full_week()
    res, fix = _seo_matches()
    leagues = [((blk.get("short") or LEAGUES[k]["short"]).upper(), blk.get("league") or LEAGUES[k]["name"], blk["standings"])
               for k, blk in _seo_leagues()]
    data = _rup.build(week_start, res, fix, leagues, _parse_match_date)
    if not data:
        return None, "none"
    return data, db.save_roundup_draft(data)


def _roundup_job():
    try:
        _, state = _roundup_build()
        logger.info("Weekly round-up: %s", state)
    except Exception as e:  # noqa: BLE001 - a failed draft must never affect the app
        logger.warning("Weekly round-up failed: %s", type(e).__name__)


def _roundup_publish_job():
    try:
        done = db.publish_due_roundups(ROUNDUP_AUTO_PUBLISH_HOURS)
        if done:
            logger.info("Round-ups published automatically: %s", done)
    except Exception as e:  # noqa: BLE001
        logger.warning("Round-up auto-publish failed: %s", type(e).__name__)


scheduler.add_job(_roundup_job, "cron", day_of_week="mon", hour=9, minute=7, timezone="Africa/Nairobi",
                  id="weekly_roundup", replace_existing=True, max_instances=1, coalesce=True)
scheduler.add_job(_roundup_publish_job, "interval", minutes=30, id="roundup_publish", replace_existing=True,
                  max_instances=1, coalesce=True)


def _roundup_view(r: dict) -> dict:
    """What a reader sees: the admin's words where given, the written draft otherwise."""
    d, ed = r["data"], r["edit"]
    return {**d, "title": ed.get("title") or d["title"], "intro": ed.get("intro") or d["intro"],
            "note": ed.get("note", ""), "status": r["status"], "published_at": r["published_at"]}


class RoundupEdit(BaseModel):
    title: Optional[str] = Field(default=None, max_length=160)
    intro: Optional[str] = Field(default=None, max_length=600)
    note: Optional[str] = Field(default=None, max_length=_rup.MAX_NOTE)
    hold: Optional[bool] = None


class RoundupBuild(BaseModel):
    week_start: Optional[str] = Field(default=None, max_length=10)


@app.get("/api/roundups/latest")
def roundup_latest():
    """The newest published round-up, for the link on the app's home screen."""
    rows = db.list_roundups(published_only=True, limit=1)
    if not rows:
        return {}
    v = _roundup_view(rows[0])
    return {"slug": v["slug"], "title": v["title"], "days": v.get("days", ""), "published_at": v["published_at"],
            "url": f"/news/{v['slug']}"}


@app.get("/api/admin/roundups")
def admin_roundups(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    out = []
    for r in db.list_roundups(published_only=False, limit=30):
        v = _roundup_view(r)
        out.append({"slug": r["slug"], "status": r["status"], "week_start": r["week_start"], "created_at": r["created_at"],
                    "published_at": r["published_at"], "title": v["title"], "intro": v["intro"], "note": v["note"],
                    "hold": bool(r["edit"].get("hold")), "edit": r["edit"], "written_title": r["data"]["title"],
                    "written_intro": r["data"]["intro"], "matches": r["data"].get("matches", 0),
                    "sections": [{"league": sec["league"], "text": " ".join([sec["summary"], *sec["sentences"], sec["table_sentence"]])}
                                 for sec in r["data"].get("sections", [])]})
    return {"roundups": out, "auto_publish_hours": ROUNDUP_AUTO_PUBLISH_HOURS}


@app.post("/api/admin/roundups/build")
def admin_roundup_build(payload: RoundupBuild, request: Request, x_admin_token: str = Header(default="")):
    """Write the draft for last week now, or for an earlier week (any day in it, up to a year back)."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _rate_limit(request, "roundup-build", 20, 600)
    week_start = None
    if payload.week_start:
        try:
            day = datetime.strptime(payload.week_start, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(status_code=400, detail="Give the date as YYYY-MM-DD.")
        week_start, week_end = _rup.week_bounds(day)
        today = datetime.now(_rup.EAT).replace(tzinfo=None)
        if week_end > today or week_start < today - timedelta(days=366):
            raise HTTPException(status_code=400, detail="Choose a week that has finished, within the last year.")
    try:
        data, state = _roundup_build(week_start)
    except Exception as e:  # noqa: BLE001 - answer with a readable message instead of a bare 500
        logger.exception("Round-up build failed")
        raise HTTPException(status_code=500, detail=f"Could not write the round-up ({type(e).__name__}). The details are in the server log.")
    if state == "none":
        return {"state": "none", "message": "No results were played that week, so there is nothing to write about."}
    msg = {"created": "Draft written.", "updated": "Draft rewritten with the latest numbers (your own words were kept).",
           "kept": "That week's round-up is already published or hidden, so it was left as it is."}[state]
    return {"state": state, "slug": data["slug"], "message": msg}


@app.put("/api/admin/roundups/{slug}")
def admin_roundup_edit(slug: str, payload: RoundupEdit, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    r = db.get_roundup(slug[:120])
    if not r:
        raise HTTPException(status_code=404, detail="No such round-up.")
    edit = dict(r["edit"])
    for f, limit in (("title", 160), ("intro", 600), ("note", _rup.MAX_NOTE)):
        v = getattr(payload, f)
        if v is not None:
            v = _rup.clean_text(v, limit)
            if v:
                edit[f] = v
            else:
                edit.pop(f, None)
    if payload.hold is not None:
        edit["hold"] = bool(payload.hold)
    db.update_roundup(r["slug"], edit=edit)
    return {"message": "Saved."}


@app.post("/api/admin/roundups/{slug}/edit")
def admin_roundup_edit_post(slug: str, payload: RoundupEdit, x_admin_token: str = Header(default="")):
    """Same as PUT: the admin page uses POST because the edge and CORS allow only GET/POST/DELETE."""
    return admin_roundup_edit(slug, payload, x_admin_token)


@app.post("/api/admin/roundups/{slug}/{action}")
def admin_roundup_status(slug: str, action: str, x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    status = {"publish": "published", "hide": "hidden", "draft": "draft"}.get(action)
    if not status:
        raise HTTPException(status_code=404, detail="Unknown action.")
    if not db.update_roundup(slug[:120], status=status):
        raise HTTPException(status_code=404, detail="No such round-up.")
    return {"message": {"published": "Published. It is live at /news/" + slug[:120],
                        "hidden": "Hidden from readers.", "draft": "Back to draft."}[status]}


def _roundup_matches(items: list, results: bool) -> str:
    return _seo.matches_html(items, _parse_match_date, {t["name"]: s for s, t in _seo_teams().items()}, results)


def _roundup_headline(v: dict) -> str:
    """The short headline for the page: the admin's title, or the written one without its date part."""
    if (v.get("title") or "") != (v.get("written_title") or v.get("title")):
        return v["title"]
    t = v.get("title") or ""
    return t.split(": ", 1)[1] if t.startswith("Kenya hockey round-up") and ": " in t else t


def _roundup_spotlight(v: dict):
    """(match, sentence, league) of the week's biggest story, judged the same way as the article text."""
    best = None
    for sec in v.get("sections", []):
        pos = {r.get("team"): _rup._num(r.get("position")) for r in sec.get("table") or []}
        for m in sec.get("results", []):
            hs, as_ = _rup._num(m.get("home_score")), _rup._num(m.get("away_score"))
            if hs is None or as_ is None:
                continue
            mm = {**m, "home_score": hs, "away_score": as_}
            imp, _, opts = _rup._result_options(mm, pos)
            key = (imp, abs(hs - as_), hs + as_)
            if best is None or key > best[0]:
                best = (key, mm, opts[0], sec["league"])
    return best[1:] if best else None


@app.get("/api/seo/news")
def seo_news_index():
    rows = db.list_roundups(published_only=True, limit=60)
    e = _seo.e
    items = "".join(f'<li><a href="/news/{e(r["slug"])}"><span>{e(r["data"].get("days") or "Round-up")}</span>'
                    f'{e(_roundup_headline({**_roundup_view(r), "written_title": r["data"]["title"]}))}</a></li>' for r in rows)
    body = (f'<h2>Latest</h2><ul class="rl">{items}</ul>' if items else '<p class="lead">The first round-up is on its way.</p>')
    return _seo_html(_seo.page(
        path="/news/", title="Kenya hockey weekly round-ups | KHU Live",
        description="Weekly round-ups of Kenya hockey: Premier League, Super League and National League results, tables and fixtures.",
        h1="Kenya hockey weekly round-ups", crumbs=[("KHU Live", "/"), ("News", "/news/")], body=body,
        kicker="Every Monday", lead="Every weekend of Kenya hockey in one read: all the results, what they mean for the tables, and what is coming next.",
        chips=[(len(rows), "round-ups")] if rows else None))


@app.get("/api/seo/news/{slug}")
def seo_news_article(slug: str):
    if not re.fullmatch(r"[a-z0-9-]{1,90}", slug or ""):
        return _seo_not_found("Article")
    r = db.get_roundup(slug)
    if not r or r["status"] != "published":
        return _seo_not_found("Article")
    v = {**_roundup_view(r), "written_title": r["data"]["title"]}
    team_slugs = {t["name"]: s for s, t in _seo_teams().items()}
    e = _seo.e
    logos = _seo_logos()
    for sec in v["sections"]:
        for row in sec.get("table") or []:
            if row.get("team") and row.get("team_logo_url"):
                logos.setdefault(row["team"], row["team_logo_url"])
    parts = []
    spot = _roundup_spotlight(v)
    if spot:
        m, sentence, league = spot

        def side(n):
            sl = team_slugs.get(n)
            name = f'<a href="/teams/{e(sl)}">{e(n)}</a>' if sl else e(n)
            return f'<div class="spot-team">{_seo.logo_img(logos.get(n, ""), n, 52)}{name}</div>'
        parts.append(f'<section class="spot" aria-label="Result of the week"><div class="spot-k">Result of the week · {e(league)}</div>'
                     f'<div class="spot-board">{side(m["home_team"])}<div class="spot-score">{e(m["home_score"])}–{e(m["away_score"])}</div>'
                     f'{side(m["away_team"])}</div><p>{e(sentence)}</p></section>')
    for para in [p.strip() for p in re.split(r"\n\s*\n", v.get("note") or "") if p.strip()]:
        parts.append(f'<p class="story">{e(para)}</p>')
    for sec in v["sections"]:
        lslug = next((_seo.league_slug(k) for k in LEAGUES if LEAGUES[k]["short"].upper() == sec["short"]), "")
        link = f'<a href="/leagues/{lslug}">Live table →</a>' if lslug else ""
        parts.append(f'<section class="lg"><div class="lg-head"><h2>{e(sec["league"])}</h2>{link}</div>'
                     f'<p class="story">{e(sec["summary"])} {e(" ".join(sec["sentences"]))}</p>')
        parts.append("<h3>Results</h3>" + _seo.matches_html(sec["results"], _parse_match_date, team_slugs, True, logos=logos))
        if sec.get("table"):
            parts.append(f'<div class="callout">{e(sec["table_sentence"])}</div>'
                         + _seo.table_html(sec["table"], team_slugs))
        if sec.get("next"):
            parts.append("<h3>Coming up</h3>" + _seo.matches_html(sec["next"], _parse_match_date, team_slugs, False, logos=logos))
        parts.append("</section>")
    others = [x for x in db.list_roundups(published_only=True, limit=6) if x["slug"] != slug][:5]
    if others:
        parts.append('<h2>More round-ups</h2><ul class="rl">' + "".join(
            f'<li><a href="/news/{e(x["slug"])}"><span>{e(x["data"].get("days") or "Round-up")}</span>'
            f'{e(_roundup_headline({**_roundup_view(x), "written_title": x["data"]["title"]}))}</a></li>' for x in others) + "</ul>")
    parts.append('<p class="lead" style="margin-top:18px;font-size:13.5px">Scores and tables as they stood when this was published, '
                 'from kenyahockeyunion.org. The live tables are always on the <a href="/leagues/" style="text-decoration:underline">league pages</a>.</p>')
    published = (r["published_at"] or r["created_at"])[:19]
    ld = [{"@type": "NewsArticle", "headline": v["title"][:110], "description": v["intro"],
           "datePublished": published + "+03:00", "dateModified": published + "+03:00",
           "author": {"@type": "Organization", "name": "KHU Live", "url": _seo.SITE + "/"},
           "publisher": {"@type": "Organization", "name": "KHU Live",
                         "logo": {"@type": "ImageObject", "url": _seo.SITE + "/apple-touch-icon.png"}},
           "image": [_seo.SITE + "/og-logo.png"], "mainEntityOfPage": f"{_seo.SITE}/news/{slug}",
           "about": [{"@type": "SportsOrganization", "name": sec["league"]} for sec in v["sections"]]}]
    d = r["data"]
    return _seo_html(_seo.page(
        path=f"/news/{slug}", title=f"{v['title']} | KHU Live", description=v["intro"][:300], h1=_roundup_headline(v),
        crumbs=[("KHU Live", "/"), ("News", "/news/"), (v.get("days") or "Round-up", f"/news/{slug}")],
        body="".join(parts), jsonld=ld, kicker=f"Weekend round-up · {v.get('days') or ''}".strip(" ·"), lead=v["intro"],
        chips=[(d.get("matches", 0), "matches"), (d.get("goals", 0), "goals"), (len(v["sections"]), "leagues")]))


# ── Past seasons read from KHU's own site (past_seasons.py) ───────────────────
import past_seasons as _past


class PastCheckIn(BaseModel):
    numbers: str = Field(min_length=1, max_length=400)


class PastSeasonSpec(BaseModel):
    sid: int = Field(ge=1, le=9_999_999)
    short: str = Field(min_length=2, max_length=10)
    year: Optional[int] = Field(default=None, ge=2000, le=2100)


class PastImportIn(BaseModel):
    seasons: List[PastSeasonSpec] = Field(min_length=1, max_length=_past.MAX_SEASONS_PER_IMPORT)
    details: bool = True


def _imported_sids() -> dict:
    """sid -> {label, short, matches} for every league the importer has saved."""
    out = {}
    for meta in db.list_season_snapshots():
        snap = db.get_season_snapshot(meta["label"]) or {}
        for lg in (snap.get("data") or {}).get("leagues", []) or []:
            if lg.get("imported") and str(lg.get("sid", "")).isdigit():
                out[int(lg["sid"])] = {"label": meta["label"], "short": lg.get("short", ""),
                                       "matches": lg.get("matches", 0)}
    return out


def _past_seed_urls(gender: str) -> list:
    """Team pages of the current leagues of one gender, to find a season's
    teams when its own page lists none."""
    urls = []
    for blk in cache["standings"].values():
        if (blk.get("gender") or "") != gender:
            continue
        for row in blk.get("standings", []) or []:
            if row.get("team_url") and row["team_url"] not in urls:
                urls.append(row["team_url"])
    return urls


def _past_known_names() -> set:
    return {team_loose_key(r.get("team", "")) for blk in cache["standings"].values()
            for r in blk.get("standings", []) or [] if r.get("team")}


def _past_save(res: dict) -> dict:
    label = str(res["year"])
    season = db.add_imported_league(label, f"{label} season", res["entry"],
                                    f"KHU website import (season numbers: {res['entry']['sid']})")
    counts = db.import_past_matches([(_past.match_key(m), m) for m in res["matches"]])
    _season_index["at"] = 0
    return {"season": season, **counts}


@app.get("/api/admin/past-seasons")
def admin_past_seasons(x_admin_token: str = Header(default="")):
    """Known KHU season numbers, which are already imported, and the running job."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    done = _imported_sids()
    known = [{**k, "imported": done.get(k["sid"])} for k in _past.KNOWN]
    leagues = [{"short": s, "name": m["name"]} for s, m in sorted(
        _past.league_meta().items(), key=lambda kv: _past.ORDER.index(kv[0]) if kv[0] in _past.ORDER else 99)]
    return {"known": known, "leagues": leagues, "suggested_check": _past.SUGGESTED_CHECK,
            "imported": {str(k): v for k, v in done.items()}, "job": _past.status()}


@app.get("/api/admin/past-seasons/status")
def admin_past_seasons_status(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    return _past.status()


@app.post("/api/admin/past-seasons/check")
def admin_past_seasons_check(payload: PastCheckIn, request: Request, background: BackgroundTasks,
                             x_admin_token: str = Header(default="")):
    """Look up what each season number is on KHU's site (name, teams), without saving anything."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _rate_limit(request, "past-check", 6, 600)
    try:
        numbers = _past.parse_numbers(payload.numbers)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    if not _past.claim("check"):
        raise HTTPException(status_code=409, detail="A past-season job is already running. Wait for it to finish.")
    background.add_task(_past.run_check, numbers)
    return {"message": f"Checking {len(numbers)} number(s). This takes about {max(1, round(len(numbers) * 6 / 60))} minute(s)."}


@app.post("/api/admin/past-seasons/import")
def admin_past_seasons_import(payload: PastImportIn, request: Request, background: BackgroundTasks,
                              x_admin_token: str = Header(default="")):
    """Read whole past seasons from KHU's site and save their tables and matches."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _rate_limit(request, "past-import", 6, 600)
    meta = _past.league_meta()
    current = _past.current_sids()
    specs, seen = [], set()
    for s in payload.seasons:
        short = s.short.strip().upper()
        if short not in meta:
            raise HTTPException(status_code=400, detail=f"Season {s.sid}: choose which league it was.")
        if s.sid in current:
            raise HTTPException(status_code=400, detail=f"Season {s.sid} is a current season; it is read live, not imported.")
        if s.sid in seen:
            continue
        seen.add(s.sid)
        specs.append({"sid": s.sid, "short": short, "year": s.year})
    if not _past.claim("import"):
        raise HTTPException(status_code=409, detail="A past-season job is already running. Wait for it to finish.")
    background.add_task(_past.run_import, specs, payload.details, _past_seed_urls, _past_save, _past_known_names)
    per = 4 if payload.details else 1
    return {"message": f"Importing {len(specs)} season(s). Allow about {per * 2} minute(s) per season; "
                       "the list below updates as it goes."}


@app.post("/api/admin/past-seasons/stop")
def admin_past_seasons_stop(x_admin_token: str = Header(default="")):
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    _past.request_stop()
    return {"message": "Stopping after the current page."}


# ══════════════════════════════════════════════════════
# PUSH NOTIFICATIONS
# ══════════════════════════════════════════════════════

from pydantic import BaseModel
from typing import Optional


class PushSubscriptionKeys(BaseModel):
    p256dh: str = Field(max_length=200)
    auth: str = Field(max_length=100)


class FollowsPayload(BaseModel):
    """Players and matches a device follows. only: it follows, or has followed, something, so no alerts about the rest."""
    players: List[str] = Field(default_factory=list, max_length=100)
    matches: List[str] = Field(default_factory=list, max_length=100)
    news: List[str] = Field(default_factory=list, max_length=20)  # topics of news_push.py
    without: List[str] = Field(default_factory=list, max_length=20)  # kinds of alerts about games it does not want (matchday_push.py)
    only: bool = False


class PushSubscriptionPayload(BaseModel):
    endpoint: str = Field(max_length=600)
    keys: PushSubscriptionKeys
    expirationTime: Optional[float] = None
    favoriteTeams: Optional[List[str]] = Field(default=None, max_length=60)  # Tier 2 scoping — empty/None = Tier 1 (all matches)
    follows: Optional[FollowsPayload] = None


class UpdateFavoritesPayload(BaseModel):
    endpoint: str = Field(max_length=600)
    favoriteTeams: List[str] = Field(max_length=60)
    follows: Optional[FollowsPayload] = None


def _checked_follows(follows: Optional[FollowsPayload]) -> Optional[dict]:
    if follows is None:
        return None
    if not (all(re.fullmatch(r"[0-9a-f]{12}", p) for p in follows.players) and all(len(m) <= 500 and (_is_khu_image_url(m) or _mplan.is_own(m)) for m in follows.matches)):
        raise HTTPException(status_code=400, detail="Unknown player or match.")
    return {**follows.dict(), "news": [t for t in news_push.TOPICS if t in follows.news],
            "without": [k for k in matchday_push.KINDS if k in follows.without]}


@app.get("/api/push/vapid-public-key")
def get_vapid_public_key():
    """Frontend calls this to get the public key needed for subscribing."""
    return {"publicKey": push.VAPID_PUBLIC_KEY_B64URL}


# Exactly the browsers' push services. "googleapis.com" used to be accepted as a suffix, which also let anyone register
# e.g. a Google Cloud Storage upload link and have this server POST to it on every alert.
_PUSH_EXACT_HOSTS = ("fcm.googleapis.com", "android.googleapis.com", "updates.push.services.mozilla.com", "web.push.apple.com")
_PUSH_HOST_SUFFIXES = ("push.services.mozilla.com", "notify.windows.com", "push.apple.com")


def _valid_push_endpoint(endpoint: str) -> bool:
    """Only real browser push services. Without this, anyone could register
    an arbitrary URL and make this server POST to it on every notification.
    where_to, not urlparse: "https://evil.example\\.push.apple.com/x" ends like Apple's address but leads to evil.example."""
    scheme, host, port = where_to(endpoint) or ("", "", None)
    return scheme == "https" and port in (None, 443) and " " not in endpoint and (
        host in _PUSH_EXACT_HOSTS or any(host.endswith("." + suf) for suf in _PUSH_HOST_SUFFIXES))


def _valid_push_keys(keys) -> bool:
    """Real browsers always send a 65-byte P-256 public key and a 16-byte auth secret. Refusing anything else, also 65
    bytes that are no point on that curve (no alert can ever be sent to those), makes stuffing the subscriber list
    with junk much harder."""
    import base64
    from cryptography.hazmat.primitives.asymmetric import ec
    def raw(s):
        return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    try:
        p, a = raw(keys.p256dh), raw(keys.auth)
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), p)
        return len(p) == 65 and p[0] == 4 and len(a) == 16
    except Exception:  # noqa: BLE001
        return False


@app.post("/api/push/subscribe")
def subscribe_to_push(subscription: PushSubscriptionPayload, request: Request):
    """
    Store a browser's push subscription so we can notify it on live matches.
    If favoriteTeams is provided and non-empty, this subscriber only gets
    alerts for matches involving those teams (Tier 2 — scoped).
    If omitted/empty, they get alerts for every KHU match (Tier 1 — broad).
    """
    _rate_limit(request, "push-sub", 10, 600)
    if not _valid_push_endpoint(subscription.endpoint):
        raise HTTPException(status_code=400, detail="Unsupported push service endpoint.")
    if not _valid_push_keys(subscription.keys):
        raise HTTPException(status_code=400, detail="Invalid push keys.")
    if any(len(t) > 500 for t in (subscription.favoriteTeams or [])):
        raise HTTPException(status_code=400, detail="Invalid favorite team.")
    if not push.has_subscription(subscription.endpoint) and push.count_subscriptions() >= push.MAX_SUBSCRIPTIONS:
        raise HTTPException(status_code=503, detail="Notification list is full right now.")
    follows = _checked_follows(subscription.follows)
    data = subscription.dict()
    data.pop("follows", None)
    favorite_teams = data.pop("favoriteTeams", None)
    push.save_subscription(data, favorite_teams=favorite_teams, follows=follows)
    scope_msg = f"for {len(favorite_teams)} favorite team(s)" if favorite_teams else "for all KHU matches"
    return {"message": f"Subscribed to live match notifications {scope_msg}"}


@app.post("/api/push/update-favorites")
def update_push_favorites(payload: UpdateFavoritesPayload, request: Request):
    """
    Update which teams an existing subscriber wants alerts for —
    called whenever the user changes their favorites in the app,
    without needing to fully re-subscribe.
    """
    _rate_limit(request, "push-misc", 60, 60)
    if any(len(t) > 500 for t in payload.favoriteTeams):
        raise HTTPException(status_code=400, detail="Invalid favorite team.")
    push.update_favorite_teams(payload.endpoint, payload.favoriteTeams, _checked_follows(payload.follows))
    return {"message": "Favorite teams updated for notifications"}


@app.get("/api/push/favorites")
def get_push_favorites(endpoint: str, request: Request):
    """Fetch the current favorite team URLs for a given subscription endpoint."""
    _rate_limit(request, "push-misc", 60, 60)
    return {"favoriteTeams": push.get_favorite_teams(endpoint[:600])}


@app.post("/api/push/unsubscribe")
def unsubscribe_from_push(payload: dict, request: Request):
    _rate_limit(request, "push-misc", 60, 60)
    endpoint = payload.get("endpoint")
    if not endpoint or not isinstance(endpoint, str) or len(endpoint) > 600:
        raise HTTPException(status_code=400, detail="endpoint is required")
    push.remove_subscription(endpoint)
    return {"message": "Unsubscribed"}


@app.post("/api/push/test")
def send_test_push(x_admin_token: str = Header(default="")):
    """Manual trigger to test push notifications are working end-to-end.
    Admin-only: it notifies EVERY subscriber, so it must not be public."""
    if not _is_admin(x_admin_token):
        raise HTTPException(status_code=401, detail="Missing or invalid admin token.")
    result = push.send_notification_to_all(
        title="🏑 KHU Test Notification",
        body="If you see this, push notifications are working!",
        url="/",
    )
    return result


# ══════════════════════════════════════════════════════
# TEAM PROFILES & MATCH DETAIL
# ══════════════════════════════════════════════════════
# These are fetched on-demand (not part of the 15-min scheduled refresh)
# since there could be dozens of teams/matches — we cache each result
# in-memory for 10 minutes to avoid hammering KHU if a page is popular.


TEAM_CACHE_TTL = 600  # 10 minutes
_PROFILE_CACHE_MAX = 300


def _cache_put(store: dict, key, value):
    """Bounded insert — keys come from the URL query, so never grow forever."""
    if key not in store and len(store) >= _PROFILE_CACHE_MAX:
        store.pop(next(iter(store)), None)
    store[key] = value
_team_cache = {}   # team_url -> (data, fetched_at)
_match_cache = {}  # match_url -> (data, fetched_at)


@app.get("/api/team")
def get_team_profile(request: Request, url: str = "", name: str = "", league: str = ""):
    """
    Build a team's profile (position, form, recent results, upcoming
    fixtures) entirely from data we've already scraped and trust for
    this season — see build_team_profile_from_cache's docstring for why
    this replaced scraping the team's own page fresh (that page mixes
    match history from every season the team has ever played, with no
    filter — confirmed by direct inspection, not a hypothetical).

    'url' should be a real kenyahockeyunion.org team page URL (used as
    a reliable match key alongside the name), which the frontend already
    has from the 'team_url' field present in standings and match data.
    'name' is the team name as already known from wherever the user
    tapped through from (standings row, match card, etc).
    """
    _rate_limit(request, "team", 60, 60)
    if url and not _is_khu_image_url(url):
        raise HTTPException(status_code=400, detail="Invalid team URL — must be a kenyahockeyunion.org link")
    name = (name or "")[:120]
    url = (url or "")[:500]
    if not url and not name:
        raise HTTPException(status_code=400, detail="Need at least a team name or URL to look up a profile")

    league = re.sub(r"[^A-Za-z-]", "", league or "")[:10].upper()
    # Built fresh on every request: it is pure in-memory work (no network),
    # and a 10-minute per-(url, name, league) cache made the same team show
    # different numbers depending on which screen opened it (table vs match
    # card use different URL/name spellings = different cache entries) and
    # hid manual results/corrections until the entry expired.
    data = build_team_profile_from_cache(name, url, league)
    # Not kept, so a new photo or shirt number shows straight away.
    try:
        squad, before = _squads(data.get("team_name") or name, data.get("league_short") or league)
    except Exception as e:  # noqa: BLE001
        logger.error(f"Squad lookup failed: {type(e).__name__}: {e}")
        squad, before = [], []
    if data.get("error") and name:  # a club of earlier seasons: its page has its history
        old = _th.team_history(db.load_played_archive, name, _th_gender(league), _th_same_team, aliases=_th_aliases(name))["seasons"]
        if old:
            data = {**{k: v for k, v in data.items() if k != "error"}, "last_season": old[0]["season"], "logo_url": _pdata.badge(name)}
    return {**data, "squad": squad, "squad_before": before}


def _saved_match(url: str):
    """A played game's page from what we hold, or None. Games of earlier seasons open this way: they never change."""
    g = _th.game(db.load_played_archive, url) or (_mplan.on_page(_th.games(db.load_played_archive), url) if _mplan.is_own(url) else None)
    if not g:
        return None
    out = {"match_url": g["match_url"] or url, **{k: g[k] for k in ("league", "league_short", "season", "home_team", "away_team", "home_score", "away_score",
                                                                  "home_team_url", "away_team_url", "venue", "scorers", "cards", "scorers_from")}}
    for side in ("home", "away"):
        out[f"{side}_logo_url"] = _badge_of(g[f"{side}_team"], g["league_short"])
        out[f"{side}_team_url"] = out[f"{side}_team_url"] or _pdata.page(g[f"{side}_team"])
    return _with_sheet({**out, "date": f"{g['date']} {g['time']}".strip(), "score_note": g["note"], "matchday": "", "state": "FT", "is_live": False})


def _listed(page: str, lists=("live", "results", "fixtures")) -> tuple:
    """(list, game) for a game's page, KHU's or our own, as our lists have it; (None, None) for a game that is in none."""
    fr = cache.get("fixtures_results") or {}
    where = [(key, m) for key in lists for m in fr.get(key) or []]
    if page.startswith("game:nlm-po-"):
        where += [("fixtures", {**m, "match_url": ""}) for m in _playoff_fixtures() if m["match_url"]]
    found = _mplan.on_page([m for _, m in where], page)
    return next(((key, m) for key, m in where if m is found), (None, None))


def _enrich_match_detail(data: dict, url: str) -> dict:
    """
    Add what the KHU match page doesn't publish but our own data holds:
    league, state, goal scorers, cards and logos — looked up from the
    cached fixtures/results by the same match_url. Returns a copy; never
    touches the cached scrape itself.
    """
    out = {**data, "match_url": url}
    key, m = _listed(url, ("results", "fixtures", "live"))
    if m:
        m = _with_status([m])[0]
        # The list's date is the right one: it has our corrections and the new day of a game that was moved. Where the
        # list has the same day without a time, the page's time stays.
        if m.get("date") and (":" in m["date"] or match_calendar_date_key(m["date"]) != match_calendar_date_key(out.get("date") or "")):
            out["date"] = m["date"]
        out.update({k: m[k] for k in ("status_info", "original_date", "video") if m.get(k)})
        out["league"] = m.get("league", "")
        out["league_short"] = m.get("league_short", "")
        out["scorers"] = m.get("scorers", []) or []
        out["cards"] = m.get("cards", []) or []
        out["home_logo_url"] = m.get("home_logo_url", "")
        out["away_logo_url"] = m.get("away_logo_url", "")
        out["state"] = m.get("state") or ("FT" if key == "results" else "LIVE" if out.get("is_live") else "NS")
        # Prefer our merged score/date when the scrape came back empty
        if out.get("home_score") is None and m.get("home_score") is not None:
            out["home_score"], out["away_score"] = m.get("home_score"), m.get("away_score")
        if not out.get("venue") and m.get("venue"):
            out["venue"] = m["venue"]
    else:
        out.setdefault("scorers", [])
        out.setdefault("cards", [])
    return {**out, **_match_plan(out)}


def _match_plan(m: dict) -> dict:
    """What a fan needs to go to a game that is on now or still to come (match_plan.py): `ground`, `calendar` with the
    address that opens Google Calendar and that of a calendar file, and the `weather` when it starts (weather.py)."""
    if m.get("home_score") is not None and not m.get("is_live"):
        return {}
    when, status = _parse_match_date(m.get("date", "")), (m.get("status_info") or {}).get("status")
    plan = {"ground": _mplan.ground(m.get("venue"))}
    if not m.get("is_live") and status in (None, "rescheduled") and when.date() >= datetime.now(_seo.EAT).date():
        plan["calendar"] = {"google": _mplan.google(m, when, ":" in m["date"]), "file": f"/api/calendar.ics?match={quote(m['match_url'], safe='')}"}
        try:
            weather = _weather.at_start(db, m.get("venue"), when) if ":" in m["date"] else None
        except Exception as e:  # noqa: BLE001: no forecast may keep a game's page from opening
            logger.warning(f"Weather not shown: {type(e).__name__}: {e}")
            weather = None
        plan.update({"weather": weather} if weather else {})
    return plan


def _weather_job():
    """Reads the forecasts for the grounds of the league games of the next nine days, once the admin has switched the weather on."""
    try:
        games = _with_status([*((cache.get("fixtures_results") or {}).get("fixtures") or []), *_playoff_fixtures()])
        _weather.run_once(db, [(_parse_match_date(m["date"]), m.get("venue")) for m in games
                               if ":" in (m.get("date") or "") and (m.get("status_info") or {}).get("status") in (None, "rescheduled")], _kenya_time())
    except Exception as e:  # noqa: BLE001
        logger.warning(f"Weather job: {type(e).__name__}: {e}")


class WeatherSwitch(BaseModel):
    on: bool
    read_terms: bool = False  # MET Norway's: whoever runs the app reads and accepts them, nobody can do it for them


@app.get("/api/admin/weather")
def admin_weather(x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    return _weather.about(db)


@app.post("/api/admin/weather")
def admin_switch_weather(body: WeatherSwitch, x_admin_token: str = Header(default="")):
    _admin_only(x_admin_token)
    if body.on and not body.read_terms:
        raise HTTPException(status_code=400, detail="Please read MET Norway's terms first, and tick the box.")
    out = _weather.switch(db, body.on, _kenya_time())
    if body.on:
        scheduler.add_job(_weather_job, id="weather_now", replace_existing=True)
    return out


@app.get("/api/calendar.ics")
def calendar_file(request: Request, match: str = Query(max_length=500)):
    """A game to come as a calendar file (iPhone, Mac, Outlook). Android and the web use the Google address in /api/match."""
    _rate_limit(request, "calendar", 60, 60)
    key, m = _listed(match, ("fixtures",))
    m = m and {**_with_status([m])[0], "match_url": match}
    if not m or "calendar" not in _match_plan(m):
        raise HTTPException(status_code=404, detail="No such game to come.")
    name = re.sub(r"[^a-z0-9]+", "-", f"{m['home_team']} v {m['away_team']}".lower()).strip("-")[:80]
    return Response(_mplan.ics(m, _parse_match_date(m["date"]), ":" in m["date"], datetime.now(timezone.utc)), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'inline; filename="{name}.ics"', "Cache-Control": "no-cache"})


# ── Fan votes: who will win a game that is still to come (fan_votes.py) ──
VOTES_PER_ADDRESS = 100  # on one game in a day; whole neighbourhoods share one address on the mobile networks
_NO_TEAM = re.compile(r"^(winner|loser|runner[- ]?up)\b|^\d+(st|nd|rd|th)\b|^(tbc|tbd|bye)?$", re.I)  # "Winner QF1": nobody to vote for yet


def _votes_under(game: str, m: dict) -> str:
    """What the votes on a game are kept under: the first of its names that has any."""
    names = m.get("votes_under") or [game]
    return next((x for x in names if any(fan_votes.counts(db, x).values())), names[0])


def _ballot(game: str, m: dict) -> dict:
    """{votes: {game, open, home, draw, away, knockout?}} for a game's page: how the fans voted, and whether one still can.
    {} when there is nothing to show. A knockout game always has a winner, so a draw cannot be voted for."""
    try:
        when, status = _parse_match_date(m.get("date") or ""), (m.get("status_info") or {}).get("status")
        to_come = m.get("home_score") is None and not m.get("is_live") and status in (None, "rescheduled")
        is_open = (to_come and not any(_NO_TEAM.search((m.get(side) or "").strip()) for side in ("home_team", "away_team"))
                   and fan_votes.is_open(when, ":" in (m.get("date") or ""), datetime.now(_seo.EAT).replace(tzinfo=None)))
        n = fan_votes.counts(db, _votes_under(game, m))
    except Exception as e:  # noqa: BLE001: no vote may keep a game's page from opening
        logger.warning("Fan votes not shown: %s", type(e).__name__)
        return {}
    return {"votes": {"game": game, "open": is_open, **n, **({"knockout": True} if m.get("knockout") else {})}} if is_open or any(n.values()) else {}


def _cup_game(match_id: str):
    """A tournament's game for _ballot, or None. Its votes are kept with the names of the teams: should other teams play after
    all, or the two change sides in the list, the voting starts again."""
    m = next((x for x in db.load_tournament_matches() if x["match_id"] == match_id), None)
    return m and {**m, "is_live": bool(fih_feed.live_for(match_id)), "knockout": not (m.get("group_name") or "").strip(), "votes_under": [f"{match_id} {m['home_team']} v {m['away_team']}"]}


def _cup_ballot(match_id: str) -> dict:
    m = _cup_game(match_id)
    return _ballot(match_id, m) if m else {}


def _league_game(page: str):
    """A league game for _ballot, or None. Votes from the time when KHU had no page for it yet still count after that."""
    key, m = _listed(page)
    if not m:
        return None
    return {**_with_status([m])[0], "is_live": key == "live", "votes_under": [x for x in (m.get("match_url"), _mplan.own_page(m)) if x],
            **({"knockout": True} if m.get("playoff") else {})}


class VoteInput(BaseModel):
    game: str = Field(min_length=3, max_length=500)  # its page, or the id of a tournament's game
    answer: str = Field(pattern="^(home|draw|away)$")
    voter: str = Field(pattern="^[0-9a-f]{32}$")  # a number the phone made up, so that it counts once


@app.post("/api/votes")
def vote_on_game(payload: VoteInput, request: Request):
    """Who will win? One vote per phone, which can be changed until the game starts. Returns the votes so far."""
    _rate_limit(request, "vote", 30, 60)
    m = _league_game(payload.game) or _cup_game(payload.game)
    if not m:
        raise HTTPException(status_code=404, detail="Game not found.")
    votes = _ballot(payload.game, m).get("votes")
    if not votes or not votes["open"]:
        raise HTTPException(status_code=409, detail="Voting on this game is closed.")
    if payload.answer == "draw" and votes.get("knockout"):
        raise HTTPException(status_code=422, detail="This game always has a winner.")
    _rate_limit(request, f"vote {payload.game}", VOTES_PER_ADDRESS, 86400)
    return {**votes, **fan_votes.vote(db, _votes_under(payload.game, m), payload.voter, payload.answer, _seo_today())}


scheduler.add_job(lambda: fan_votes.tidy(db, _seo_today()), "interval", hours=24, id="fan_votes", replace_existing=True, max_instances=1,
                  coalesce=True, next_run_time=datetime.now() + timedelta(minutes=12))


# ── Score predictions, and groups of friends who compare their points (predictions.py) ──
PREDICTIONS_PER_ADDRESS = 4000  # saved in a day; whole neighbourhoods share one address on the mobile networks
GAMES_IN_A_GROUP = 10  # of which a group sees what everybody said
_club_key = functools.lru_cache(maxsize=4000)(team_loose_key)


def _kenya_time() -> datetime:
    return datetime.now(_seo.EAT).replace(tzinfo=None)


def _prediction_key(m: dict) -> str:
    """A league game's name in the predictions. KHU gives games other days, but a club is at home to another once a season."""
    return f"{_season_of(m)} {(m.get('league_short') or '').upper()} {_club_key(m['home_team'])} v {_club_key(m['away_team'])}"


def _cup_games() -> dict:
    """{name in the predictions: game} of all tournaments, with the tournament's name."""
    names, out = {t["id"]: t["name"] for t in db.load_tournaments()}, {}
    for m in db.load_tournament_matches():
        out[f"cup {m['match_id']} {_club_key(m['home_team'])} v {_club_key(m['away_team'])}"] = {
            **m, "league": names.get(m["tournament_id"], ""), "cup": {"id": m["tournament_id"], "match": m["match_id"]}, "knockout": not (m.get("group_name") or "").strip()}
    return out


def _to_predict(now: datetime) -> dict:
    """{name: game} of the games to come that can be predicted, soonest first. Not those that name a place instead of a team."""
    fr, out = cache.get("fixtures_results") or {}, {}
    played = {_prediction_key(m) for m in fr.get("results") or [] if m.get("home_team") and m.get("away_team")}
    games = [(_prediction_key(m), m) for m in [*_paged(_upcoming_with_notices(fr)), *(m for m in _playoff_fixtures() if m["match_url"])] if m.get("home_team") and m.get("away_team")]
    games += [(key, m) for key, m in _cup_games().items() if m.get("home_score") is None and not fih_feed.live_for(m["match_id"])]
    for key, m in sorted(games, key=lambda g: _parse_match_date(g[1].get("date") or "")):
        day = m.get("date") or ""
        if (key not in out and key not in played and (m.get("status_info") or {}).get("status") in (None, "rescheduled")
                and not any(_NO_TEAM.search((m[side] or "").strip()) for side in ("home_team", "away_team"))
                and fan_votes.is_open(_parse_match_date(day), ":" in day, now, _pred.OPEN_DAYS)):
            out[key] = m
    return out


def _about_prediction(m: dict) -> dict:
    """What the app shows of a game that was predicted; kept, so that it is still known when no list has the game any more."""
    said = {"home": m["home_team"], "away": m["away_team"], "home_logo_url": m.get("home_logo_url"), "away_logo_url": m.get("away_logo_url"), "date": m.get("date"),
            "league": m.get("league"), "league_short": m.get("league_short"), "round": m.get("matchday") if m.get("playoff") else m.get("stage") if m.get("cup") else "",
            "venue": m.get("venue"), "page": "" if m.get("cup") else m.get("match_url"), "cup": m.get("cup"), "knockout": bool(m.get("knockout") or m.get("playoff"))}
    return {k: v for k, v in said.items() if v}


def _start_of(m: dict) -> str:
    return _parse_match_date(m.get("date") or "").isoformat(timespec="minutes")


def _player(number: str) -> str:
    if not re.fullmatch(r"[0-9a-f]{32}", number or ""):
        raise HTTPException(status_code=401, detail="Your phone has not told us who you are. Open the page again.")
    return _pred.who(number)


@app.get("/api/predict/games")
def games_to_predict(request: Request):
    """The games whose score can be predicted now, the same for everybody; `next`: the first one after them when there are none."""
    _rate_limit(request, "predict-read", 120, 60)
    now = _kenya_time()
    games, coming = _to_predict(now), None
    if not games:
        ahead = [m for m in _filter_future_fixtures((cache.get("fixtures_results") or {}).get("fixtures") or []) if _parse_match_date(m.get("date") or "") > now + timedelta(days=_pred.OPEN_DAYS)]
        first = min(ahead, key=lambda m: _parse_match_date(m["date"]), default=None)
        coming = first and {"home": first["home_team"], "away": first["away_team"], "date": first["date"], "opens": (_parse_match_date(first["date"]) - timedelta(days=_pred.OPEN_DAYS)).strftime("%Y-%m-%d")}
    return {"games": [{"game": key, **_about_prediction(m), "closes": int(_parse_match_date(m["date"]).replace(tzinfo=_seo.EAT).timestamp())} for key, m in games.items()],
            "next": coming, "now": int(time.time())}


@app.get("/api/predict")
def my_predictions(request: Request, x_player: str = Header(default="")):
    """What a player predicted, the points of this month and year with the place among all, and the groups."""
    _rate_limit(request, "predict-read", 120, 60)
    me, now = _player(x_player), _kenya_time()
    known, to_come, mine = _pred.games(db), _to_predict(now), _pred.said_by(db, me)
    over = sorted((game for game in mine if game not in to_come and game in known and known[game]["start"] <= now.isoformat()), key=lambda game: known[game]["start"], reverse=True)
    tables = {k: _pred.table(db, *days) for k, days in _pred.periods(now.date()).items()}
    return {"said": {game: mine[game]["said"] for game in mine if game in to_come},
            "played": [{"game": game, **_shown(known[game]), **mine[game]} for game in over[:60]],
            **{k: _pred.standing(t, me) for k, t in tables.items()},
            "groups": [{"code": g["code"], "name": g["name"], **{k: _pred.standing(t, me, g["players"]) for k, t in tables.items()}} for g in _pred.groups_of(db, me)],
            "now": int(time.time())}


class PredictionInput(BaseModel):
    game: str = Field(min_length=5, max_length=300)
    home: Optional[int] = Field(default=None, ge=0, le=_pred.MOST_GOALS)
    away: Optional[int] = Field(default=None, ge=0, le=_pred.MOST_GOALS)


@app.post("/api/predict")
def predict_a_score(payload: PredictionInput, request: Request, x_player: str = Header(default="")):
    """Save a prediction, or change it until the game starts. Without goals: take it back."""
    _rate_limit(request, "predict", 120, 60)
    _rate_limit(request, "predict-day", PREDICTIONS_PER_ADDRESS, 86400)
    me, said = _player(x_player), (payload.home, payload.away)
    if (said[0] is None) != (said[1] is None):
        raise HTTPException(status_code=400, detail="Enter the goals of both teams.")
    m = _to_predict(_kenya_time()).get(payload.game)
    if not m:
        raise HTTPException(status_code=409, detail="This game has started or was moved, so its score cannot be predicted now.")
    _pred.save(db, me, payload.game, _start_of(m), _about_prediction(m), None if said[0] is None else said)
    return {"game": payload.game, "said": None if said[0] is None else said}


def _shown(rec: dict) -> dict:
    """A game somebody predicted, as the app shows it: with the day it is played on now, and its score."""
    return {**rec["about"], "date": rec["start"].replace("T00:00", "").replace("T", " "), "score": rec["score"]}


def _group_or_404(request: Request, code: str) -> dict:
    _rate_limit(request, "predict-wrong", 30, 600, count=False)  # nobody finds a group by trying codes
    g = _pred.group(db, code.strip().upper())
    if not g:
        _rate_limit(request, "predict-wrong", 30, 600)
        raise HTTPException(status_code=404, detail="There is no group with this code. Check it, or ask for the link again.")
    return g


def _group_view(g: dict, me: str) -> dict:
    """A group as somebody sees it: from outside only its name and how many are in it."""
    people, inside = g["people"], any(p["player"] == me for p in g["people"])
    out = {"code": g["code"], "name": g["name"], "people": len(people), "inside": inside}
    if not inside:
        return out
    now, names, players = _kenya_time(), {p["player"]: p for p in people}, [p["player"] for p in people]
    for k, days in _pred.periods(now.date()).items():
        t = _pred.table(db, *days)
        rows = [{"n": p["n"], "nick": p["nick"], **({"me": True} if p["player"] == me else {}), **_pred.standing(t, p["player"], players)} for p in people]
        out[k] = sorted(rows, key=lambda r: (r["place"], r["nick"].casefold()))
    known, to_come = _pred.games(db), _to_predict(now)
    started = sorted((game for game, rec in known.items() if rec["start"] <= now.isoformat() and game not in to_come), key=lambda game: known[game]["start"], reverse=True)[:3 * GAMES_IN_A_GROUP]
    said = {}
    for x in _pred.said_in(db, players, started):
        said.setdefault(x["game"], []).append({"nick": names[x["player"]]["nick"], **({"me": True} if x["player"] == me else {}), "said": x["said"], "points": x["points"]})
    out["games"] = [{"game": game, **_shown(known[game]), "said": sorted(said[game], key=lambda x: (-(x["points"] or 0), x["nick"].casefold()))}
                    for game in started if game in said][:GAMES_IN_A_GROUP]
    games = {game: _fantasy_in_group(people, me, game) for game in _fantasy.LEAGUES if _fantasy.about(db, game)["open"]}
    if games:
        out["fantasy_games"] = games  # each league's game that is open
    if _fantasy.LEAGUE in games:
        out["fantasy"] = games[_fantasy.LEAGUE]  # as before the leagues, for an app that has not been updated
    return {**out, "owner": people[0]["player"] == me}


class NewGroup(BaseModel):
    name: str = Field(max_length=80)
    nick: str = Field(max_length=60)


class GroupName(BaseModel):
    nick: str = Field(max_length=60)


class GroupPerson(BaseModel):
    n: int = Field(ge=1, le=100000)


def _refuse(e: ValueError):
    raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/predict/groups")
def new_prediction_group(payload: NewGroup, request: Request, x_player: str = Header(default="")):
    me = _player(x_player)
    _rate_limit(request, "predict-group", 60, 3600)
    try:
        code = _pred.make_group(db, me, payload.name, payload.nick, _seo_today())
    except _pred.Refused as e:
        _refuse(e)
    return _group_view(_pred.group(db, code), me)


@app.get("/api/predict/groups/{code}")
def prediction_group(code: str, request: Request, x_player: str = Header(default="")):
    _rate_limit(request, "predict-read", 120, 60)
    me = _pred.who(x_player) if x_player else ""
    return _group_view(_group_or_404(request, code), me)


@app.post("/api/predict/groups/{code}/join")
def join_prediction_group(code: str, payload: GroupName, request: Request, x_player: str = Header(default="")):
    """Come into a group, or take another name in it."""
    me = _player(x_player)
    _rate_limit(request, "predict-join", 120, 3600)
    g = _group_or_404(request, code)
    try:
        _pred.join(db, g["code"], me, payload.nick)
    except _pred.Refused as e:
        _refuse(e)
    return _group_view(_pred.group(db, g["code"]), me)


@app.post("/api/predict/groups/{code}/leave")
def leave_prediction_group(code: str, request: Request, x_player: str = Header(default="")):
    me = _player(x_player)
    _rate_limit(request, "predict", 120, 60)
    _pred.leave(db, _group_or_404(request, code)["code"], me)
    return {"message": "You are out of the group."}


@app.post("/api/predict/groups/{code}/remove")
def remove_from_prediction_group(code: str, payload: GroupPerson, request: Request, x_player: str = Header(default="")):
    """The one who looks after a group takes somebody out of it."""
    me = _player(x_player)
    _rate_limit(request, "predict", 120, 60)
    g = _group_or_404(request, code)
    if g["people"][0]["player"] != me:
        raise HTTPException(status_code=403, detail="Only the one who made the group can do that.")
    gone = next((p["player"] for p in g["people"] if p["n"] == payload.n and p["player"] != me), None)
    if gone:
        _pred.leave(db, g["code"], gone)
    return _group_view(_pred.group(db, g["code"]), me)


@app.post("/api/predict/forget")
def forget_player(request: Request, x_player: str = Header(default="")):
    """Delete everything of a player: predictions, the fantasy team, points and names in groups."""
    me = _player(x_player)
    _rate_limit(request, "predict", 120, 60)
    _pred.forget(db, me)
    _fantasy.forget(db, me)
    return {"message": "Deleted."}


def _final_scores(now: datetime) -> dict:
    """{name in the predictions: (score or None, start, why it gives no points)} of the games that are over."""
    out, fr = {}, cache.get("fixtures_results") or {}
    for m in _with_status(fr.get("results") or []):
        status = (m.get("status_info") or {}).get("status")
        if m.get("home_team") and m.get("away_team") and m.get("home_score") is not None and m.get("away_score") is not None and status not in ("suspended", "abandoned"):
            note = "awarded" if status == "awarded" else ""
            out[_prediction_key(m)] = (None if note else (int(m["home_score"]), int(m["away_score"])), _start_of(m), note)
    for m in _with_status([*(fr.get("fixtures") or []), *(fr.get("live") or [])]):
        if (m.get("status_info") or {}).get("status") == "cancelled" and m.get("home_team") and m.get("away_team"):
            out.setdefault(_prediction_key(m), (None, _start_of(m), "cancelled"))
    for key, m in _cup_games().items():
        if m.get("home_score") is not None and m.get("away_score") is not None and not fih_feed.live_for(m["match_id"]):
            out[key] = ((int(m["home_score"]), int(m["away_score"])), _start_of(m), "")
    return out


def _other_way_round(game: str) -> str:
    """The name of the same two clubs' game at the other club, "" for a tournament's game."""
    m = re.fullmatch(r"(\d{4} \S* )(\S*) v (\S*)", game)
    return f"{m[1]}{m[3]} v {m[2]}" if m else ""


def _predictions_job():
    """Points for the games that are over; again when a score is corrected, and none when it was taken out. A game with a new
    day keeps its predictions, and they stay secret until it starts."""
    try:
        now = _kenya_time()
        due = _pred.to_settle(db, now)
        if not due or not cache.get("fixtures_results"):
            return
        over, to_come = _final_scores(now), _to_predict(now)
        for game, rec in due.items():
            turned = over.get(_other_way_round(game))
            if game not in over and turned and turned[0] and turned[1][:10] == rec["start"][:10]:
                over[game] = (turned[0][::-1], rec["start"], "")  # the fixture list had the other club at home that day
            score, start, note = over.get(game) or (None, "", "")
            if game not in over:
                if game not in to_come:
                    continue  # still being played, or in no list for the moment: as it was
                start = _start_of(to_come[game])
            if (score, start, note) != (rec["score"], rec["start"], rec["about"].get("note", "")) and (score or note or game in to_come):
                _pred.settle(db, game, score, start, note)
    except Exception as e:  # noqa: BLE001: the points wait for the next minute
        logger.warning(f"Predictions not settled: {type(e).__name__}: {e}")


# ── Fantasy hockey (fantasy.py) ──
FANTASY_FANS = 20000  # the teams are kept in memory
_NOT_PLAYED = ("postponed", "cancelled", "suspended", "abandoned")
_fantasy_kept = {}    # {league: what follows from its games}, worked out at most once a minute
_FANTASY_BELOW = {"PLM": "SLM", "PLW": "SLW"}  # the league whose top two can come up into a game's league


def _fantasy_league(league: str) -> str:
    """The game a request is for, by its league's short name; 404 for one that has none."""
    game = (league or _fantasy.LEAGUE).strip().upper()
    if game not in _fantasy.LEAGUES:
        raise HTTPException(status_code=404, detail="There is no fantasy hockey for that league.")
    return game
_fantasy_alike = functools.lru_cache(maxsize=20000)(_plists.alike)


def _fantasy_table(league: str) -> list:
    """The rows of the league's table."""
    return [r for b in cache["standings"].values() if b.get("short") == league for r in b.get("standings") or [] if r.get("team") and not r.get("is_placeholder")]


def _fantasy_clubs(league: str) -> list:
    """The clubs in a league's game: those of the league's table that the admin has not taken out, and any he has put in."""
    said, table = _fantasy.about(db, league)["clubs"], [r["team"] for r in _fantasy_table(league)] or sorted({r["club"] for r in _fantasy.players(db, league).values()})
    return [c for c in table if said.get(c, True)] + sorted(c for c, inside in said.items() if inside and c not in table)


def _fantasy_season(league: str) -> str:
    """The season to play for: the league's own, or the next one when nearly all of its games are played."""
    rows, year = _fantasy_table(league), int(_year_of(league))
    return str(year + (len(rows) > 3 and sum(int(r.get("played") or 0) for r in rows) / 2 >= 0.95 * len(rows) * (len(rows) - 1)))


def _fantasy_games(season: str, league: str) -> list:
    """The league's games of a season that were played to the end, oldest first, with their goals, cards and `day`. An awarded
    game was not played: nobody gets points for it."""
    now, out = season == _year_of(league), []
    for m in _with_status((cache.get("fixtures_results") or {}).get("results") or [] if now else _th.games(db.load_played_archive)):
        day = _parse_match_date(m.get("date") or "")
        if ((m.get("league_short") or "").upper() == league and (_season_of(m) if now else m["season"]) == season and day != datetime.min
                and m.get("home_team") and m.get("away_team") and m.get("home_score") is not None and m.get("away_score") is not None
                and (m.get("status_info") or {}).get("status") not in (*_NOT_PLAYED, "awarded")):
            out.append({**_with_sheet(m), "day": day.date()})
    return sorted(out, key=lambda m: m["day"])


def _fantasy_add_up(rows: list, season: str, league: str) -> list:
    """For each of these players, in the same order, his club's games of a season: [{date, opponent, home, score, why}]. A
    match sheet means a player by his page at KHU or by his name, also when it is spelt another way."""
    person, clubs, out = {pid: p["ids"] for p in _plists.people(db) for pid in p["ids"]}, collections.defaultdict(list), [[] for _ in rows]
    for i, r in enumerate(rows):
        clubs[r["club"]].append((i, r, person.get(r["player_id"]) or {r["player_id"]}))
    club_of = functools.lru_cache(maxsize=None)(lambda team: next((c for c in clubs if _th_same_team(c, team)), ""))
    for m in _fantasy_games(season, league):
        for side, other in (("home", "away"), ("away", "home")):
            here, did = clubs.get(club_of(m[f"{side}_team"]), []), collections.defaultdict(list)
            for x in [x for x in [*m["scorers"], *m["cards"]] if here and x.get("team") == side]:
                name = x["player_name"].strip().lower()
                pid = x.get("player_id") or _pp.player_id(league, m[f"{side}_team"], name)
                sure = [i for i, r, ids in here if pid in ids or r["name"].lower() == name]
                near = sure or [i for i, r, _ in here if _fantasy_alike(name, r["name"].lower())]
                for i in near if sure or len(near) == 1 else ():
                    did[i].append(x.get("card_type") or "goal")
            for i, r, _ in here:
                score = [int(m[f"{side}_score"]), int(m[f"{other}_score"])]
                out[i].append({"date": m["day"].isoformat(), "opponent": m[f"{other}_team"], "home": side == "home", "score": score, "why": _fantasy.game_points(r["pos"], *score, did[i])})
    return out


def _fantasy_total(games: list) -> int:
    return sum(points for g in games for _, _, points in g["why"])


def _fantasy_priced(rows: list, league: str) -> list:
    """These players with their points of the season before and, unless the admin set one, the price that follows from them. A
    club that was in another league then counts like the third from below."""
    before = str(int(_fantasy.about(db, league)["season"] or _fantasy_season(league)) - 1)
    clubs = sorted({m[f"{side}_team"] for m in _fantasy_games(before, league) for side in ("home", "away")})
    level = {pos: sorted(map(_fantasy_total, _fantasy_add_up([{"club": c, "name": "", "player_id": "", "pos": pos} for c in clubs], before, league)))[:3][-1:] for pos in {r["pos"] for r in rows}}
    out = []
    for r, games in zip(rows, _fantasy_add_up(rows, before, league)):
        last = _fantasy_total(games) if games else None
        out.append({**r, "last": last, "price": r["price"] if r["by_hand"] else _fantasy.price_for(last if games else (level[r["pos"]] or [0])[0])})
    return out


def _fantasy_state(league: str) -> dict:
    """What follows from a league's games: `games` of each player, his points by week, the tables of the fans, which week was
    the last to start (`locked`, "" before the first) and the one after it (`next`)."""
    now, about, fr = _kenya_time(), _fantasy.about(db, league), cache.get("fixtures_results") or {}
    key, kept = (now.strftime("%Y-%m-%d %H:%M"), _fantasy.version, id(fr)), _fantasy_kept.setdefault(league, {})
    if kept.get("key") == key:
        return kept["state"]
    season, rows, starts = about["season"], _fantasy.players(db, league), []
    for m in _with_status([m for part in ("fixtures", "live", "results") for m in fr.get(part) or []]):
        start = _parse_match_date(m.get("date") or "")
        if (m.get("league_short") or "").upper() == league and start != datetime.min and _season_of(m) == season and (m.get("status_info") or {}).get("status") not in _NOT_PLAYED:
            starts.append((start, m))
    days, week_of = {}, lambda start: _fantasy.week_of(start.date())
    for start, _ in sorted(starts, key=lambda s: s[0]):
        days[week_of(start)] = [days.get(week_of(start), [start.date().isoformat()])[0], start.date().isoformat()]
    locked = max((week_of(start) for start, _ in starts if start <= now), default="")
    ahead = min((week_of(start) for start, _ in starts if start > now and week_of(start) > locked), default="")
    coming = sorted(((start, m) for start, m in starts if week_of(start) == ahead), key=lambda s: s[0])
    games = dict(zip(rows, _fantasy_add_up(list(rows.values()), season, league)))
    weeks = {w: collections.Counter() for w in days if w <= locked}
    for n, played in games.items():
        for g in played:
            weeks.setdefault(_fantasy.week_of(datetime.fromisoformat(g["date"]).date()), collections.Counter())[n] += _fantasy_total([g])
    of_season, of_week = _fantasy.table(_fantasy.teams(db, season, league), weeks)
    state = {"league": league, "season": season, "clubs": _fantasy_clubs(league), "rows": rows, "games": games, "weeks": weeks, "days": days, "locked": locked, "tables": {"season": of_season, "week": of_week},
             "next": {"week": ahead, "days": days[ahead], "closes": int(coming[0][0].replace(tzinfo=_seo.EAT).timestamp()), "games": [m for _, m in coming]} if ahead else None}
    kept.update(key=key, state=state)
    return state


@app.get("/api/fantasy/leagues")
def fantasy_leagues(request: Request):
    """The leagues that have a game, and which of them are open."""
    _rate_limit(request, "fantasy-read", 120, 60)
    return {"leagues": [{"short": game, "name": LEAGUES_BY_SHORT[game]["name"], "open": _fantasy.about(db, game)["open"]} for game in _fantasy.LEAGUES if game in LEAGUES_BY_SHORT]}


@app.get("/api/fantasy")
def fantasy_hockey(request: Request, league: str = Query(default=_fantasy.LEAGUE, max_length=4)):
    """A league's game, the same for everybody: its rules, the clubs, the players with prices and points, and the week to come."""
    _rate_limit(request, "fantasy-read", 120, 60)
    game = _fantasy_league(league)
    about = _fantasy.about(db, game)
    out = {"open": about["open"], "season": about["season"] or _fantasy_season(game), "short": game, "league": LEAGUES_BY_SHORT[game]["name"], "rules": _fantasy.rules(), "now": int(time.time())}
    if not about["open"]:
        return out
    s, profiles = _fantasy_state(game), _pp.load_profiles()
    picked = {n for mine in _fantasy.teams(db, s["season"], game).values() for team in mine.values() for n in team["players"]}
    inside = lambda r: r["inside"] and r["club"] in s["clubs"]
    rows = [r for r in s["rows"].values() if inside(r) or r["n"] in picked]
    clubs = {c: i for i, c in enumerate([*s["clubs"], *sorted({r["club"] for r in rows} - set(s["clubs"]))])}
    at = functools.lru_cache(maxsize=None)(lambda team: next((i for c, i in clubs.items() if _th_same_team(c, team)), None))
    week = s["weeks"].get(s["locked"], {})
    players = [{"n": r["n"], "name": r["name"], "club": clubs[r["club"]], "pos": r["pos"], "price": r["price"], "last": r["last"], "points": _fantasy_total(s["games"][r["n"]]), "week": week.get(r["n"], 0),
                "id": r["player_id"], "photo": bool((profiles.get(r["player_id"]) or {}).get("has_photo")), **({} if inside(r) else {"out": True})} for r in rows]
    return {**out, "clubs": [{"name": c, "logo": _badge_of(c, game)} for c in clubs], "players": sorted(players, key=lambda p: (-p["price"], -p["points"], p["name"].lower())),
            "locked": s["days"].get(s["locked"]), "next": s["next"] and {**s["next"], "games": [[at(m["home_team"]), at(m["away_team"]), m["date"]] for m in s["next"]["games"]]}}


@app.get("/api/fantasy/player/{n}")
def fantasy_player(n: int, request: Request, league: str = Query(default=_fantasy.LEAGUE, max_length=4)):
    """Where a player's points of this season come from, the newest game first."""
    _rate_limit(request, "fantasy-read", 120, 60)
    game = _fantasy_league(league)
    games = _fantasy_state(game)["games"].get(n) if _fantasy.about(db, game)["open"] else None
    if games is None:
        raise HTTPException(status_code=404, detail="No such player in the game.")
    return {"n": n, "games": games[::-1]}


def _fantasy_with_points(team: dict, week: str, s: dict) -> dict:
    got = s["weeks"].get(week) or {}
    return {"week": week, "days": s["days"].get(week), "captain": team["captain"], "points": _fantasy.points_of(team, got), "players": [[n, got.get(n, 0)] for n in team["players"]]}


def _fantasy_mine(me: str, league: str) -> dict:
    """A fan's side of a league's game: the team as saved last, the one it is changed from, the points week by week, and the
    places."""
    s = _fantasy_state(league)
    mine = _fantasy.team_of(db, s["season"], me, league)
    base = _fantasy.team_for(mine, s["locked"]) if s["locked"] else None
    return {"team": mine[max(mine)] if mine else None, "base": base and base["players"],
            "weeks": [_fantasy_with_points(team, w, s) for w in sorted(s["weeks"], reverse=True) if (team := _fantasy.team_for(mine, w))],
            **{k: _pred.standing(t, me) for k, t in s["tables"].items()},
            "groups": [{"code": g["code"], "name": g["name"], **{k: _pred.standing(t, me, g["players"]) for k, t in s["tables"].items()}} for g in _pred.groups_of(db, me)]}


@app.get("/api/fantasy/me")
def my_fantasy(request: Request, x_player: str = Header(default=""), league: str = Query(default=_fantasy.LEAGUE, max_length=4)):
    _rate_limit(request, "fantasy-read", 120, 60)
    return _fantasy_mine(_player(x_player), _fantasy_league(league))


class FantasyTeam(BaseModel):
    players: List[int] = Field(min_length=11, max_length=11)
    captain: int


@app.post("/api/fantasy")
def save_fantasy_team(payload: FantasyTeam, request: Request, x_player: str = Header(default=""), league: str = Query(default=_fantasy.LEAGUE, max_length=4)):
    """Save a team in a league's game. It counts from the first week that has not started."""
    _rate_limit(request, "fantasy", 60, 60)
    _rate_limit(request, "fantasy-day", PREDICTIONS_PER_ADDRESS, 86400)
    me, game = _player(x_player), _fantasy_league(league)
    if not _fantasy.about(db, game)["open"]:
        raise HTTPException(status_code=409, detail="The game is not open yet.")
    s, team = _fantasy_state(game), payload.model_dump()
    mine = _fantasy.team_of(db, s["season"], me, game)
    try:
        if not mine and len(_fantasy.teams(db, s["season"], game)) >= FANTASY_FANS:
            raise _pred.Refused("The game is full for this season.")
        _fantasy.check(team, s["rows"], s["clubs"], mine[max(mine)] if mine else None, _fantasy.team_for(mine, s["locked"]) if s["locked"] else None)
    except _pred.Refused as e:
        _refuse(e)
    _fantasy.save(db, s["season"], me, _fantasy.after(s["locked"]) if s["locked"] else "", team, game)
    return _fantasy_mine(me, game)


def _fantasy_in_group(people: list, me: str, league: str) -> dict:
    """The tables of a group in a league's game: this season's and that of the last week, best first. `team`: somebody's can be
    looked at."""
    s, fans = _fantasy_state(league), [p["player"] for p in people]
    has = {p["player"]: bool(s["locked"] and _fantasy.team_for(_fantasy.team_of(db, s["season"], p["player"], league), s["locked"])) for p in people}
    rows = lambda t: sorted(({"n": p["n"], "nick": p["nick"], **({"me": True} if p["player"] == me else {}), "team": has[p["player"]], **_pred.standing(t, p["player"], fans)} for p in people),
                            key=lambda r: (r["place"], r["nick"].casefold()))
    return {**{k: rows(t) for k, t in s["tables"].items()}, "days": s["days"].get(s["locked"])}


@app.get("/api/fantasy/groups/{code}/{n}")
def fantasy_team_in_group(code: str, n: int, request: Request, x_player: str = Header(default=""), league: str = Query(default=_fantasy.LEAGUE, max_length=4)):
    """The team that somebody in my group has in the week that started last. Before a week starts nobody sees another's team."""
    _rate_limit(request, "fantasy-read", 120, 60)
    game = _fantasy_league(league)
    me, g, s = _player(x_player), _group_or_404(request, code), _fantasy_state(game)
    person = next((p for p in g["people"] if p["n"] == n), None) if any(p["player"] == me for p in g["people"]) else None
    team = person and s["locked"] and _fantasy.team_for(_fantasy.team_of(db, s["season"], person["player"], game), s["locked"])
    if not team:
        raise HTTPException(status_code=404, detail="No team to show.")
    return {"nick": person["nick"], **_fantasy_with_points(team, s["locked"], s)}


# The admin's side: who is in the game, where he plays and what he costs.
def _fantasy_take_in(league: str):
    """Everybody of the league whose profile says where he plays is in its game. Who was taken out of it stays out."""
    known, words = {r["player_id"] for r in _fantasy.players(db, league).values()}, {word: pos for pos, word in _fantasy.WORDS.items()}
    new = [{"club": p["team_name"], "name": p["player_name"], "player_id": pid, "pos": words[p["position"]], "by_hand": 0, "inside": 1}
           for pid, p in _pp.load_profiles().items() if p["league_short"] == league and p["position"] in words and pid not in known]
    if new:
        _fantasy.put(db, _fantasy_priced(new, league), league)


def _fantasy_profile_saved(old: str, pid: str, league: str):
    """Somebody's profile was corrected: the league's game takes over the name and the position."""
    row, p = next((r for r in _fantasy.players(db, league).values() if r["player_id"] in (old, pid)), None), _pp.load_profiles().get(pid) or {}
    pos = next((pos for pos, word in _fantasy.WORDS.items() if word == p.get("position")), "")
    if not row:
        _fantasy_take_in(league)
    elif p and (row["name"], row["player_id"], row["pos"]) != (p["player_name"], pid, pos or row["pos"]):
        _fantasy.put(db, _fantasy_priced([{**row, "name": p["player_name"], "player_id": pid, "pos": pos or row["pos"]}], league), league)


def _fantasy_missing(league: str) -> str:
    """What a league's game still needs before it can open, "" when it can."""
    clubs = _fantasy_clubs(league)
    rows = [r for r in _fantasy.players(db, league).values() if r["inside"] and r["club"] in clubs]
    have, plays = collections.Counter(r["pos"] for r in rows), len({r["club"] for r in rows})
    short = [f"{least} {_fantasy.WORDS[pos].lower()}s (now {have[pos]})" for pos, least in _fantasy.ENOUGH.items() if have[pos] < least]
    short += [f"players of {_fantasy.ENOUGH_CLUBS} clubs (now {plays})"] if plays < _fantasy.ENOUGH_CLUBS else []
    return f"To open, the game needs at least {', '.join(short)}." if short else ""


@app.get("/api/admin/fantasy")
def admin_fantasy(x_admin_token: str = Header(default=""), game: str = Query(default=_fantasy.LEAGUE, max_length=4)):
    """How a league's game stands, and its clubs. The clubs of the league below can be prepared: two of them come up.
    `leaving`: the last two of a season that is over, while its table still says who plays."""
    _admin_only(x_admin_token)
    game = _fantasy_league(game)
    _fantasy_take_in(game)
    about, inside, table = _fantasy.about(db, game), _fantasy_clubs(game), [r["team"] for r in _fantasy_table(game)]
    count = collections.Counter(r["club"] for r in _fantasy.players(db, game).values() if r["inside"])
    lower = _FANTASY_BELOW.get(game, "")
    below = [r["team"] for b in cache["standings"].values() if lower and b.get("short") == lower for r in b.get("standings") or [] if r.get("team") and not r.get("is_placeholder")]
    clubs = [*((c, game) for c in table), *((c, lower or game) for c in dict.fromkeys([*(c for c in inside if c not in table), *below]))]
    pos = collections.Counter(r["pos"] for r in _fantasy.players(db, game).values() if r["inside"] and r["club"] in inside)
    season = about["season"] or _fantasy_season(game)
    return {"game": game, "league": LEAGUES_BY_SHORT[game]["name"], "open": about["open"], "season": season, "leaving": [c for c in table[-2:] if c in inside] if season > _year_of(game) else [],
            "new_season": _fantasy_season(game) if about["season"] and about["season"] < _fantasy_season(game) else "",
            "missing": _fantasy_missing(game), "fans": len(_fantasy.teams(db, about["season"], game)), "players": {p: pos[p] for p in _fantasy.WORDS},
            "clubs": [{"club": c, "league": lg, "inside": c in inside, "players": count[c]} for c, lg in clubs]}


class FantasyDecision(BaseModel):
    game: str = Field(default=_fantasy.LEAGUE, max_length=4)  # the league whose game this is for
    open: Optional[bool] = None
    club: str = Field(default="", max_length=120)
    inside: bool = True
    new_season: bool = False


@app.post("/api/admin/fantasy")
def admin_change_fantasy(payload: FantasyDecision, x_admin_token: str = Header(default="")):
    """Open or close a league's game, take a club in or out, or start the next season (everybody picks a new team, at new
    prices)."""
    _admin_only(x_admin_token)
    game = _fantasy_league(payload.game)
    about = _fantasy.about(db, game)
    if payload.club:  # kept only where the table does not say the same, so that a new season's table changes the clubs by itself
        others = {c: inside for c, inside in about["clubs"].items() if c != payload.club}
        _fantasy.decide(db, game, clubs=others if payload.inside == any(r["team"] == payload.club for r in _fantasy_table(game)) else {**others, payload.club: payload.inside})
    if payload.open and (missing := _fantasy_missing(game)):
        raise HTTPException(status_code=400, detail=missing)
    if payload.open is not None:
        _fantasy.decide(db, game, open=payload.open, season=about["season"] or _fantasy_season(game))
    if payload.new_season and about["season"] < _fantasy_season(game):
        _fantasy.decide(db, game, season=_fantasy_season(game), clubs={c: True for c, inside in about["clubs"].items() if inside})
        _fantasy.put(db, _fantasy_priced([{**r, "by_hand": 0} for r in _fantasy.players(db, game).values()], game), game)
    return admin_fantasy(x_admin_token, game)


@app.get("/api/admin/fantasy/players")
def admin_fantasy_players(club: str = Query(max_length=120), league: str = Query(default=_fantasy.LEAGUE, max_length=10), x_admin_token: str = Header(default=""),
                          game: str = Query(default=_fantasy.LEAGUE, max_length=4)):
    """Everybody the app knows at a club, with what the game says of him. `listed`: the season KHU last named him for the club,
    when that is not this one; `now_at`: his new club, by KHU's lists; `keeper`: he kept goal for Kenya, by FIH's line-ups."""
    _admin_only(x_admin_token)
    game = _fantasy_league(game)
    _fantasy_take_in(game)
    keepers = {p["khu"] for e in _kenya_events() for p in e.get("squad") or [] if p.get("gk") and p.get("khu")}
    rows, recs, season = [r for r in _fantasy.players(db, game).values() if r["club"] == club], _player_records(), _year_of(league)
    pairs, others = _club_players(club, league, recs)
    out, seen_rows = [], set()
    for seen, mine in pairs + [(None, [r]) for r in others]:
        rec = _record_of(seen, mine) if seen else mine[0]
        ids = {rec["player_id"], *(r["player_id"] for r in mine), *(seen["person"]["ids"] if seen else ())}
        row = next((r for r in rows if r["player_id"] in ids), None)
        seen_rows.add(row and row["n"])
        listed = seen["season"] if seen else ""
        out.append({**({"keeper": True} if seen and any(keepers & r["pages"] for r in seen["person"]["rows"]) else {}), "id": rec["player_id"], "name": rec["player_name"], "jersey": rec["jersey"], "goals": rec["goals"], "listed": "" if listed == season else listed,
                    "now_at": next((r["club"] for r in seen["person"]["rows"] if r["season"] == season and r["club"] != seen["club"]), "") if seen and listed != season else "", **_fantasy_shown(row)})
    out += [{"id": r["player_id"], "name": r["name"], "jersey": None, "goals": 0, "listed": "", "now_at": "", **_fantasy_shown(r)} for r in rows if r["n"] not in seen_rows]
    return {"players": sorted(out, key=lambda p: (p["listed"] != "" and not p.get("inside"), p["name"].lower()))}


def _fantasy_shown(row: dict) -> dict:
    return {k: row[k] for k in ("n", "pos", "price", "by_hand", "last", "inside")} if row else {}


class FantasyPlayer(BaseModel):
    club: str = Field(min_length=1, max_length=120)
    name: str = Field(min_length=1, max_length=80)
    id: str = Field(default="", max_length=12)
    n: int = 0
    pos: str = Field(max_length=3)  # "": out of the game
    price: Optional[float] = Field(default=None, ge=_fantasy.LEAST / 10, le=_fantasy.MOST / 10)  # in millions; None: as it is, or worked out
    new: bool = False               # on no list yet: he gets a profile, in this league
    league: str = Field(default=_fantasy.LEAGUE, max_length=10)
    game: str = Field(default=_fantasy.LEAGUE, max_length=4)  # the league whose game this is for


@app.post("/api/admin/fantasy/players")
def admin_save_fantasy_player(payload: FantasyPlayer, x_admin_token: str = Header(default="")):
    """Put a player in the game, change his position or price, or take him out."""
    _admin_only(x_admin_token)
    game = _fantasy_league(payload.game)
    name, rows = " ".join(payload.name.split()), _fantasy.players(db, game)
    row, pid = rows.get(payload.n) or next((r for r in rows.values() if payload.id and r["player_id"] == payload.id), None), payload.id
    if payload.pos not in ("", *_fantasy.WORDS) or not (row or payload.pos and (payload.new or re.fullmatch(r"[0-9a-f]{12}", pid))):
        raise HTTPException(status_code=422, detail="Choose a player and a position: GK, DEF, MID or FWD.")
    if payload.new:
        if payload.league not in LEAGUES_BY_SHORT:
            raise HTTPException(status_code=400, detail="Unknown league.")
        if any(p["name"].lower() == name.lower() for p in admin_fantasy_players(payload.club, payload.league, x_admin_token, game)["players"]):
            raise HTTPException(status_code=400, detail=f"{name} is in this club's list already.")
        pid = _pp.save_profile(payload.league, payload.club, name, None, _fantasy.WORDS[payload.pos], "", False, "", by="Admin")
        _plists.set_hidden(db, pid, False)
        _search_list.cache_clear()
    row = dict(row or {"club": payload.club, "name": _pp.tidy_name(name), "player_id": pid, "by_hand": 0, "price": 0, "last": None})
    row.update({"inside": 1, "pos": payload.pos} if payload.pos else {"inside": 0})
    if payload.price is not None:
        row.update(price=round(payload.price * 10), by_hand=1)
    saved = _fantasy.put(db, _fantasy_priced([row], game), game)[0]
    if payload.pos:
        _pp.set_position(saved["player_id"], _fantasy.WORDS[payload.pos])
    return _fantasy_shown(saved)


# ── Alerts that are about no game (news_push.py) ──
def _news_alerts_job():
    """The round-up and KHU's posts, soon after they are out."""
    now = _kenya_time()
    if now.hour not in news_push.HOURS:
        return
    try:
        rows = db.list_roundups(published_only=True, limit=1)
        news_push.roundup(_roundup_view(rows[0]) if rows else None, now)
        news_push.khu(_knews.shown(db), now)
    except Exception as e:  # noqa: BLE001: no alert may stop the scheduler
        logger.warning(f"News alerts: {type(e).__name__}: {e}")


def _evening_alerts_job():
    """New highlights, games to predict from tomorrow, and on Wednesdays players at new clubs."""
    now = _kenya_time()
    for work in (lambda: news_push.videos(_hv.latest(db), now),
                 lambda: news_push.predict([(_parse_match_date(m["date"]), m["home_team"], m["away_team"]) for m in _to_predict(now).values()], now),
                 lambda: now.weekday() == 2 and news_push.moves([m for year in {lg["year"] for lg in LEAGUES.values()} for m in _plists.moves(db, year)])):
        try:
            work()
        except Exception as e:  # noqa: BLE001
            logger.warning(f"Evening alerts: {type(e).__name__}: {e}")


scheduler.add_job(_weather_job, "interval", minutes=17, jitter=300, id="weather", replace_existing=True, max_instances=1, coalesce=True)  # never at a fixed minute
scheduler.add_job(_news_alerts_job, "interval", minutes=20, id="news_alerts", replace_existing=True, max_instances=1, coalesce=True)
scheduler.add_job(_evening_alerts_job, "cron", hour=18, minute=10, timezone="Africa/Nairobi", id="evening_alerts", replace_existing=True,
                  max_instances=1, coalesce=True, misfire_grace_time=3600)
scheduler.add_job(_predictions_job, "interval", seconds=60, id="predictions", replace_existing=True, max_instances=1, coalesce=True)


def _games_with_friends_tidy():
    today = _seo_today()
    _fantasy.tidy(db, today)
    busy = {fan for game in _fantasy.LEAGUES if (season := _fantasy.about(db, game)["season"]) for fan in _fantasy.teams(db, season, game)}
    _pred.tidy(db, today, busy=busy)


scheduler.add_job(_games_with_friends_tidy, "interval", hours=24, id="predictions_tidy", replace_existing=True, max_instances=1,
                  coalesce=True, next_run_time=datetime.now() + timedelta(minutes=14))


@app.get("/api/match")
def get_match_detail(url: str, request: Request):
    """
    Fetch a single match's detail page (date, venue, teams, score).
    'url' comes from the 'match_url' field already present in fixtures/results
    data — never guessed or constructed.
    """
    _rate_limit(request, "match", 60, 60)
    page = _match_page(url)
    return {**page, **_ballot(url, _league_game(url) or page), **({"now": int(time.time())} if page.get("clock") else {})}


def _match_page(url: str) -> dict:
    own = _mplan.is_own(url)  # a game KHU has, or had, no page for
    if not (own or _is_khu_image_url(url)) or len(url) > 500:  # host check (works for any KHU page URL)
        raise HTTPException(status_code=400, detail="Invalid match URL — must be a kenyahockeyunion.org link")
    # Only fetch pages we already know are matches (from the cached fixtures/
    # results). Otherwise anyone could use this endpoint to make our server
    # request any URL on KHU's site, over and over.
    key, listed = _listed(url)
    if not listed:
        saved = _saved_match(url)
        if not saved:
            raise HTTPException(status_code=404, detail="Unknown match.")
        return saved
    listed = {**listed, "is_live": key == "live"}
    if own and listed.get("match_url"):
        url = listed["match_url"]
    if not listed.get("match_url") or listed.get("source") == "ground":  # nothing to read at KHU, or not yet
        return _enrich_match_detail(listed, url)

    data, at = _match_cache.get(url) or (None, 0)
    age = time.time() - at
    # A live match is fetched again after seconds: everybody who opens it in between gets the same page. While somebody
    # else fetches it, the last one: our own lists can be two minutes behind, and the score would jump back and forth.
    if not data or age >= (LIVE_MATCH_TTL if data.get("is_live") else _match_cache_ttl(data)):
        data = _ask_match_page(url) or (data if age < MATCH_RETRY_SECONDS else None)
    if data:
        return _enrich_match_detail(data, url)
    # No page from KHU: a played game is in our own record, and any other is in our lists
    return (None if listed["is_live"] else _saved_match(url)) or _enrich_match_detail(listed, url)


_MATCH_TURNS = _Turns(at_once=6, a_minute=60)
_match_asked: dict = {}         # match_url -> when a fetch began that has not brought its page (yet)
MATCH_RETRY_SECONDS = 60        # that long nobody else makes us fetch the same page


def _ask_match_page(url: str):
    """The match's page, fetched from KHU now, or None: KHU does not give it, it is being fetched or just failed, KHU
    is blocking us, or visitors have asked for enough pages for now."""
    if time.time() - _match_asked.get(url, 0) < MATCH_RETRY_SECONDS or _khu_blocks_us() or not _MATCH_TURNS.take():
        return None
    try:
        _cache_put(_match_asked, url, time.time())
        data = scrape_match_detail(url)
        if data.get("error"):
            return None
        _cache_put(_match_cache, url, (data, time.time()))
        _match_asked.pop(url, None)
        return data
    except Exception as e:  # noqa: BLE001 - a page we cannot make sense of must not keep the game from opening
        logger.error("Match page not read: %s: %s", type(e).__name__, str(e)[:200])
        return None
    finally:
        _MATCH_TURNS.done()


LIVE_MATCH_TTL = 15             # seconds, as long as the Worker keeps it
FINISHED_MATCH_TTL = 6 * 3600   # a finished match's page never changes; keep it far longer than an upcoming one
MATCH_WARM_RESULTS = 16         # newest results whose pages are fetched ahead of time
MATCH_WARM_FIXTURES = 8         # and the next fixtures
MATCH_WARM_GAP_S = 1.5          # pause between pages, to be gentle on KHU's site


def _match_cache_ttl(d: dict) -> int:
    finished = d.get("home_score") is not None and d.get("away_score") is not None and not d.get("is_live")
    return FINISHED_MATCH_TTL if finished else TEAM_CACHE_TTL


def _warm_match_pages():
    """Fetch the pages of the newest results and next fixtures before anyone taps them, so a match
    opens at once instead of waiting on KHU's (slow) site. Skips pages already kept and live games."""
    fr = cache.get("fixtures_results") or {}
    newest = sorted((m for m in fr.get("results", []) or [] if m.get("match_url")),
                    key=lambda m: _parse_match_date(m.get("date", "")), reverse=True)[:MATCH_WARM_RESULTS]
    soonest = sorted((m for m in fr.get("fixtures", []) or [] if m.get("match_url")),
                     key=lambda m: _parse_match_date(m.get("date", "")))[:MATCH_WARM_FIXTURES]
    fetched = 0
    for m in newest + soonest:
        url = m["match_url"]
        if not _is_khu_image_url(url) or len(url) > 500:
            continue
        hit = _match_cache.get(url)
        if hit and time.time() - hit[1] < _match_cache_ttl(hit[0]) * 0.8:
            continue
        try:
            data = scrape_match_detail(url)
        except Exception as e:  # noqa: BLE001 - warming is a nicety; never let it break anything
            logger.warning("Match page warm-up failed: %s", type(e).__name__)
            continue
        if not data.get("error") and not data.get("is_live"):
            _cache_put(_match_cache, url, (data, time.time()))
            fetched += 1
        time.sleep(MATCH_WARM_GAP_S)
    if fetched:
        logger.info("Match pages fetched ahead of time: %d", fetched)
    return fetched


scheduler.add_job(_warm_match_pages, "interval", minutes=30, id="match_warm", replace_existing=True,
                  max_instances=1, coalesce=True, next_run_time=datetime.now() + timedelta(minutes=2))
