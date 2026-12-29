import fs from "node:fs";
import path from "node:path";
import { parseHash } from "./utils/tabHash";

// What a phone shows of the installed app: its icons, the pictures while installing, the shortcuts behind a long press.
const PUBLIC = path.resolve(__dirname, "../public");
const m = JSON.parse(fs.readFileSync(path.join(PUBLIC, "manifest.json"), "utf8"));

/** [width, height] of a PNG or WebP (VP8) file. */
function sizeOf(file) {
  const b = fs.readFileSync(path.join(PUBLIC, file));
  if (b.toString("latin1", 1, 4) === "PNG") return [b.readUInt32BE(16), b.readUInt32BE(20)];
  const kind = b.toString("latin1", 12, 16);
  if (kind === "VP8 ") return [b.readUInt16LE(26) & 0x3fff, b.readUInt16LE(28) & 0x3fff];
  if (kind === "VP8X") return [b.readUIntLE(24, 3) + 1, b.readUIntLE(27, 3) + 1];
  throw new Error(`${file}: ${kind}`);
}

describe("the installed app", () => {
  it("has every icon and picture its manifest names, in the size it says", () => {
    const all = [...m.icons, ...m.screenshots, ...m.shortcuts.flatMap((s) => s.icons)];
    expect(all.length).toBeGreaterThan(10);
    for (const x of all) expect(`${x.src} ${sizeOf(x.src).join("x")}`).toBe(`${x.src} ${x.sizes}`);
  });

  it("shows its pictures while it is installed: all of one shape, each with words for those who cannot see it", () => {
    expect(new Set(m.screenshots.map((s) => s.sizes)).size).toBe(1);
    expect(m.screenshots.every((s) => s.form_factor === "narrow" && s.label.length > 10)).toBe(true);
  });

  it("does not offer itself to somebody who has it", () => {
    const css = fs.readFileSync(path.resolve(__dirname, "App.css"), "utf8"), foot = fs.readFileSync(path.resolve(__dirname, "components/ConsentBanner.jsx"), "utf8");
    expect(css).toMatch(/@media \(display-mode:standalone\)\{ \.only-in-browser\{ display:none; \} \}/);
    expect(foot).toContain('className="only-in-browser" href="/install.html"');
  });

  it("opens its shortcuts at the right place", () => {
    const at = Object.fromEntries(m.shortcuts.map((s) => [s.name, parseHash(s.url.slice(1))]));
    expect([at.Fixtures.tab, at.Results.tab, at.Table.tab]).toEqual(["fixtures", "results", "table"]);
    expect(at.Following.overlay).toMatchObject({ type: "following" });
  });
});
