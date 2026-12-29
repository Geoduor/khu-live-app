import { appLink, drawLogo, ensureFonts, khuCrestUrl, loadImage, roundRect, toBlob, wrapLines } from "./shareCard";

/**
 * poster.js: the dark pictures made to be posted, such as a club's season in numbers. Behind them lies a hockey pitch in
 * thin lines, to scale. The pictures of one set share one pitch: the first has one goal, the last the other.
 */

export const W = 1080, H = 1920; // a WhatsApp Status
export const INK = { bg: "#2E0F13", white: "#FFFFFF", soft: "rgba(255,255,255,.76)", faint: "rgba(255,255,255,.52)", rule: "rgba(255,255,255,.16)", amber: "#F2B84B" };
const FONTS = { num: "'Barlow Condensed', 'Arial Narrow', sans-serif", txt: "Inter, 'Segoe UI', Roboto, sans-serif" };

/**
 * One text. o: size, font ("num" for headings and figures, "txt"), weight, color, align, max (width), lines. A single
 * line that is too long gets smaller, more lines wrap. Gives back the baseline a next line would have.
 */
export function write(ctx, value, x, y, o = {}) {
  const { font = "num", weight = font === "num" ? 800 : 600, color = INK.white, align = "left", max = 0, lines = 1, lead = font === "num" ? 0.98 : 1.3 } = o;
  let size = o.size || 40;
  const set = () => { ctx.font = `${weight} ${size}px ${FONTS[font]}`; };
  set();
  ctx.fillStyle = color; ctx.textAlign = align; ctx.textBaseline = "alphabetic";
  let rows = [String(value)];
  if (max && lines > 1) {
    rows = wrapLines(ctx, value, max, 9);
    while ((rows.length > lines || rows.some((r) => ctx.measureText(r).width > max)) && size > 24) { size *= 0.94; set(); rows = wrapLines(ctx, value, max, 9); }
  } else if (max) while (ctx.measureText(rows[0]).width > max && size > 24) { size *= 0.96; set(); }
  rows.forEach((r, i) => ctx.fillText(r, x, y + i * size * lead));
  return y + rows.length * size * lead;
}

/** The lines of a pitch, 91.4 m long over `length` pixels, seen from `from`. */
function pitch(ctx, h, from, length) {
  const m = length / 91.4;
  ctx.save();
  ctx.translate(-from, h / 2);
  ctx.strokeStyle = ctx.fillStyle = "rgba(255,255,255,.075)"; ctx.lineWidth = 7;
  const line = (x) => { ctx.beginPath(); ctx.moveTo(x, -h); ctx.lineTo(x, h); ctx.stroke(); };
  const circle = (r) => { ctx.beginPath(); ctx.arc(0, -1.83 * m, r * m, -Math.PI / 2, 0); ctx.arc(0, 1.83 * m, r * m, 0, Math.PI / 2); ctx.stroke(); };
  const half = () => {
    line(0); line(22.9 * m); circle(14.63);
    ctx.strokeRect(-1.2 * m, -1.83 * m, 1.2 * m, 3.66 * m);
    ctx.setLineDash([26, 40]); circle(19.63); ctx.setLineDash([]);
    ctx.beginPath(); ctx.arc(6.4 * m, 0, 11, 0, 2 * Math.PI); ctx.fill();
  };
  half();
  line(length / 2);
  ctx.translate(length, 0); ctx.scale(-1, 1);
  half();
  ctx.restore();
}

/** Small crest, name and a line under it at the top of a picture. */
export function heading(ctx, img, name, sub, y = 190) {
  drawLogo(ctx, img, name, 124, y, 116);
  write(ctx, name, 212, y - 2, { size: 64, max: W - 280 });
  write(ctx, sub, 212, y + 44, { font: "txt", size: 32, color: INK.soft, max: W - 280 });
}

function footer(ctx, h, crest) {
  const y = h - 104;
  let x = 72;
  if (crest?.width) { const ch = 70, cw = crest.width * (ch / crest.height); ctx.drawImage(crest, x, y - 50, cw, ch); x += cw + 20; }
  write(ctx, "KHU LIVE", x, y + 4, { size: 56, weight: 900 });
  write(ctx, appLink(), W - 72, y, { font: "txt", size: 38, weight: 700, align: "right" });
  [["#0D0709"], ["#BB0000"], ["#006600"]].forEach(([c], i) => { ctx.fillStyle = c; ctx.fillRect((i * W) / 3, h - 18, W / 3 + 1, 18); });
}

/** A rounded box, a shade lighter than the ground. */
export function box(ctx, x, y, w, h, fill = "rgba(255,255,255,.07)", r = 28) {
  ctx.fillStyle = fill; roundRect(ctx, x, y, w, h, r); ctx.fill();
}

const LOADED = ["700 40px 'Barlow Condensed'", "800 40px 'Barlow Condensed'", "900 40px 'Barlow Condensed'", "600 40px Inter", "700 40px Inter"];

/** The first of some addresses that gives a picture. */
async function firstImage(addresses) {
  for (const src of [addresses].flat().filter(Boolean)) { const img = await loadImage(src); if (img) return img; }
  return null;
}

/** Asks for all crests of a set at once. The pictures are drawn one after the other, and each finds its own on the way. */
export function fetchLogos(cards) {
  cards.forEach(({ logos }) => Object.values(logos || {}).forEach(firstImage));
}

/**
 * One picture. draw(ctx, images): images are those of `logos` (by name: an address, or some to try), loaded. alt: what it
 * says, in words. at/of: its place in a set. plain: without the pitch behind it.
 */
export async function poster({ draw, alt = "", logos = {}, height = H, at = 0, of = 1, plain = false }) {
  await ensureFonts(alt, LOADED);
  const names = Object.keys(logos);
  const [crest, ...found] = await Promise.all([loadImage(khuCrestUrl()), ...names.map((n) => firstImage(logos[n]))]);
  const canvas = document.createElement("canvas");
  canvas.width = W; canvas.height = height;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = INK.bg; ctx.fillRect(0, 0, W, height);
  if (!plain) pitch(ctx, height, at * W - 70, Math.max(of, 3) * W - 140);
  draw(ctx, Object.fromEntries(names.map((n, i) => [n, found[i]])));
  footer(ctx, height, crest);
  return toBlob(canvas);
}
