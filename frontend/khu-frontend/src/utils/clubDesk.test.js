import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { asForm, asPhoto, daysText, forget, joinLink, keep, kept, myClubs, trainingText } from "./clubDesk";

describe("what a club tells, in the app's words", () => {
  it("days and times of training", () => {
    expect([[1, 3], [0, 1, 2, 3, 4], [5], [0, 2, 4], [5, 6]].map(daysText)).toEqual(["Tue and Thu", "Mon to Fri", "Sat", "Mon, Wed and Fri", "Sat and Sun"]);
    expect([trainingText({ days: [1, 3], from: "17:00", to: "19:00" }), trainingText({ days: [5], from: "09:00", to: "" }), trainingText({ days: [5], from: "", to: "" })]).toEqual(["Tue and Thu, 17:00–19:00", "Sat, 09:00", "Sat"]);
  });

  it("the way to join: WhatsApp first, then the phone, an e-mail, a link", () => {
    const all = { phone: "+254712345678", whatsapp: true, email: "a@b.ke", links: { instagram: "https://www.instagram.com/x/", website: "https://x.ke" } };
    expect(decodeURIComponent(joinLink(all, "Lakers"))).toBe("https://wa.me/254712345678?text=Hello, I would like to join Lakers. I found you on KHU Live.");
    expect(joinLink({ ...all, whatsapp: false }, "Lakers")).toBe("tel:+254712345678");
    expect(joinLink({ ...all, phone: "" }, "Lakers & Co")).toMatch(/^mailto:a@b\.ke\?subject=Joining%20Lakers%20%26%20Co&body=/);
    expect([joinLink({ links: all.links }, "L"), joinLink({}, "L")]).toEqual(["https://x.ke", ""]);
  });

  it("fills the form with what the server has, and leaves the rest empty", () => {
    expect(asForm({ founded: 1993, phone: "+254712345678", whatsapp: false })).toEqual({ about: "", founded: "1993", training: [], join: false, join_text: "", people: [], phone: "+254712345678", whatsapp: false, email: "", links: {} });
    expect(asForm(undefined).whatsapp).toBe(true);
  });
});

describe("the keys on this phone", () => {
  beforeEach(() => localStorage.clear());
  it("keeps the clubs it has a key of, and what is written and not sent", () => {
    keep("k1", { draft: { about: "x" } });
    expect(myClubs()).toEqual([]); // not opened yet: nobody knows whose it is
    keep("k1", { name: "Lakers", url: "https://k/lakers" }); keep("k2", { name: "Gorillas" });
    expect(myClubs()).toEqual([{ key: "k1", name: "Lakers", url: "https://k/lakers" }, { key: "k2", name: "Gorillas", url: "" }]);
    expect(kept("k1").draft).toEqual({ about: "x" });
    forget("k1"); expect(myClubs().map((c) => c.key)).toEqual(["k2"]);
    localStorage.setItem("khu_club", "[1]"); expect([myClubs(), kept("k2")]).toEqual([[], {}]);
  });
});

describe("a photo from the phone", () => {
  let size, drawn;
  beforeEach(() => {
    size = [4000, 3000]; drawn = [];
    vi.stubGlobal("Image", class { set src(v) { setTimeout(() => (v.includes("bad") ? this.onerror() : this.onload()), 0); } get naturalWidth() { return size[0]; } get naturalHeight() { return size[1]; } });
    URL.createObjectURL = (f) => `blob:${f}`; URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage: (...a) => drawn.push(a.slice(3)) });
    vi.spyOn(HTMLCanvasElement.prototype, "toDataURL").mockImplementation((_, q) => "x".repeat(q > 0.8 ? 950000 : 700000));
  });
  afterEach(() => { vi.restoreAllMocks(); vi.unstubAllGlobals(); });
  it("is made smaller, never larger, and light enough to send", async () => {
    expect((await asPhoto("ok", 1600)).length).toBe(700000);
    expect(drawn).toEqual([[1600, 1200]]);
    size = [500, 800]; await asPhoto("ok", 1600);
    expect(drawn[1]).toEqual([500, 800]);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:ok");
  });
  it("says when the file is no picture", async () => { await expect(asPhoto("bad", 900)).rejects.toThrow(); });
});
