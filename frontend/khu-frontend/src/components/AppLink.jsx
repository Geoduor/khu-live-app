/**
 * A link to one of our web pages that opens the matching screen inside the app instead.
 *
 * The home page is drawn before the app has loaded (docs/HOME_PAGE.md). Until then, and for search engines, this is
 * a plain link that works: "Results" goes to /results/. Once the app is running, `onOpen` opens the screen in place.
 * Without an `href` there is nowhere to go, so it is plain text.
 */
export default function AppLink({ href, onOpen, children, ...rest }) {
  if (!href) return <span {...rest}>{children}</span>;
  const onClick = (e) => {
    if (e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return; // new tab, new window: leave to the browser
    e.preventDefault();
    if (onOpen) onOpen(e);
  };
  return <a href={href} onClick={onClick} draggable={false} {...rest}>{children}</a>;
}
