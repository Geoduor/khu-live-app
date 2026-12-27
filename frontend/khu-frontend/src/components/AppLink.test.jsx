import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent, createEvent } from "@testing-library/react";
import AppLink from "./AppLink";

const click = (el, init) => { const e = createEvent.click(el, init); fireEvent(el, e); return e; };

describe("AppLink", () => {
  it("opens the screen in the app instead of following the link", () => {
    const open = vi.fn();
    render(<AppLink href="/results/" onOpen={open}>Results</AppLink>);
    const e = click(screen.getByText("Results"));
    expect(open).toHaveBeenCalled();
    expect(e.defaultPrevented).toBe(true);
  });
  it("leaves 'open in a new tab' to the browser", () => {
    const open = vi.fn();
    render(<AppLink href="/results/" onOpen={open}>Results</AppLink>);
    screen.getByText("Results").addEventListener("click", (ev) => { expect(ev.defaultPrevented).toBe(false); ev.preventDefault(); });
    for (const init of [{ ctrlKey: true }, { metaKey: true }, { shiftKey: true }, { button: 1 }]) click(screen.getByText("Results"), init);
    expect(open).not.toHaveBeenCalled();
  });
  it("is plain text when there is nowhere to go", () => {
    render(<AppLink onOpen={() => {}}>No page</AppLink>);
    expect(screen.getByText("No page").tagName).toBe("SPAN");
  });
});
