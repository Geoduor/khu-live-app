import React from "react";
import { flagFor } from "../utils/flags";

/** A small flag for national teams; a quiet monogram for clubs. Decorative (the name is always next to it). */
export default function Flag({ name, size = "md" }) {
  const url = flagFor(name);
  if (url) return <img className={`fl fl-${size}`} src={url} alt="" aria-hidden="true" loading="lazy" decoding="async" />;
  const words = String(name || "").replace(/[^A-Za-z0-9 ]+/g, " ").split(/\s+/).filter(Boolean);
  const mono = (words.length > 1 ? words.slice(0, 2).map((w) => w[0]).join("") : (words[0] || "?").slice(0, 2)).toUpperCase();
  return <span className={`fl fl-${size} fl-mono`} aria-hidden="true">{mono}</span>;
}
