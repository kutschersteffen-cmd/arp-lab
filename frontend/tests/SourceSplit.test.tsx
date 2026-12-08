// The shared list-and-source layout (Argus results/detail, PR 3).
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { SourceSplit, useSourcePanel } from "../src/components/SourceSplit";
import type { ActiveSource } from "../src/components/SourcePanel";

const SRC: ActiveSource = { title: "ar.pdf — p. 3", src: "", quote: "the quote" };
afterEach(cleanup);

describe("SourceSplit", () => {
  it("shows the list alone until a source is open, then the panel beside it", () => {
    const { rerender } = render(<SourceSplit source={null} onClose={() => undefined} className="extra"><p>list</p></SourceSplit>);
    expect(document.querySelector(".split-review.extra .split-review-main")?.textContent).toBe("list");
    expect(document.querySelector(".source-panel")).toBeNull();
    rerender(<SourceSplit source={SRC} onClose={() => undefined}><p>list</p></SourceSplit>);
    expect(screen.getByRole("heading", { name: "ar.pdf — p. 3" })).toBeTruthy();
  });

  it("can keep a hint panel in place while nothing is open", () => {
    render(<SourceSplit source={null} onClose={() => undefined} showEmpty><p>list</p></SourceSplit>);
    expect(document.querySelector(".source-panel-empty")).not.toBeNull();
  });

  it("closes with Escape, but not while typing in a field", () => {
    const onClose = vi.fn();
    render(<SourceSplit source={SRC} onClose={onClose}><input aria-label="note" /></SourceSplit>);
    fireEvent.keyDown(screen.getByLabelText("note"), { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
    fireEvent.keyDown(document, { key: "x" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("does not listen for Escape with no source open", () => {
    const onClose = vi.fn();
    render(<SourceSplit source={null} onClose={onClose}><p>list</p></SourceSplit>);
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onClose).not.toHaveBeenCalled();
  });
});

describe("useSourcePanel", () => {
  it("opens a source and closes it again", () => {
    const { result } = renderHook(() => useSourcePanel());
    expect(result.current.source).toBeNull();
    act(() => result.current.open(SRC));
    expect(result.current.source?.title).toBe("ar.pdf — p. 3");
    act(() => result.current.close());
    expect(result.current.source).toBeNull();
  });
});

describe("SourcePanel excerpt", () => {
  it("reads HTML entities as characters, in the quote and in the stored page", () => {
    const quoteOnly: ActiveSource = { title: "ar.pdf — p. 3", src: "", quote: "Qualification &amp;amp; Referral" };
    const { unmount } = render(<SourceSplit source={quoteOnly} onClose={() => undefined}><p>list</p></SourceSplit>);
    expect(document.querySelector(".source-excerpt-page")?.textContent).toBe("Qualification & Referral");
    unmount();
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
    Element.prototype.scrollIntoView = () => {}; // jsdom has none; the stored-text view scrolls the cited span into view
    const page_text = "R&amp;D sits elsewhere. Skills in the Qualification &amp; Referral department are listed here. Next &lt;section&gt; follows.";
    const start = page_text.indexOf("Referral");
    const text = { run_id: "r", item_key: "k", doc_id: "d", doc_type: "annual_report", page: 1, page_start: 0, page_text, char_start: start, char_end: start + 8 };
    render(<SourceSplit source={{ title: "ar.pdf — p. 1", src: "", text }} onClose={() => undefined}><p>list</p></SourceSplit>);
    const page = document.querySelector(".source-excerpt-page");
    expect(page?.textContent).toContain("Qualification & Referral department");
    expect(page?.textContent).not.toContain("&amp;");
    expect(page?.textContent).toContain("R&D sits elsewhere.");
    expect(page?.textContent).toContain("Next <section> follows.");
    expect(page?.querySelector("mark")?.textContent).toBe("Referral");
  });
});
