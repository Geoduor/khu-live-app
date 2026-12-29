import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { render, screen, fireEvent, act } from "@testing-library/react";

vi.mock("../api", () => ({ ytThumbUrl: (id) => `https://edge.test/api/yt-thumb/${id}.jpg` }));
import HighlightsCarousel from "./HighlightsCarousel";

const V = [
  { youtube_id: "aaaaaaaaaaa", title: "Butali 3–1 Kabras", subtitle: "Premier League Men" },
  { youtube_id: "bbbbbbbbbbb", title: "Blazers 2–2 Lakers", subtitle: "Premier League Women", credit: "KHU Media" },
  { youtube_id: "bad id", title: "Never shown" },
];

describe("HighlightsCarousel", () => {
  let scrolled;
  beforeEach(() => {
    vi.useFakeTimers();
    scrolled = [];
    Element.prototype.scrollTo = function (o) { scrolled.push(o.left); };
    window.matchMedia = window.matchMedia || (() => ({ matches: false }));
  });
  afterEach(() => { vi.useRealTimers(); });

  it("shows each video with a thumbnail from our own server, never YouTube's", () => {
    const { container } = render(<HighlightsCarousel videos={V} />);
    expect(screen.getByText("Butali 3–1 Kabras")).toBeTruthy();
    expect(screen.queryByText("Never shown")).toBeNull();
    const srcs = [...container.querySelectorAll("img")].map((i) => i.getAttribute("src"));
    expect(srcs).toEqual(["https://edge.test/api/yt-thumb/aaaaaaaaaaa.jpg", "https://edge.test/api/yt-thumb/bbbbbbbbbbb.jpg"]);
    expect(container.innerHTML).not.toMatch(/ytimg|youtube\.com\/embed/);
  });

  it("moves on by itself, and not while a video is playing", () => {
    render(<HighlightsCarousel videos={V} />);
    act(() => { vi.advanceTimersByTime(6100); });
    expect(scrolled.length).toBe(1);
    fireEvent.click(screen.getByLabelText("Play highlights: Butali 3–1 Kabras"));
    const n = scrolled.length;
    act(() => { vi.advanceTimersByTime(30000); });
    expect(scrolled.length).toBe(n);
  });

  it("plays in the privacy-enhanced player only after a tap, and closes with Escape", () => {
    const { container } = render(<HighlightsCarousel videos={V} />);
    expect(container.querySelector("iframe")).toBeNull();
    fireEvent.click(screen.getByLabelText("Play highlights: Blazers 2–2 Lakers"));
    const f = document.querySelector("iframe");
    expect(f.getAttribute("src")).toMatch(/^https:\/\/www\.youtube-nocookie\.com\/embed\/bbbbbbbbbbb\?/);
    expect(screen.getByText(/Video: KHU Media/)).toBeTruthy();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(document.querySelector("iframe")).toBeNull();
  });

  it("puts a live match first, and has a dot per card", () => {
    render(<HighlightsCarousel videos={V.slice(0, 2)} lead={<div>LIVE CARD</div>} />);
    expect(screen.getByText("LIVE CARD")).toBeTruthy();
    expect(screen.getAllByRole("tab").length).toBe(3);
  });

  it("a match that goes live comes to the front, and the show stays there", () => {
    const { rerender } = render(<HighlightsCarousel videos={V} />);
    act(() => { vi.advanceTimersByTime(6100); });
    expect(scrolled).toHaveLength(1);
    rerender(<HighlightsCarousel videos={V} lead={<div>LIVE CARD</div>} />);
    expect(scrolled.at(-1)).toBe(0);
    const n = scrolled.length;
    act(() => { vi.advanceTimersByTime(60000); });
    expect(scrolled).toHaveLength(n);
    rerender(<HighlightsCarousel videos={V} />);
    act(() => { vi.advanceTimersByTime(6100); });
    expect(scrolled).toHaveLength(n + 1);
  });

  it("shows nothing when there are no videos and no lead", () => {
    const { container } = render(<HighlightsCarousel videos={[]} />);
    expect(container.innerHTML).toBe("");
  });
  it("with many videos, shows a counter and arrows instead of a long row of dots", () => {
    const many = Array.from({ length: 24 }, (_, i) => ({ youtube_id: `vid${String(i).padStart(8, "0")}`, title: `Kenya game ${i}` }));
    render(<HighlightsCarousel videos={many} />);
    expect(screen.queryAllByRole("tab").length).toBe(0);
    expect(screen.getByText("1 / 24")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Previous video"));
    expect(screen.getByText("24 / 24")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("Next video"));
    expect(screen.getByText("1 / 24")).toBeTruthy();
  });
});
