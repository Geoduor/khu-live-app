import { useEffect, useRef, useState } from "react";
import { fetchLogos, poster } from "../utils/poster";
import { sharePictures, shareText } from "../utils/shareCard";

/**
 * Pictures to share, side by side. They are drawn on this phone one after the other, and what is shown is what gets
 * shared. cards: [{alt, draw, logos}] (utils/poster.js), a new list draws new ones; file: the start of the files'
 * names; text: the line that goes along; link: the page it leads to (shareText).
 */
export default function PictureSet({ cards, file, text, link }) {
  const [pictures, setPictures] = useState([]); // [{url, blob}], as far as they are drawn
  const [failed, setFailed] = useState(false);
  const [at, setAt] = useState(0);
  const [note, setNote] = useState("");
  const rail = useRef(null);

  useEffect(() => {
    let alive = true;
    const urls = [];
    setPictures([]); setFailed(false); setAt(0); setNote("");
    if (rail.current) rail.current.scrollLeft = 0;
    fetchLogos(cards);
    (async () => {
      for (let i = 0; i < cards.length && alive; i += 1) {
        const blob = await poster({ ...cards[i], at: i, of: cards.length });
        if (!alive) return;
        urls.push(URL.createObjectURL(blob));
        const url = urls[i];
        setPictures((p) => [...p, { url, blob }]);
        await new Promise((ok) => { setTimeout(ok, 30); }); // drawing keeps the phone busy: first it shows this one
      }
    })().catch(() => { if (alive) setFailed(true); });
    return () => { alive = false; urls.forEach((u) => URL.revokeObjectURL(u)); };
  }, [cards]);

  const many = cards.length > 1, ready = pictures.length === cards.length;
  const share = async (which) => {
    setNote("");
    try {
      const how = await sharePictures(which.map((i) => ({ blob: pictures[i].blob, name: `${file}${many ? `-${i + 1}` : ""}.png` })), shareText(text, link));
      if (how === "downloaded") setNote(which.length > 1 ? "The pictures are in your downloads." : "The picture is in your downloads.");
    } catch { setNote("Could not share. Try again."); }
  };
  const seen = () => { const el = rail.current; if (el?.children[0]) setAt(Math.min(cards.length - 1, Math.round(el.scrollLeft / (el.children[0].offsetWidth + 12)))); };

  return (
    <>
      <ul className={`rv-rail${many ? "" : " rv-single"}`} ref={rail} onScroll={seen}>
        {cards.map((c, i) => <li key={c.alt}>{pictures[i] ? <img src={pictures[i].url} alt={c.alt} width="1080" height="1920" /> : <span className="rv-wait" />}</li>)}
      </ul>
      {many && <p className="rv-at" aria-live="polite">{at + 1} of {cards.length}</p>}
      <button type="button" className="btn-main" disabled={!ready} onClick={() => share(cards.map((_, i) => i))}>
        {failed ? "Could not draw the picture" : !ready ? `Drawing the picture${many ? "s" : ""}…` : many ? `Share all ${cards.length} pictures` : "Share the picture"}
      </button>
      {many && <button type="button" className="btn-quiet rv-one" disabled={!pictures[at]} onClick={() => share([at])}>Share this one</button>}
      {note && <p className="rv-note" role="status">{note}</p>}
    </>
  );
}
