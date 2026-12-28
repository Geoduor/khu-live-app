// Country flags for national teams (Hockey5s, World Cups, Africa Cups…).
// SVGs come from the MIT-licensed `flag-icons` package and are bundled with the
// app, so nothing is loaded from another website. Only the countries below are
// included; any other team (clubs) gets a plain monogram instead.
const ISO = {
  algeria: "dz", argentina: "ar", australia: "au", austria: "at", bangladesh: "bd", belgium: "be", botswana: "bw",
  brazil: "br", canada: "ca", chile: "cl", china: "cn", "czech republic": "cz", czechia: "cz", egypt: "eg",
  england: "gb-eng", fiji: "fj", france: "fr", germany: "de", ghana: "gh", "great britain": "gb", india: "in",
  indonesia: "id", iran: "ir", "ir iran": "ir", ireland: "ie", italy: "it", japan: "jp", kazakhstan: "kz",
  kenya: "ke", korea: "kr", "south korea": "kr", malaysia: "my", malawi: "mw", mexico: "mx", namibia: "na",
  netherlands: "nl", "new zealand": "nz", nigeria: "ng", oman: "om", pakistan: "pk", paraguay: "py", poland: "pl",
  "puerto rico": "pr", scotland: "gb-sct", singapore: "sg", "south africa": "za", spain: "es", "sri lanka": "lk",
  switzerland: "ch", tanzania: "tz", thailand: "th", trinidad: "tt", "trinidad and tobago": "tt", turkey: "tr",
  uganda: "ug", ukraine: "ua", "united states": "us", usa: "us", uruguay: "uy", wales: "gb-wls", zambia: "zm",
  zimbabwe: "zw", "dominican republic": "do", "united arab emirates": "ae", uae: "ae",
  afghanistan: "af", azerbaijan: "az", belarus: "by", burundi: "bi", cameroon: "cm", eswatini: "sz", "ivory coast": "ci", morocco: "ma",
  mozambique: "mz", rwanda: "rw", senegal: "sn", seychelles: "sc", "sierra leone": "sl", sudan: "sd", togo: "tg", tunisia: "tn",
  vanuatu: "vu", "west germany": "de",
};
const FILES = import.meta.glob(
  "../../node_modules/flag-icons/flags/4x3/{dz,ar,au,at,bd,be,bw,br,ca,cl,cn,cz,eg,gb-eng,fj,fr,de,gh,gb,in,id,ir,ie,it,jp,kz,ke,kr,my,mw,mx,na,nl,nz,ng,om,pk,py,pl,pr,gb-sct,sg,za,es,lk,ch,tz,th,tt,tr,ug,ua,us,uy,gb-wls,zm,zw,do,ae,af,az,by,bi,cm,sz,ci,ma,mz,rw,sn,sc,sl,sd,tg,tn,vu}.svg",
  { query: "?url&no-inline", import: "default", eager: true }
);
const URLS = {};
Object.entries(FILES).forEach(([p, url]) => { URLS[p.split("/").pop().replace(".svg", "")] = url; });

/** Flag image URL for a national team name ("Kenya", "South Africa"), or "" for clubs/unknown. */
export function flagFor(name) {
  const key = String(name || "").trim().toLowerCase().replace(/\s+/g, " ");
  const iso = ISO[key];
  return (iso && URLS[iso]) || "";
}
export const isKenya = (name) => /^kenya\b/i.test(String(name || "").trim());
