// Research Desk target state (spec rd-lab-target-state, slice 3): the answer table and the copied text.
import { describe, expect, it } from "vitest";
import { answerTableRows, copyText } from "../src/lib/deskAnswer";
import type { DeskAnswer, DeskSource } from "../src/types";

const src = (n: number, extra: Partial<DeskSource> = {}): DeskSource => ({ n, kind: "report", company_name: null, text: "", used: true, ...extra });
const cite = (source: number, grounded = true) => ({ source, quote: "q", grounded, page: null });
const sentence = (n: number, text: string, status: "found" | "calculated" | "to_check", citations = [] as ReturnType<typeof cite>[]) => ({ n, text, status, citations, calculation: null });
const answer = (sentences: DeskAnswer["sentences"]): DeskAnswer => ({ sentences, calculations: [], check: { found: 0, calculated: 0, to_check: 0 } });

describe("answerTableRows", () => {
  it("keeps cited sentences in order and names the check (AC-40)", () => {
    const rows = answerTableRows(
      answer([sentence(1, "One", "found", [cite(1)]), sentence(2, "Two", "calculated"), sentence(3, "Three", "to_check", [cite(2, false)])]),
      [src(1, { company_name: "A", filename: "a.pdf" }), src(2, { company_name: "B", filename: "b.pdf" })],
    );
    expect(rows.map((r) => r.check)).toEqual(["exact quote", "to check"]);
    expect(rows.map((r) => r.statement)).toEqual(["One", "Three"]);
  });

  it("cuts a statement at 90 characters (AC-41)", () => {
    const text = "x".repeat(120);
    expect(answerTableRows(answer([sentence(1, text, "found", [cite(1)])]), [src(1)])[0].statement).toBe(`${"x".repeat(90)}…`);
    expect(answerTableRows(answer([sentence(1, "y".repeat(90), "found", [cite(1)])]), [src(1)])[0].statement).toBe("y".repeat(90));
  });

  it("falls back to a dash, the kind label and a bare number (AC-42, AC-44)", () => {
    const a = answer([sentence(1, "S", "found", [cite(1)]), sentence(2, "T", "found", [cite(9)])]);
    const rows = answerTableRows(a, [src(1)]);
    expect(rows[0]).toMatchObject({ company: "—", source: "[1] Report" });
    expect(rows[1]).toMatchObject({ company: "—", source: "[9]" });
    const files = answer([sentence(1, "S", "found", [cite(1)]), sentence(2, "S", "found", [cite(2)]), sentence(3, "S", "found", [cite(3)])]);
    expect(answerTableRows(files, [src(1, { filename: "a.pdf" }), src(2), src(3, { kind: "zzz" })]).map((r) => r.source)).toEqual(["[1] a.pdf", "[2] Report", "[3] zzz"]);
  });

  it("calls a grounded calculated sentence an exact quote (AC-43)", () => {
    expect(answerTableRows(answer([sentence(1, "S", "calculated", [cite(1)])]), [src(1)])[0].check).toBe("exact quote");
    expect(answerTableRows(answer([sentence(1, "S", "calculated", [cite(1, false)])]), [src(1)])[0].check).toBe("calculated");
  });
});

describe("copyText", () => {
  it("adds source numbers and one line per cited source (AC-45)", () => {
    const a = answer([sentence(1, "S1", "found", [cite(1)]), sentence(2, "S2", "found", [cite(1), cite(2), cite(2)])]);
    const sources = [src(1, { company_name: "A", filename: "a.pdf" }), src(2, { company_name: "B", filename: "b.pdf" })];
    expect(copyText(a, sources)).toBe("S1 [1]\n\nS2 [1][2]\n\n[1] A · a.pdf\n[2] B · b.pdf");
  });

  it("is only the sentence when nothing is cited (AC-81)", () => {
    expect(copyText(answer([sentence(1, "S1", "to_check")]), [src(1, { company_name: "A" })])).toBe("S1");
  });
});
