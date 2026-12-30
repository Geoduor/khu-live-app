import { useEffect, useRef } from "react";

/** A sheet over the page, with a title and "Close". It closes with Escape and by a tap beside it, too. */
export default function Sheet({ title, onClose, children }) {
  const box = useRef(null), close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const before = document.activeElement, onKey = (e) => { if (e.key === "Escape") close.current(); };
    box.current?.focus();
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("keydown", onKey); before?.focus?.(); };
  }, []);
  return (
    <div className="el-over" onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="el-sheet" role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={box}>
        <div className="el-head"><h3>{title}</h3><button type="button" className="el-close" onClick={onClose}>Close</button></div>
        {children}
      </div>
    </div>
  );
}
