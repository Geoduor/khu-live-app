/**
 * A club's own page, on the phone of whoever keeps it up to date (the page is ClubDesk.jsx, the rules are in
 * backend/club_pages.py): the keys this phone was given, and photos made small enough to send.
 */
const KEY = "khu_club"; // {key: {name, url, draft: what is written and not sent yet}}
const read = () => { try { const v = JSON.parse(localStorage.getItem(KEY)); return v && typeof v === "object" && !Array.isArray(v) ? v : {}; } catch { return {}; } };
const write = (all) => { try { localStorage.setItem(KEY, JSON.stringify(all)); } catch { /* storage blocked: the link opens the page each time */ } };

/** The clubs this phone has the key of: [{key, name, url}]. */
export const myClubs = () => Object.entries(read()).filter(([, c]) => c?.name).map(([key, c]) => ({ key, name: c.name, url: c.url || "" }));
export const kept = (key) => read()[key] || {};
export function keep(key, what) { const all = read(); write({ ...all, [key]: { ...all[key], ...what } }); }
export function forget(key) { const { [key]: _, ...others } = read(); write(others); }

export const DAYS = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
/** "Tue and Thu", "Mon to Fri". */
export function daysText(days) {
  const names = days.map((d) => DAYS[d].slice(0, 3)), run = days.length > 2 && days.at(-1) - days[0] === days.length - 1;
  return run ? `${names[0]} to ${names.at(-1)}` : [names.slice(0, -1).join(", "), names.at(-1)].filter(Boolean).join(" and ");
}
/** "Tue and Thu, 17:00–19:00". */
export const trainingText = (t) => [daysText(t.days), [t.from, t.to].filter(Boolean).join("–")].filter(Boolean).join(", ");

export const NETS = [["website", "Website"], ["instagram", "Instagram"], ["facebook", "Facebook"], ["tiktok", "TikTok"], ["x", "X"], ["youtube", "YouTube"]];

/** How to reach a club that is looking for players: its WhatsApp, phone, e-mail, or the first of its links; "" for no way. */
export function joinLink(club, name) {
  const hello = `Hello, I would like to join ${name}. I found you on KHU Live.`;
  if (club.phone && club.whatsapp) return `https://wa.me/${club.phone.slice(1)}?text=${encodeURIComponent(hello)}`;
  if (club.phone) return `tel:${club.phone}`;
  if (club.email) return `mailto:${club.email}?subject=${encodeURIComponent(`Joining ${name}`)}&body=${encodeURIComponent(hello)}`;
  return NETS.map(([n]) => club.links?.[n]).find(Boolean) || "";
}

const BLANK = { about: "", founded: "", training: [], join: false, join_text: "", people: [], phone: "", whatsapp: true, email: "", links: {} };
/** What the server has of a club's words, as the form's fields. */
export const asForm = (info) => ({ ...BLANK, ...info, founded: info?.founded ? String(info.founded) : "", whatsapp: info?.phone ? Boolean(info.whatsapp) : true, links: { ...info?.links } });

const MOST_LETTERS = 900000; // of a photo as text: the server takes 950,000
/** A photo from the phone as a JPEG no wider or higher than `most` pixels (a data URL). It throws for a file that is no picture. */
export async function asPhoto(file, most) {
  const src = URL.createObjectURL(file);
  try {
    const img = await new Promise((ok, no) => { const i = new Image(); i.onload = () => ok(i); i.onerror = () => no(new Error("no picture")); i.src = src; });
    const k = Math.min(1, most / Math.max(img.naturalWidth, img.naturalHeight)), c = document.createElement("canvas");
    c.width = Math.max(1, Math.round(img.naturalWidth * k)); c.height = Math.max(1, Math.round(img.naturalHeight * k));
    c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
    for (const quality of [0.85, 0.7, 0.5]) { const out = c.toDataURL("image/jpeg", quality); if (out.length < MOST_LETTERS || quality === 0.5) return out; }
  } finally { URL.revokeObjectURL(src); }
  return "";
}
