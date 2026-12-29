import { useEffect, useState } from "react";
import { getKhuNews, newsPictureUrl, peekKhuNews, pictureAgain, teamLogoUrl } from "../api";
import { shortDate } from "../utils/khuDate";
import EmptyState from "./EmptyState";
import ErrorState from "./ErrorState";
import LoadingState from "./LoadingState";
import { PaperIcon } from "./Icons";
import TopicSwitch from "./TopicSwitch";

const KINDS = [["", "All"], ["magazine", "Magazine"], ["news", "News"]];

/** KHU's own posts (backend: khu_news.py), newest first. null until the first answer; opens with this phone's last copy. */
function useKhuNews() {
  const [items, setItems] = useState(() => peekKhuNews()?.items || null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    getKhuNews().then((d) => alive && setItems(d?.items || [])).catch(() => alive && setFailed(true));
    return () => { alive = false; };
  }, []);
  return { items, failed: failed && !items };
}

/** A post's picture: our small copy of it, else the one on KHU's website. The paper icon where there is none or it does not load. */
function Cover({ item, lead }) {
  const [failed, setFailed] = useState(0);
  const src = [item.pic && newsPictureUrl(item.pic, lead ? "cover" : "small"), teamLogoUrl(lead ? item.cover : item.image)].filter(Boolean)[failed];
  return <span className="nw-pic">{src ? <img src={src} alt="" loading={lead ? "eager" : "lazy"} onError={(e) => { if (!pictureAgain(e.currentTarget)) setFailed(failed + 1); }} /> : <PaperIcon size={24} />}</span>;
}

/** The magazines are big files, so their size is worth knowing on mobile data. */
const megabytes = (bytes) => (bytes ? `, ${(bytes / 1e6).toFixed(bytes < 1e6 ? 1 : 0)} MB` : "");

/** One post. A tap opens it on KHU's website, or the PDF, in a new tab. lead: with the large picture on top. */
function Post({ item, lead }) {
  const kind = item.kind === "magazine" ? `Magazine${item.issue ? `, issue ${item.issue}` : ""}` : "News";
  return (
    <a className={`nw-post ${lead ? "nw-lead" : ""}`} href={item.pdf || item.url} target="_blank" rel="noopener noreferrer">
      <Cover item={item} lead={lead} />
      <span className="nw-txt">
        <small>{kind}</small>
        <b>{item.title}</b>
        {item.text && <span>{item.text}</span>}
        <small>{shortDate(item.date)}{item.pdf && ` · PDF${megabytes(item.bytes)}`}</small>
      </span>
    </a>
  );
}

/** Home: the two newest posts, and the way to the others. Nothing at all until there are some. */
export function HomeNews({ onOpenNews }) {
  const { items } = useKhuNews();
  if (!items?.length) return null;
  return (
    <section className="hm-block" aria-label="News from KHU">
      <div className="hm-shead">
        <h2 className="hm-h">News from KHU<small>From the union&apos;s own website</small></h2>
        <button type="button" className="hm-link" onClick={onOpenNews}>All news</button>
      </div>
      <div className="nw-list">{items.slice(0, 2).map((x) => <Post key={x.id} item={x} />)}</div>
    </section>
  );
}

/** Everything KHU has published on its website: the magazine Hockey Jamii and its news. */
export default function NewsView({ onBack }) {
  const { items, failed } = useKhuNews();
  const [kind, setKind] = useState("");
  const shown = (items || []).filter((x) => !kind || x.kind === kind);
  return (
    <div className="section">
      <button className="back-btn" onClick={onBack}>← Back</button>
      <div className="sec-head"><span className="sec-title">News from KHU</span></div>
      <p className="ch-lead">What the Kenya Hockey Union publishes on its own website. A tap opens it there.</p>
      <TopicSwitch topic="khu" title="Alert me" sub="When KHU publishes something new" alone />
      {failed ? <ErrorState title="Could not load the news" message="Check your internet connection and try again." />
        : !items ? <LoadingState message="Loading the news..." />
          : !items.length ? <EmptyState title="No news yet" message="KHU's magazine and news appear here." /> : (
            <>
              <div className="st-kinds nw-kinds">
                {KINDS.map(([k, label]) => <button key={k} type="button" className={k === kind ? "on" : ""} aria-pressed={k === kind} onClick={() => setKind(k)}>{label}</button>)}
              </div>
              <div className="nw-list">{shown.map((x, i) => <Post key={x.id} item={x} lead={!i && Boolean(x.cover)} />)}</div>
            </>
          )}
    </div>
  );
}
