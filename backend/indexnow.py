"""Tells Bing which public pages are new or have changed, using IndexNow (https://www.indexnow.org/documentation).

Why: ChatGPT's web search draws on Bing, and in December 2026 it did not know KHU Live existed. Google does not
take part in IndexNow; it reads the sitemap as before.

Once an hour the sitemap's pages and dates are compared with what was last sent, and only the difference goes out.
The key is public by design. It only proves the site is ours, because the same text is served at
https://khulive.co.ke/<key>.txt (frontend/khu-frontend/public/). The job runs on Render only, so tests and laptops
never announce anything."""
import logging
import requests

log = logging.getLogger("indexnow")
HOST = "khulive.co.ke"
PUBLIC_KEY = "58134ec0cd40e85c323180d602d88cde"  # gitleaks:allow (public on purpose, see above)
ENDPOINT = "https://api.indexnow.org/indexnow"
MAX_URLS = 500  # the protocol allows 10,000; the whole site is about 110


def changed(urls: list, sent: dict) -> list:
    """[(path, day)] for pages never sent, or whose date moved since. urls: sitemap rows (path, changefreq,
    priority[, lastmod]). sent: path -> day. A page without a date is sent once."""
    out = []
    for path, _freq, _priority, *rest in urls:
        day = (rest[0] if rest else None) or ""
        if path not in sent or (day and day != sent[path]):
            out.append((path, day))
    return out[:MAX_URLS]


def post(paths: list, http=requests) -> int:
    body = {"host": HOST, "key": PUBLIC_KEY, "keyLocation": f"https://{HOST}/{PUBLIC_KEY}.txt",
            "urlList": [f"https://{HOST}{p}" for p in paths]}
    return http.post(ENDPOINT, json=body, headers={"Content-Type": "application/json; charset=utf-8"}, timeout=15).status_code


def run_once(urls: list, db, http=requests) -> dict:
    """Send what changed. Pages count as sent only when the service took them (200, or 202 while it checks the key);
    after any other answer they are simply tried again next hour."""
    todo = changed(urls, db.indexnow_sent())
    if not todo:
        return {"sent": 0, "status": None}
    status = post([p for p, _ in todo], http)
    if status not in (200, 202):
        log.warning("IndexNow answered %s; %s pages will be tried again", status, len(todo))
        return {"sent": 0, "status": status}
    db.save_indexnow_sent(todo)
    log.info("IndexNow: told Bing about %s pages (%s)", len(todo), status)
    return {"sent": len(todo), "status": status}
