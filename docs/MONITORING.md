# Monitoring: get a message when the scraper stalls

The app serves its last good data when KHU's site is slow or blocking, so fans see nothing wrong while the data quietly goes stale. A free outside monitor tells **you**.

## The address to watch

```
https://khu-backend.onrender.com/api/health?strict=1
```

- Normal call (`/api/health`): always answers 200 with details, for humans.
- With `?strict=1`: answers **200** when healthy and **503** when something is wrong, with a plain-English `problems` list. It is 503 when:
  - the circuit breaker is open (scraping paused after repeated failures), or
  - the last successful refresh from KHU is older than 45 minutes (`KHU_HEALTH_MAX_AGE_MINUTES`; never less than two refresh cycles), or
  - no refresh has succeeded an hour after the server started. (For 10 minutes after a restart it stays 200, so a deploy never raises a false alarm.)

Use the Render address directly. It stays open even when `EDGE_KEY` locks the API to the Worker.

## Set it up (UptimeRobot, free, about 3 minutes)

1. Create a free account at uptimerobot.com and turn on its alert e-mail (and the mobile app notifications if you like).
2. **Add New Monitor** → type **HTTP(s)** → friendly name `KHU backend` → URL as above → interval **5 minutes**.
3. Add yourself as the alert contact. UptimeRobot treats any 4xx/5xx answer as "down", which is exactly the 503.
4. Optional second monitor on the frontend address (`https://khu-live-app.vercel.app`) to catch Vercel problems.

Other monitors (Better Stack, Cronitor, a Cloudflare health check) work the same way: alert when the status is not 200.

## When it alerts

1. Open `https://khu-backend.onrender.com/api/health?strict=1` and read `problems`.
2. **Circuit breaker open:** KHU is down or blocking the server. It retries by itself every 5 minutes. Check kenyahockeyunion.org in a browser. If it loads fine for you, look in the Render log for "challenge" or "blocked" lines.
3. **Refresh too old with the breaker closed:** open the Render log and look for errors after the last "Refresh complete" line. Restarting the service (Render → Manual Deploy → Clear cache and deploy, or Restart) is safe.
4. **Not enough data yet after a restart:** wait a few minutes and check again.

Manual results and match corrections keep working while the scraper is stalled, so you can keep tables correct from the admin page in the meantime.


## Automatic tournament feeds (FIH, match centre, highlights)

Three admin-only pages show whether the automatic tournament jobs are working. Open them in a browser while logged in to the admin (they need the admin token):

| Page | Healthy when |
|---|---|
| `/api/admin/fih-feed/status` | `last_ok` is under a minute old during a match day and `last_error` is empty. `feed_changed_at` is when FIH's own data last changed — if fans are behind and this is old, the delay is on FIH's side. `conflicts` lists FIH scores that differ from a score a person entered. |
| `/api/admin/match-centre/status` | `last_error` is empty; `linked_games` grows as games are played. |
| `/api/admin/yt-highlights/status` | `attached` lists videos placed on games; `skipped` lists titles it couldn't place, with the reason. |

They run only on the tournament's dates, so outside those days `last_run` may be old — that is expected. To stop one at once, set `FIH_FEED_ENABLED=0`, `MATCH_CENTRE_ENABLED=0` or `YT_HIGHLIGHTS_ENABLED=0` on Render.
