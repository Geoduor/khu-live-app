/** Nothing to show, and nothing is wrong: a short title and what to expect. (ErrorState is for things that failed.) */
export default function EmptyState({ title, message }) {
  return (
    <div className="empty-state">
      <div className="empty-title">{title}</div>
      <p>{message}</p>
    </div>
  );
}
