// The app's search, done on the phone from one small list (api.js getSearchIndex). Nothing that is typed is sent anywhere.

/** "St. Joseph’s" -> "st josephs": lower case, no accents, no punctuation. */
export const fold = (s) => String(s || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/['’`]/g, "").replace(/[^a-z0-9]+/g, " ").trim();

/** Is `typed` the beginning of `word`, give or take one letter (two in a long word)? "wazalando" -> wazalendo */
function nearly(typed, word) {
  const allowed = typed.length >= 8 ? 2 : 1;
  let row = Array.from({ length: word.length + 1 }, (_, i) => i);
  for (let i = 1; i <= typed.length; i += 1) {
    const next = [i];
    for (let j = 1; j <= word.length; j += 1) next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + (typed[i - 1] === word[j - 1] ? 0 : 1));
    row = next;
  }
  return Math.min(...row.slice(Math.max(0, typed.length - allowed))) <= allowed; // the rest of the word may still come
}

/** How well the typed words fit a name, 0 when one of them is nowhere in it. loose: also words with a slip of the finger. */
export function fits(typed, name, loose = false) {
  const words = fold(name).split(" ");
  const initials = words.map((w) => w[0]).join("");
  let sum = 0;
  for (const t of typed) {
    let best = t.length > 1 && initials.startsWith(t) ? 2 : 0; // "ku" is Kenyatta University too
    words.forEach((w, i) => {
      const first = i ? 0 : 1;
      if (w === t) best = Math.max(best, 5 + first);
      else if (w.startsWith(t)) best = Math.max(best, 3 + first);
      else if (t.length > 2 && w.includes(t)) best = Math.max(best, 1);
      else if (loose && t.length > 3 && nearly(t, w)) best = Math.max(best, 0.5);
    });
    if (!best) return 0;
    sum += best;
  }
  return sum / typed.length;
}

/** The items whose words (`say`: a name, or several) fit, best first; equal ones stay in the order of the list. */
function best(items, typed, loose) {
  return items.map((x) => [Math.max(...[].concat(x.say).map((s) => fits(typed, s, loose))), x]).filter(([n]) => n).sort((a, b) => b[0] - a[0]).map(([, x]) => x);
}

/** groups: {name: [{say, …}]} -> the same with only what fits; null while too little is typed. */
export function search(groups, text) {
  const typed = fold(text).split(" ").filter(Boolean);
  if (typed.join("").length < 2) return null;
  const run = (loose) => Object.fromEntries(Object.entries(groups).map(([k, items]) => [k, best(items, typed, loose)]));
  const found = run(false);
  return Object.values(found).some((x) => x.length) ? found : run(true);
}
