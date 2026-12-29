import { spots, twoLines, idOf } from "./eleven";
import { INK, W, heading, write } from "./poster";
import { roundRect } from "./shareCard";

/** The picture of a team somebody picked: [{alt, draw, logos, plain}], drawn by poster(). */

const M = 1000 / 55, GOAL = 1500, TOP = 330; // a pitch 55 m wide seen from above, our goal at the bottom

function pitch(ctx) {
  ctx.save();
  ctx.beginPath(); ctx.rect(0, TOP, W, GOAL + 40 - TOP); ctx.clip();
  ctx.translate(W / 2, GOAL);
  ctx.strokeStyle = ctx.fillStyle = "rgba(255,255,255,.13)"; ctx.lineWidth = 6;
  const line = (x1, y1, x2, y2) => { ctx.beginPath(); ctx.moveTo(x1 * M, -y1 * M); ctx.lineTo(x2 * M, -y2 * M); ctx.stroke(); };
  const circle = (r) => { ctx.beginPath(); ctx.arc(-1.83 * M, 0, r * M, -Math.PI, -Math.PI / 2); ctx.arc(1.83 * M, 0, r * M, -Math.PI / 2, 0); ctx.stroke(); };
  line(-27.5, 0, 27.5, 0); line(-27.5, 0, -27.5, 70); line(27.5, 0, 27.5, 70); line(-27.5, 22.9, 27.5, 22.9); line(-27.5, 45.7, 27.5, 45.7);
  circle(14.63);
  ctx.setLineDash([24, 34]); circle(19.63); ctx.setLineDash([]);
  ctx.strokeRect(-1.83 * M, 0, 3.66 * M, 1.2 * M);
  ctx.beginPath(); ctx.arc(0, -6.4 * M, 9, 0, 2 * Math.PI); ctx.fill();
  ctx.restore();
}

/** A round photo or crest, or a shirt with the number or first letters. */
function shirt(ctx, img, p, x, y, r, keeper) {
  ctx.save();
  ctx.beginPath(); ctx.arc(x, y, r, 0, 2 * Math.PI);
  ctx.fillStyle = keeper ? INK.amber : INK.white; ctx.fill();
  if (img?.width) {
    ctx.beginPath(); ctx.arc(x, y, r - 5, 0, 2 * Math.PI); ctx.clip();
    const fit = p.photo ? Math.max : Math.min, room = p.photo ? 2 * r : 1.36 * r, k = fit(room / img.width, room / img.height), w = img.width * k, h = img.height * k;
    ctx.drawImage(img, x - w / 2, p.photo ? y - r : y - h / 2, w, h); // a face is near the top of a photo
  } else {
    write(ctx, p.no ?? twoLines(p.name).map((n) => n[0] || "").join("").toUpperCase(), x, y + r * 0.36, { size: r * 1.05, align: "center", color: INK.bg });
  }
  ctx.restore();
}

/** title: "My eleven"; name: the club's or national team's; about: a line under it; crest: its address; picture: player -> address of a photo or crest, or "". */
export function elevenCard({ team, title, name, about, crest, picture }) {
  const at = spots(team.shape);
  const logos = { "": crest, ...Object.fromEntries(team.places.filter(Boolean).map((p) => [idOf(p), picture(p)]).filter(([, src]) => src)) };
  return {
    logos, plain: true,
    alt: `${title}, ${name}, ${team.shape}: ${team.places.filter(Boolean).map((p) => p.name + (idOf(p) === team.captain ? " (captain)" : "")).join(", ")}.${team.bench.length ? ` Substitutes: ${team.bench.map((p) => p.name).join(", ")}.` : ""}`,
    draw: (ctx, images) => {
      pitch(ctx);
      heading(ctx, images[""], name, about, 262);
      write(ctx, title, 60, 160, { size: 112, color: INK.amber, max: W - 120 });
      const r = 58, max = Math.max(...team.shape.split("-").map(Number)) > 4 ? 186 : 226;
      team.places.forEach((p, i) => {
        if (!p) return;
        const x = 40 + at[i].x * 1000, y = 310 + at[i].y * 1180, [first, last] = twoLines(p.name), captain = idOf(p) === team.captain;
        shirt(ctx, images[idOf(p)], p, x, y, r, i === 0);
        if (captain) {
          ctx.fillStyle = INK.amber; roundRect(ctx, x + r - 26, y - r - 6, 44, 44, 10); ctx.fill();
          write(ctx, "C", x + r - 4, y - r + 28, { size: 38, align: "center", color: INK.bg });
        }
        write(ctx, first, x, y + r + 32, { size: 32, weight: 700, align: "center", color: INK.soft, max });
        write(ctx, last, x, y + r + (first ? 72 : 44), { size: 44, align: "center", max });
      });
      if (team.bench.length) {
        write(ctx, "Substitutes", 60, 1590, { size: 40, color: INK.amber });
        write(ctx, team.bench.map((p) => p.name).join(", "), 60, 1638, { font: "txt", size: 34, max: W - 120, lines: 3, lead: 1.32 });
      }
    },
  };
}
