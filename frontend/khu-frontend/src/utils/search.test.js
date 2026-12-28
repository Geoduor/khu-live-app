import { describe, it, expect } from "vitest";
import { fold, fits, search } from "./search";

const say = (...names) => names.map((n) => ({ say: n, title: Array.isArray(n) ? n[0] : n }));
const titles = (found, k) => found[k].map((x) => x.title);

describe("the search on the phone", () => {
  it("does not mind capitals, accents and punctuation", () => {
    expect(fold("  St. Joseph’s – Máscot ")).toBe("st josephs mascot");
  });
  it("needs every typed word, a beginning is enough, in any order", () => {
    const g = { players: say("Festus Onyango", "George Onyango", "Onyango Lavender") };
    expect(titles(search(g, "ony fes"), "players")).toEqual(["Festus Onyango"]);
    expect(search(g, "ony kim").players).toEqual([]);
  });
  it("whole words first, then beginnings, then the middle of a word; else the order of the list", () => {
    const g = { clubs: say("Sikh Union Nairobi", "Nairobi Unions", "Union Club", "Reunion", "Western Union") };
    expect(titles(search(g, "union"), "clubs")).toEqual(["Union Club", "Sikh Union Nairobi", "Western Union", "Nairobi Unions", "Reunion"]);
  });
  it("knows a club by its initials and by an earlier name", () => {
    const g = { clubs: say("Kenyatta University", ["Blazers Hockey Club", "Telkom Orange"]) };
    expect(titles(search(g, "ku"), "clubs")).toEqual(["Kenyatta University"]);
    expect(titles(search(g, "telkom"), "clubs")).toEqual(["Blazers Hockey Club"]);
  });
  it("forgives a slip of the finger, but only when nothing fits as typed", () => {
    const g = { clubs: say("Wazalendo", "Strathmore University", "Butali Warriors") };
    expect(["wazalando", "stratmore", "buttali", "strathmoer"].map((t) => titles(search(g, t), "clubs")[0])).toEqual(["Wazalendo", "Strathmore University", "Butali Warriors", "Strathmore University"]);
    expect(search(g, "xylophone").clubs).toEqual([]);
    expect(fits(["wazal"], "Wazito", false)).toBe(0);
  });
  it("one letter is not a search yet", () => {
    expect([search({ clubs: [] }, "b"), search({ clubs: [] }, " ! ")]).toEqual([null, null]);
  });
});
