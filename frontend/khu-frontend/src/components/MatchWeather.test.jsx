import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { SKY_ICONS } from "./Icons";
import MatchWeather from "./MatchWeather";

const W = { temp: 23, wind: 13, sky: "light showers", icon: "rain" }, DATE = "2027-01-24 15:00";

describe("the weather on a game's page", () => {
  it("says what it is like when the game starts, and names MET Norway with its licence", () => {
    const { container } = render(<MatchWeather weather={W} date={DATE} />);
    expect(screen.getByRole("region", { name: "Weather at the ground" })).toHaveTextContent("23°, light showers when it starts at 15:00, wind 13 km/h");
    expect(screen.getByRole("link", { name: "MET Norway" })).toHaveAttribute("href", "https://www.met.no/en");
    expect(screen.getByRole("link", { name: "CC BY 4.0" })).toHaveAttribute("href", "https://creativecommons.org/licenses/by/4.0/");
    expect(container.querySelector("svg")).toHaveAttribute("aria-hidden", "true");
  });

  it("a sky without a word leaves the temperature and the wind; no forecast leaves nothing", () => {
    const { container, rerender } = render(<MatchWeather weather={{ ...W, sky: "", icon: "" }} date={DATE} />);
    expect(container).toHaveTextContent("23° when it starts at 15:00, wind 13 km/h");
    expect(container.querySelector("svg")).toBeNull();
    rerender(<MatchWeather weather={undefined} date={DATE} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("has a picture for every name the server gives (weather.py)", () => {
    expect(Object.keys(SKY_ICONS).sort()).toEqual(["cloud", "fog", "rain", "storm", "sun", "suncloud"]);
  });
});
