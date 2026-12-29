// Runs after `vite build` (npm run build). Draws the home page, so that it already has the latest scores in it
// before the app has loaded. The whole idea is explained in docs/HOME_PAGE.md. Three steps:
//   1. bundle home/function.js, which draws the page, into .home/ (one file plus the built index.html);
//   2. put the plain version (heading, text, links) into build/index.html, for anyone serving that folder;
//   3. write .vercel/output, the finished site in Vercel's own format: the same files as build/, except that "/" is the
//      drawn page. Vercel keeps that page, serves it like a file, and has it redrawn in the background.
import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath, pathToFileURL } from "node:url";
import { build } from "vite";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const at = (...p) => path.join(ROOT, ...p);
const REFRESH_S = 600; // redraw at most every 10 minutes, and only while people are visiting

// The address the app fetches scores from, and whether its pictures come through the website, out of the file that sets both
// for the browser.
const browser = { window: {} };
vm.runInNewContext(fs.readFileSync(at("public/edge-config.js"), "utf8"), browser);
const apiBase = browser.window.KHU_EDGE?.apiBase || process.env.REACT_APP_API_URL || "https://khu-backend.onrender.com";

// 1. The program that draws the page.
await build({
  root: ROOT,
  logLevel: "warn",
  define: { "process.env.REACT_APP_API_URL": JSON.stringify(apiBase), "process.env.REACT_APP_SITE_READS": JSON.stringify(browser.window.KHU_EDGE?.siteReads ? "1" : ""), "process.env.NODE_ENV": JSON.stringify("production") },
  ssr: { noExternal: true },
  build: {
    ssr: at("home/function.js"), outDir: at(".home"), emptyOutDir: true, copyPublicDir: false, target: "node22", minify: false,
    rollupOptions: { output: { entryFileNames: "index.mjs", codeSplitting: false } },
  },
});
fs.copyFileSync(at("build/index.html"), at(".home/shell.html"));
const { firstPage, plainPage, PAGE_HEADERS } = await import(pathToFileURL(at(".home/index.mjs")));

// 2. The plain page.
const plain = plainPage(fs.readFileSync(at(".home/shell.html"), "utf8"));
fs.writeFileSync(at("build/index.html"), plain);

// 3. The site for Vercel. Until the first redraw, "/" is the page as it is right now; only Vercel's own builds fetch the scores for it.
const now = process.env.VERCEL ? await firstPage() : { html: plain, drawn: false, why: "not a Vercel build" };
const out = at(".vercel/output");
const fn = path.join(out, "functions");
fs.rmSync(out, { recursive: true, force: true });
fs.cpSync(at("build"), path.join(out, "static"), { recursive: true });
fs.rmSync(path.join(out, "static/index.html")); // or "/" would be this file
fs.cpSync(at(".home"), path.join(fn, "home-page.func"), { recursive: true });
const write = (file, data) => fs.writeFileSync(file, typeof data === "string" ? data : JSON.stringify(data, null, 2));
write(path.join(fn, "home-page.func/.vc-config.json"), {
  runtime: `nodejs${process.versions.node.split(".")[0]}.x`, handler: "index.mjs", launcherType: "Nodejs", maxDuration: 30,
});
write(path.join(fn, "home-page.prerender-config.json"), {
  expiration: REFRESH_S,
  allowQuery: [], // "/?utm_source=…" is the same page
  fallback: "home-page.prerender-fallback.html", initialHeaders: PAGE_HEADERS, initialStatus: 200,
});
write(path.join(fn, "home-page.prerender-fallback.html"), now.html);
// The headers and page addresses in vercel.json are added to these by Vercel.
write(path.join(out, "config.json"), { version: 3, routes: [{ src: "^/(?:index\\.html)?$", dest: "/home-page" }, { handle: "filesystem" }] });

console.log(`home page: ${now.drawn ? "drawn with the latest scores" : `plain (${now.why})`}, ${Math.round(now.html.length / 1024)} KB; scores from ${apiBase}`);
