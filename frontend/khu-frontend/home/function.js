// The home page's own small server on Vercel (docs/HOME_PAGE.md). Vercel keeps the page it returns and gives that to
// every visitor straight away; at most every few minutes it calls this again in the background for a newer one.
// An error here therefore never reaches a visitor: the last good page stays up until the next try.
import fs from "node:fs";
import { gather } from "./gather";
import { homePage, plainPage } from "./page";

export { plainPage };

process.env.TZ = "Africa/Nairobi"; // match days and times are Kenyan

const shell = () => fs.readFileSync(new URL("./shell.html", import.meta.url), "utf8");

export const PAGE_HEADERS = {
  "Content-Type": "text/html; charset=utf-8",
  "Cache-Control": "public, max-age=0, must-revalidate",
};

/** For the build: the page as it is now, or the plain one if the scores can't be fetched. */
export async function firstPage() {
  try { return { html: homePage(shell(), await gather()), drawn: true }; }
  catch (e) { return { html: plainPage(shell()), drawn: false, why: e.message }; }
}

export default async function handler(req, res) {
  if (req.method !== "GET" && req.method !== "HEAD") {
    res.writeHead(405, { Allow: "GET, HEAD" });
    res.end();
    return;
  }
  try {
    const html = homePage(shell(), await gather());
    res.writeHead(200, PAGE_HEADERS);
    res.end(html);
  } catch (e) {
    console.error("home page not refreshed:", e.message);
    res.writeHead(503, { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" });
    res.end("The home page could not be refreshed just now.");
  }
}
