import { useCallback, useEffect, useRef, useState } from "react";
import { pictureAgain, ytThumbUrl } from "../api";

const VID = /^[A-Za-z0-9_-]{11}$/;
const AUTO_MS = 6000;      // time on each video before moving on
const RESUME_MS = 12000;   // after the viewer swipes or taps, wait this long before moving on again
const MAX_DOTS = 8;        // more cards than this: a "3 / 24" counter with arrows instead of dots

/** The YouTube player in a pop-up (privacy-enhanced youtube-nocookie, loads only when opened). video.what: "Live stream" for one that shows a game itself. */
export function VideoModal({ video, onClose }) {
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", onKey); document.body.style.overflow = prev; };
  }, [onClose]);
  if (!video || !VID.test(video.youtube_id || "")) return null;
  const id = video.youtube_id, what = video.what || "Highlights";
  return (
    <div className="cx-modal" role="dialog" aria-modal="true" aria-label={`${what}: ${video.title}`} onClick={onClose}>
      <div className="cx-modal-box" onClick={(e) => e.stopPropagation()}>
        <div className="cx-modal-h">
          <div>
            <div className="cx-modal-k">{video.subtitle || what}</div>
            <div className="cx-modal-t">{video.title}</div>
          </div>
          <button type="button" className="cx-modal-x" onClick={onClose} aria-label="Close">✕</button>
        </div>
        <div className="cx-video">
          <iframe
            src={`https://www.youtube-nocookie.com/embed/${id}?rel=0&modestbranding=1&playsinline=1&autoplay=1`}
            title={`${what}: ${video.title}`}
            allow="autoplay; encrypted-media; picture-in-picture; fullscreen"
            allowFullScreen
            referrerPolicy="strict-origin-when-cross-origin"
          />
        </div>
        <div className="cx-modal-f">
          <span>{video.what ? "The stream comes from YouTube" : video.credit ? `Video: ${video.credit} · used with permission` : "Used with permission"}</span>
          <a href={`https://www.youtube.com/watch?v=${id}`} target="_blank" rel="noopener noreferrer">Open on YouTube ↗</a>
        </div>
      </div>
    </div>
  );
}

const reducedMotion = () => typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

/**
 * Highlight videos at the top of the home screen: one card at a time, moving on
 * every few seconds; swipe or tap a dot to choose, tap the card to play.
 * `lead` (optional) is an extra first slide, e.g. a live match. It is news: the show goes back to it and stays there.
 */
export default function HighlightsCarousel({ videos, lead = null }) {
  const list = (videos || []).filter((v) => VID.test(v.youtube_id || ""));
  const count = list.length + (lead ? 1 : 0);
  const track = useRef(null), led = Boolean(lead);
  const [index, setIndex] = useState(0);
  const [playing, setPlaying] = useState(null);
  const pausedUntil = useRef(0);

  const go = useCallback((i, smooth = true) => {
    const el = track.current;
    if (!el || !count) return;
    const n = ((i % count) + count) % count;
    el.scrollTo({ left: n * el.clientWidth, behavior: smooth && !reducedMotion() ? "smooth" : "auto" });
    setIndex(n);
  }, [count]);

  // Follow the viewer's own swipes.
  const onScroll = () => {
    const el = track.current;
    if (!el || !el.clientWidth) return;
    const n = Math.round(el.scrollLeft / el.clientWidth);
    if (n !== index) setIndex(n);
  };
  const hold = () => { pausedUntil.current = Date.now() + RESUME_MS; };

  useEffect(() => { if (led) go(0, false); }, [led]); // eslint-disable-line react-hooks/exhaustive-deps

  // Move on by itself: not away from a live match, not while a video plays, not in a hidden tab, not for reduced motion.
  useEffect(() => {
    if (count < 2 || led || playing || reducedMotion()) return undefined;
    const t = setInterval(() => {
      if (document.hidden || Date.now() < pausedUntil.current) return;
      go(index + 1);
    }, AUTO_MS);
    return () => clearInterval(t);
  }, [count, index, led, playing, go]);

  if (!count) return null;
  return (
    <section className="hl" aria-label="Highlights" aria-roledescription="carousel">
      <div className="hl-track" ref={track} onScroll={onScroll} onPointerDown={hold} onTouchStart={hold}>
        {lead && <div className="hl-slide hl-slide-lead">{lead}</div>}
        {list.map((v, i) => (
          <div key={v.youtube_id} className="hl-slide" aria-roledescription="slide" aria-label={`${i + 1 + (lead ? 1 : 0)} of ${count}`}>
            <button type="button" className="hl-card" onClick={() => { hold(); setPlaying(v); }} aria-label={`Play highlights: ${v.title}`}>
              {/* The page as the server draws it loads only the picture in view; the app adds the others. */}
              {(i === 0 || typeof window !== "undefined") && (
                <img className="hl-thumb" src={ytThumbUrl(v.youtube_id)} alt="" loading={i < 2 ? "eager" : "lazy"} onError={(e) => pictureAgain(e.currentTarget)} />
              )}
              <span className="hl-shade" aria-hidden="true" />
              <span className="hl-tag"><i className="hl-tag-play" aria-hidden="true" />Highlights</span>
              <span className="hl-play" aria-hidden="true"><span /></span>
              <span className="hl-text">
                <span className="hl-sub">{v.subtitle}</span>
                <span className="hl-title">{v.title}</span>
              </span>
            </button>
          </div>
        ))}
      </div>
      {count > 1 && count <= MAX_DOTS && (
        <div className="hl-dots" role="tablist" aria-label="Choose a video">
          {Array.from({ length: count }, (_, i) => (
            <button key={i} role="tab" aria-selected={i === index} aria-label={`Show item ${i + 1}`}
              className={i === index ? "on" : ""} onClick={() => { hold(); go(i); }} />
          ))}
        </div>
      )}
      {count > MAX_DOTS && (
        <div className="hl-nav">
          <button type="button" className="hl-arrow" aria-label="Previous video" onClick={() => { hold(); go(index - 1); }}>‹</button>
          <span className="hl-count" aria-live="polite">{index + 1} / {count}</span>
          <button type="button" className="hl-arrow" aria-label="Next video" onClick={() => { hold(); go(index + 1); }}>›</button>
        </div>
      )}
      {playing && <VideoModal video={playing} onClose={() => { setPlaying(null); hold(); }} />}
    </section>
  );
}
