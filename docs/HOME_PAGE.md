# How the home page arrives with the scores already in it

`https://khulive.co.ke/` used to be an empty page that waited for the app to load, and then for the scores. On a slow
connection that took many seconds, and Google, whose requests for the scores failed, saved a page with only "Getting the
latest scores…" on it.

Now the page is **drawn on the server** with the latest results, the next games, the table leaders and links to every main
page. The app loads after that and takes over. It looks the same before and after, because the server draws it with the
app's own components.

## What happens

1. `npm run build` builds the app as before, then runs `scripts/build-home.mjs`. That script bundles `home/function.js` (the
   small program that draws the page) and writes the finished site to `.vercel/output`, Vercel's own format. Every file, header
   and page address stays the same, except that `/` is now the drawn page.
2. Vercel **keeps** the drawn page and gives it to every visitor straight away, like a file. While people are visiting, it
   has the page drawn again in the background, at most every 10 minutes (`REFRESH_S`).
3. If drawing fails (the API is down, an answer is missing), the program answers 503 and Vercel keeps showing the last good
   page. Visitors never wait for it and never see the error.
4. The page also carries the same scores as JSON (`<script id="first-data">`). `src/api.js` opens the app with them when the
   phone has no saved copy, or an older one. They are short lists (the last matchday, the next one), so the app replaces them
   with the full answer as soon as it arrives, and never saves them over a full copy.

| File | What it does |
| --- | --- |
| `home/gather.js` | asks the API for the scores and shortens them |
| `home/page.jsx` | draws the page, and the plain page used when there are no scores |
| `home/function.js` | the program Vercel runs |
| `scripts/build-home.mjs` | bundles it and writes `.vercel/output` |
| `src/components/WaitScreen.jsx` | the plain page: a heading, links and a short text |
| `src/components/AppLink.jsx` | links that work before the app has loaded, and open the screen in place after |
| `home.test.mjs` | checks all of this offline, after a build |

## Things to know when changing the app

- **The home screen must be drawable without a browser.** Code that runs while drawing it (not in `useEffect` or a click)
  can't use `window`, `document` or `localStorage` directly. Guard it with `typeof window === "undefined"`. `node home.test.mjs`
  fails if it can't be drawn.
- **The small script in `index.html`** sets the theme before the first paint. `vercel.json` allows exactly that script by its
  fingerprint. After changing it, run `npm run build && node home.test.mjs`: the test prints the new fingerprint to put there.
- **Crests load after the app has started** (`TeamLogo.jsx`), so thirty small pictures don't hold up the app on a slow connection.
- **Refreshing more often costs more.** Vercel counts each redraw that changed the page. At 10 minutes even a busy month stays far
  inside the free plan. Going over the free plan pauses the whole account, so think before lowering `REFRESH_S`.

## Checking it on the live site

Open `view-source:https://khulive.co.ke/` and look for a team from the last matchday. The `x-vercel-cache` header says
`HIT` or `STALE` when Vercel answered from its kept copy, and `PRERENDER` right after a new version went live.

To see what the server program reports: Vercel → khu-live-app → Logs → `home-page`.
