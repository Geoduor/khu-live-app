import { useEffect, useRef, useState } from "react";

/**
 * Christmas touches (shown 1 Dec – 6 Jan, see utils/festive.js).
 * Drawn to look hand-made rather than "effect-like": the hat has cloth
 * shading and a fluffy brim, the lights hang from a sagging wire at uneven
 * angles and flicker on their own clocks, and the snow falls in depth
 * layers with soft flakes and a slowly changing breeze.
 */

/** A felt Santa hat that flops over the crest. */
export function SantaHat() {
  return (
    <svg className="santa-hat" viewBox="0 0 72 56" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id="xh-felt" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#e2483c" />
          <stop offset=".55" stopColor="#c62828" />
          <stop offset="1" stopColor="#8e1b1b" />
        </linearGradient>
        <radialGradient id="xh-fur" cx=".4" cy=".35" r=".75">
          <stop offset="0" stopColor="#ffffff" />
          <stop offset=".7" stopColor="#f1f1ee" />
          <stop offset="1" stopColor="#d9d8d2" />
        </radialGradient>
      </defs>
      {/* body: wide at the brim, folding over to the right */}
      <path
        d="M9 41 C 11 26, 20 13, 33 9 C 44 6, 55 9, 60 17 C 63 22, 63 28, 61 33
           C 58 27, 53 24, 48 26 C 45 28, 45 33, 46 41 Z"
        fill="url(#xh-felt)"
      />
      {/* the fold's shadow */}
      <path d="M46 41 C 45 33, 45 28, 48 26 C 52 25, 56 27, 59 31 C 55 29, 51 29, 49 31 C 48 34, 48 38, 49 41 Z"
        fill="#6d1414" opacity=".45" />
      <path d="M22 17 C 28 12, 36 10, 43 11" stroke="#ff8a7a" strokeWidth="1.6" strokeLinecap="round" fill="none" opacity=".45" />
      {/* fluffy brim: a scalloped edge, not a plain bar */}
      <path
        d="M5 42 c 1-4 4-5 6-4 c 1-3 4-4 6-2 c 2-3 5-3 7-1 c 2-3 5-3 7-1 c 2-2 5-2 7 0
           c 2-2 5-2 6 1 c 3 0 5 2 5 5 c 0 3-2 5-5 5 c -1 2-4 3-6 1 c -2 2-5 2-7 0
           c -2 2-5 2-7 0 c -2 2-5 2-7 0 c -2 2-5 1-6-1 c -3 1-6-1-6-4 c 0-1 0-2 0-3 Z"
        fill="url(#xh-fur)"
      />
      {/* pompom: slightly uneven, like real fur */}
      <path d="M62 28 c 3-1 6 1 7 3 c 2 2 1 6-1 7 c -1 3-5 4-7 2 c -3 0-5-3-4-6 c -1-3 2-6 5-6 Z" fill="url(#xh-fur)" />
    </svg>
  );
}

const BULB_COLORS = ["#d93a2b", "#f2b631", "#2f8f4e", "#2f6fd1", "#e8762c"];

/** Small seeded random, so the lights look the same on every visit. */
function seeded(n) {
  const x = Math.sin(n * 9301 + 49297) * 233280;
  return x - Math.floor(x);
}

/**
 * A string of old-style bulbs hanging from a wire that sags between hooks.
 * Each bulb hangs at its own angle and only some flicker, each on its own
 * slow rhythm.
 */
export function FestiveLights() {
  const [w, setW] = useState(() => (typeof window === "undefined" ? 390 : window.innerWidth));
  useEffect(() => {
    const on = () => setW(window.innerWidth);
    window.addEventListener("resize", on);
    return () => window.removeEventListener("resize", on);
  }, []);

  const span = 96; // distance between hooks
  const swags = Math.max(3, Math.round(w / span));
  const step = w / swags;
  const sag = 9;
  const parts = [];
  let wire = "";
  let k = 0;
  for (let i = 0; i < swags; i += 1) {
    const x0 = i * step;
    const x1 = x0 + step;
    const cx = x0 + step / 2;
    wire += `${i === 0 ? `M${x0.toFixed(1)} 2 ` : ""}Q ${cx.toFixed(1)} ${2 + sag * 2} ${x1.toFixed(1)} 2 `;
    for (const t of [0.22, 0.5, 0.78]) {
      // point and slope on the curve
      const x = (1 - t) * (1 - t) * x0 + 2 * (1 - t) * t * cx + t * t * x1;
      const y = 2 + 2 * (1 - t) * t * sag * 2;
      const slope = (2 * (1 - t) * (sag * 2) - 2 * t * (sag * 2)) / step;
      const tilt = Math.atan(slope) * (180 / Math.PI) * 0.6 + (seeded(k) - 0.5) * 18;
      const color = BULB_COLORS[Math.floor(seeded(k + 7) * BULB_COLORS.length)];
      const flicker = seeded(k + 13) < 0.45;
      parts.push({ x, y, tilt, color, flicker, dur: 2.6 + seeded(k + 21) * 3.4, delay: seeded(k + 29) * 4, key: k });
      k += 1;
    }
  }

  return (
    <svg className="festive-lights" width={w} height="30" viewBox={`0 0 ${w} 30`} aria-hidden="true" focusable="false">
      <path d={wire} className="xwire" fill="none" strokeWidth="1.2" />
      {parts.map((b) => (
        <g key={b.key} transform={`translate(${b.x.toFixed(1)} ${b.y.toFixed(1)}) rotate(${b.tilt.toFixed(1)})`}>
          <ellipse cx="0" cy="9" rx="6" ry="7" fill={b.color} opacity=".22" className="xglow" />
          <rect x="-2" y="0" width="4" height="3.4" rx="0.8" fill="#3b3b36" />
          <path d="M0 3 C 3.2 3, 4 7, 3.2 10 C 2.6 12.4, 1.2 13.6, 0 13.6 C -1.2 13.6, -2.6 12.4, -3.2 10 C -4 7, -3.2 3, 0 3 Z"
            fill={b.color}
            className={b.flicker ? "xbulb xbulb-flicker" : "xbulb"}
            style={b.flicker ? { animationDuration: `${b.dur.toFixed(2)}s`, animationDelay: `${b.delay.toFixed(2)}s` } : undefined} />
          <path d="M-1.4 5 C -2.2 6.5, -2.2 8.5, -1.6 10" stroke="#fff" strokeWidth=".9" strokeLinecap="round" fill="none" opacity=".55" />
        </g>
      ))}
    </svg>
  );
}

/** A soft round flake drawn once, then stamped (faster than drawing gradients per frame). */
function flakeSprite(size, color) {
  const c = document.createElement("canvas");
  c.width = c.height = size * 2;
  const g = c.getContext("2d");
  const grad = g.createRadialGradient(size, size, 0, size, size, size);
  grad.addColorStop(0, color);
  grad.addColorStop(0.45, color);
  grad.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = grad;
  g.beginPath();
  g.arc(size, size, size, 0, Math.PI * 2);
  g.fill();
  return c;
}

/**
 * Snow in three depths: many tiny far flakes drifting slowly, fewer large
 * soft near ones falling faster. A gentle breeze changes over time so the
 * flakes never move in lockstep. Never blocks taps; pauses in hidden tabs;
 * never runs for people who ask for reduced motion.
 */
export function Snowfall() {
  const ref = useRef(null);

  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return undefined;
    const canvas = ref.current;
    const ctx = canvas?.getContext?.("2d");
    if (!ctx) return undefined;

    const color = getComputedStyle(canvas).color || "#fff";
    const sprites = [flakeSprite(6, color), flakeSprite(12, color), flakeSprite(20, color)];
    let w = 0, h = 0, raf = 0, last = 0, clock = 0;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const resize = () => {
      w = window.innerWidth;
      h = window.innerHeight;
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();

    const layers = [
      { n: Math.round(w / 14), r: [0.6, 1.2], v: [10, 18], o: [0.25, 0.45], sway: 6, sprite: 0 },
      { n: Math.round(w / 26), r: [1.2, 2.2], v: [18, 32], o: [0.4, 0.7], sway: 10, sprite: 1 },
      { n: Math.max(4, Math.round(w / 70)), r: [2.4, 3.6], v: [32, 48], o: [0.55, 0.85], sway: 16, sprite: 2 },
    ];
    const rand = (a, b) => a + Math.random() * (b - a);
    const flakes = [];
    for (const L of layers) {
      for (let i = 0; i < L.n; i += 1) {
        flakes.push({ x: Math.random() * w, y: Math.random() * h, r: rand(...L.r), v: rand(...L.v), o: rand(...L.o),
          sway: L.sway * rand(0.6, 1.3), phase: Math.random() * 6.28, freq: rand(0.3, 0.9), depth: L.sprite,
          sprite: sprites[L.sprite] });
      }
    }

    const tick = (t) => {
      const dt = Math.min(0.05, last ? (t - last) / 1000 : 0.016);
      last = t;
      clock += dt;
      // a breeze that rises and falls, never constant
      const wind = Math.sin(clock * 0.11) * 9 + Math.sin(clock * 0.37 + 1.3) * 4;
      ctx.clearRect(0, 0, w, h);
      for (const f of flakes) {
        f.phase += dt * f.freq;
        f.y += f.v * dt;
        f.x += (Math.sin(f.phase) * f.sway + wind * (0.4 + f.depth * 0.35)) * dt;
        if (f.y > h + 8) { f.y = -8; f.x = Math.random() * w; }
        if (f.x > w + 8) f.x = -8;
        else if (f.x < -8) f.x = w + 8;
        const s = f.r * 2.4;
        ctx.globalAlpha = f.o;
        ctx.drawImage(f.sprite, f.x - s / 2, f.y - s / 2, s, s);
      }
      raf = requestAnimationFrame(tick);
    };
    const start = () => { if (!raf) { last = 0; raf = requestAnimationFrame(tick); } };
    const stop = () => { cancelAnimationFrame(raf); raf = 0; };
    const onVis = () => (document.hidden ? stop() : start());

    window.addEventListener("resize", resize);
    document.addEventListener("visibilitychange", onVis);
    start();
    return () => {
      stop();
      window.removeEventListener("resize", resize);
      document.removeEventListener("visibilitychange", onVis);
    };
  }, []);

  return <canvas ref={ref} className="snowfall" aria-hidden="true" />;
}
