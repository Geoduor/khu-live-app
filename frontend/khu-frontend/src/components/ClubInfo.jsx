import { joinLink, NETS, trainingText } from "../utils/clubDesk";

const away = { target: "_blank", rel: "nofollow noopener noreferrer" };

/** What a club tells about itself (backend: club_pages.py): closed at first, because most people come for the games. */
export default function ClubInfo({ club, name }) {
  const { about, founded, training = [], join, join_text: who, people = [], phone, whatsapp, email, links = {} } = club;
  const reach = [phone && whatsapp && ["WhatsApp", `https://wa.me/${phone.slice(1)}`], phone && ["Call", `tel:${phone}`], email && ["E-mail", `mailto:${email}`], ...NETS.map(([n, label]) => links[n] && [label, links[n]])].filter(Boolean);
  if (!about && !founded && !training.length && !people.length && !reach.length) return null;
  return (
    <details className="mr-lg ci">
      <summary><span><b>About the club</b><small>{join ? "Looking for players" : training.length ? `Training: ${trainingText(training[0])}` : reach.length ? "How to reach it" : "In its own words"}</small></span><i aria-hidden="true">›</i></summary>
      <div className="ci-all">
        {join && (
          <div className="ci-join">
            <h3>Looking for players</h3>
            {who && <p>{who}</p>}
            <a className="btn-main" href={joinLink(club, name)} {...away}>Join the club</a>
          </div>
        )}
        {about && about.split("\n").map((row, i) => <p key={i}>{row}</p>)}
        {training.length > 0 && (
          <>
            <h3>Training</h3>
            {training.map((t, i) => <p key={i} className="ci-train"><span><b>{trainingText(t)}</b>{t.place && <small>{t.place}</small>}</span>{t.ground && <a href={t.ground.url} {...away}>Directions</a>}</p>)}
          </>
        )}
        {(people.length > 0 || founded > 0) && (
          <dl>
            {people.map((p, i) => <div key={i}><dt>{p.role}</dt><dd>{p.name}</dd></div>)}
            {founded > 0 && <div><dt>Founded</dt><dd>{founded}</dd></div>}
          </dl>
        )}
        {reach.length > 0 && <div className="ci-reach">{reach.map(([label, href]) => <a key={label} href={href} {...(/^https?:/.test(href) ? away : {})}>{label}</a>)}</div>}
      </div>
    </details>
  );
}
