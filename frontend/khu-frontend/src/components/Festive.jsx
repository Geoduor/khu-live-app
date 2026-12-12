import { useEffect, useRef } from "react";

/** A small Santa hat that sits tilted on the KHU crest. */
export function SantaHat() {
  return (
    <svg className="santa-hat" viewBox="0 0 64 52" aria-hidden="true" focusable="false">
      <path d="M8 40 C 14 20, 30 4, 48 8 C 56 10, 60 18, 58 28 C 54 22, 48 20, 44 24 C 40 30, 42 36, 42 40 Z" fill="#d42a2a" />
      <path d="M30 12 C 38 9, 46 10, 50 14 C 44 13, 38 14, 33 18 Z" fill="#ff5a4e" opacity=".55" />
      <rect x="4" y="36" width="44" height="11" rx="5.5" fill="#fff" />
      <circle cx="58" cy="30" r="6" fill="#fff" />
    </svg>
  );
}

/** A string of small twinkling lights under the header. */
export function FestiveLights() {
  return (
    <div className="festive-lights" aria-hidden="true">
      {Array.from({ length: 18 }, (_, i) => (
        <span key={i} className={`xbulb xbulb-${i % 4}`} style={{ animationDelay: `${(i % 5) * 0.35}s` }} />
      ))}
    </div>
  );
}

/**
 * Light snowfall over the page. One canvas, no clicks blocked, about 70
 * flakes; it pauses while the tab is hidden and never runs for people who
 * ask for reduced motion.
 */
export function Snowfall() {
  const ref = useRef(null);

  useEffect(() => {
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return undefined;
    const canvas = ref.current;
    const ctx = canvas?.getContext?.("2d");
    if (!ctx) return undefined;

    let w = 0, h = 0, raf = 0, last = 0;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const resize = () => {
      w = window.innerWidth;
      h = window.innerHeight;
      canvas.width = w * dpr;
      canvas.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    const count = Math.round(Math.min(80, Math.max(35, w / 6)));
    const flakes = Array.from({ length: count }, () => ({
      x: Math.random() * w,
      y: Math.random() * h,
      r: 1 + Math.random() * 2.4,
      s: 18 + Math.random() * 38, // px per second
      drift: Math.random() * Math.PI * 2,
      o: 0.45 + Math.random() * 0.45,
    }));

    const tick = (t) => {
      const dt = Math.min(0.05, last ? (t - last) / 1000 : 0.016);
      last = t;
      ctx.clearRect(0, 0, w, h);
      for (const f of flakes) {
        f.drift += dt * 0.8;
        f.y += f.s * dt;
        f.x += Math.sin(f.drift) * 12 * dt;
        if (f.y > h + 4) { f.y = -4; f.x = Math.random() * w; }
        if (f.x > w + 4) f.x = -4;
        if (f.x < -4) f.x = w + 4;
        ctx.globalAlpha = f.o;
        ctx.beginPath();
        ctx.arc(f.x, f.y, f.r, 0, Math.PI * 2);
        ctx.fill();
      }
      raf = requestAnimationFrame(tick);
    };
    const start = () => { if (!raf) { last = 0; raf = requestAnimationFrame(tick); } };
    const stop = () => { cancelAnimationFrame(raf); raf = 0; };
    const onVis = () => (document.hidden ? stop() : start());
    ctx.fillStyle = getComputedStyle(canvas).color || "#fff";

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
