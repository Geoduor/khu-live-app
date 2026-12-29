import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";

vi.mock("../api", () => ({ pictureElsewhere: (src) => (src.startsWith("/api/") ? `https://edge.test${src}` : "") }));

const web = { works: new Set(), asked: [] };
class Picture {
  set src(address) { this.address = address; web.asked.push(address); setTimeout(() => (web.works.has(address) ? this.onload() : this.onerror())); }
}
let loadImage, toBlob, ensureFonts;
beforeEach(async () => {
  web.works = new Set(); web.asked = [];
  vi.stubGlobal("Image", Picture);
  vi.stubGlobal("fetch", vi.fn(async (address) => { web.asked.push(address); return web.works.has(address) ? { ok: true, json: async () => ({ data_url: "data:crest" }) } : { ok: false }; }));
  vi.resetModules();
  ({ loadImage, toBlob, ensureFonts } = await import("./shareCard"));
});
afterEach(() => vi.unstubAllGlobals());

describe("the crests on a picture to share", () => {
  it("each is loaded once, however many pictures show it", async () => {
    web.works.add("/api/logo?url=a");
    const [a, b] = await Promise.all([loadImage("/api/logo?url=a"), loadImage("/api/logo?url=a")]);
    expect(a.address).toBe("/api/logo?url=a");
    expect([b, await loadImage("/api/logo?url=a")]).toEqual([a, a]);
    expect(web.asked).toEqual(["/api/logo?url=a"]);
  });
  it("one the website does not give comes from the Worker's address, as text that can always be drawn", async () => {
    web.works.add("https://edge.test/api/logo-data?url=a"); web.works.add("data:crest");
    expect((await loadImage("/api/logo?url=a")).address).toBe("data:crest");
    expect(web.asked).toEqual(["/api/logo?url=a", "https://edge.test/api/logo-data?url=a", "data:crest"]);
  });
  it("one that did not come is asked for again the next time", async () => {
    expect(await loadImage("/khu-crest-small.png")).toBeNull();
    web.works.add("/khu-crest-small.png");
    expect((await loadImage("/khu-crest-small.png")).address).toBe("/khu-crest-small.png");
    expect(await loadImage("")).toBeNull();
  });
});

describe("a picture to share", () => {
  it("is saved at once, not when the page stands still", async () => {
    const file = await toBlob({ toDataURL: (type) => (type === "image/png" ? `data:image/png;base64,${btoa("\x89PNG\xff\0")}` : "") });
    expect(file.type).toBe("image/png");
    const bytes = await new Promise((ok) => { const r = new FileReader(); r.onload = () => ok(r.result); r.readAsArrayBuffer(file); });
    expect([...new Uint8Array(bytes)]).toEqual([0x89, 0x50, 0x4e, 0x47, 0xff, 0]);
    await expect(toBlob({ toDataURL: () => "data:," })).rejects.toThrow("Could not create the image.");
  });
  it("waits for the letters it will show, and names no space: that would load the files for accents too", async () => {
    const asked = [];
    Object.defineProperty(document, "fonts", { configurable: true, value: { load: async (font, text) => { asked.push([font, text]); } } });
    await ensureFonts({ home: "Butali Warriors", scorers: ["Ngũgĩ wa"] }, ["900 40px Inter"]);
    delete document.fonts;
    expect(asked).toHaveLength(1);
    expect(asked[0][1]).toMatch(/ũ/);
    expect(asked[0][1]).toContain("W");
    expect(asked[0][1]).not.toMatch(/\s/);
    await expect(ensureFonts("x")).resolves.toBeUndefined(); // a browser without that function
  });
});
