"""Sections and chunks of the stored document index (arp/retrieval/sections.py; spec central-evidence-pipeline, slice 2)."""

from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from arp.retrieval import sections as sec
from arp.schemas.common import DocType, SourceDocument, TableSpan


class WordTokenizer:
    """One token per word, plus [CLS] and [SEP] without offsets, like the real tokenizer's output shape."""

    def encode(self, text: str):
        words = list(re.finditer(r"\S+", text))
        return SimpleNamespace(ids=[0] * (len(words) + 2), offsets=[(0, 0), *(m.span() for m in words), (0, 0)])


@pytest.fixture
def words(monkeypatch):
    monkeypatch.setattr(sec, "_tokenizer", lambda: WordTokenizer())


def _doc(text: str, tables: list[tuple[int, int]] = ()) -> SourceDocument:
    return SourceDocument(
        doc_id="doc_1", company_id="c1", doc_type=DocType.ANNUAL_REPORT_10K, title="t", full_text=text,
        table_spans=[TableSpan(table_id=f"t{i}", char_start=a, char_end=b) for i, (a, b) in enumerate(tables)])


@pytest.mark.parametrize(("heading", "role"), [
    ("Item 1. Business", "business"),
    ("Note 4 – Segment Information", "segment information"),
    ("3.2 Konzern-Gewinn- und Verlustrechnung", "konzern gewinn und verlustrechnung"),
    ("ITEM 7A. QUANTITATIVE AND QUALITATIVE DISCLOSURES", "quantitative and qualitative disclosures"),
    ("12.", "untitled"),
    ("X-Ray Systems", "x ray systems"),
    ("Item 1-Business", "item business"),
    ("Introduction", "introduction"),
    ("", "untitled"),
])
def test_section_role_drops_a_number_label_and_keeps_letters_only(heading, role):
    assert sec.section_role(heading) == role


def test_text_before_the_first_heading_is_section_zero_untitled():
    text = "Cover page.\n# Item 1. Business\nWe make steel.\n# Item 2. Risk\nWe may lose.\n"
    found = sec.sections_of(_doc(text))
    assert [(s.ordinal, s.role, s.heading_path) for s in found] == [
        (0, "untitled", []), (1, "business", ["Item 1. Business"]), (2, "risk", ["Item 2. Risk"])]
    assert text[found[1].char_start:found[1].char_end].startswith("# Item 1. Business")


def test_without_text_before_the_first_heading_ordinal_zero_is_the_first_heading():
    found = sec.sections_of(_doc("# Business\nWe make steel.\n"))
    assert [(s.ordinal, s.role) for s in found] == [(0, "business")]


def test_a_table_is_its_own_section_inside_its_heading():
    text = "# Segments\nIntro text.\n| a | b |\n| 1 | 2 |\nAfter the table.\n"
    start = text.index("| a")
    end = text.index("After")
    found = sec.sections_of(_doc(text, [(start, end)]))
    assert [(s.kind, s.role, s.heading_path) for s in found] == [
        ("text", "segments", ["Segments"]), ("table", "segments", ["Segments"]), ("text", "segments", ["Segments"])]
    assert [(s.char_start, s.char_end) for s in found] == [(0, start), (start, end), (end, len(text))]


def test_chunks_tile_each_section_and_fit_the_token_limit(words):
    sentences = " ".join(f"Sentence number {i} has seven words here." for i in range(60))
    text = f"# Business\n{sentences}\n"
    doc = _doc(text)
    found = sec.sections_of(doc)
    chunks = sec.chunks_of(doc, found)
    assert len(chunks) > 1
    assert chunks[0].char_start == found[0].char_start and chunks[-1].char_end == found[0].char_end
    assert all(a.char_end == b.char_start for a, b in zip(chunks, chunks[1:], strict=False))
    assert all(c.text == text[c.char_start:c.char_end] for c in chunks)
    assert all(c.token_count <= sec.MAX_TOKENS for c in chunks)
    assert chunks[0].text.startswith("# Business\nSentence number 0")  # the heading line is in the first chunk


def test_token_count_is_that_of_the_embedded_string_with_special_tokens(words):
    doc = _doc("# A > B\nOne two three. Four five.\n")
    chunk = sec.chunks_of(doc, sec.sections_of(doc))[0]
    assert chunk.token_count == len(WordTokenizer().encode(sec.embedded_string(["A > B"], chunk.text)).ids)


def test_a_table_is_split_at_row_boundaries(words):
    rows = "".join(f"| row {i} " + "x " * 20 + "|\n" for i in range(20))
    text = f"# T\n{rows}"
    doc = _doc(text, [(text.index("| row 0"), len(text))])
    table = [s for s in sec.sections_of(doc) if s.kind == "table"]
    chunks = sec.chunks_of(doc, table)
    assert len(chunks) > 1
    assert all(c.text.endswith("\n") for c in chunks)
    assert all(c.token_count <= sec.MAX_TOKENS for c in chunks)


def test_one_sentence_above_the_limit_is_cut_at_the_token_limit(words):
    text = "# A\n" + "word " * 300 + "end.\n"
    doc = _doc(text)
    chunks = sec.chunks_of(doc, sec.sections_of(doc))
    assert len(chunks) >= 3
    assert all(c.token_count <= sec.MAX_TOKENS for c in chunks)
    assert chunks[-1].char_end == len(text)


def test_real_tokenizer_counts_stay_within_the_limit():
    try:
        sec._tokenizer()
    except (OSError, RuntimeError):
        pytest.skip("MiniLM tokenizer not available here (needs the embeddings extra and the model download)")
    text = "# Item 1. Business\n" + "Der Konzern erzielte einen Umsatz von 1,5 Mrd. EUR. " * 80 + "A" * 900 + "\n"
    doc = _doc(text)
    chunks = sec.chunks_of(doc, sec.sections_of(doc))
    tok = sec._tokenizer()
    assert all(c.token_count == len(tok.encode(sec.embedded_string(["Item 1. Business"], c.text)).ids) for c in chunks)
    assert all(c.token_count <= sec.MAX_TOKENS for c in chunks)


def test_real_tokenizer_never_exceeds_the_limit_on_a_long_pipe_table_row():
    try:
        sec._tokenizer()
    except (OSError, RuntimeError):
        pytest.skip("MiniLM tokenizer not available here (needs the embeddings extra and the model download)")
    # forced cuts re-tokenise: a cut after a `|` once came out one token over (SentencePiece segments the tail again)
    row = "| Revenue | " + " | ".join(f"{4_188 + i:,}" for i in range(400)) + " |"
    text = f"# Segments\n{row}\n"
    doc = _doc(text, [(text.index("| Revenue"), len(text))])
    chunks = sec.chunks_of(doc, [s for s in sec.sections_of(doc) if s.kind == "table"])
    assert len(chunks) > 2 and all(c.token_count <= sec.MAX_TOKENS for c in chunks)
    assert "".join(c.text for c in chunks) == text[text.index("| Revenue"):]


def test_forced_cuts_encode_only_the_long_sentence(words):
    seen: list[int] = []

    class Spy(WordTokenizer):
        def encode(self, text: str):
            seen.append(len(text))
            return super().encode(text)

    sec._tokenizer = lambda: Spy()  # restored by the `words` fixture's monkeypatch
    text = "# A\n" + ("word " * 300 + "end. ") * 100
    doc = _doc(text)
    sec.chunks_of(doc, sec.sections_of(doc))
    assert max(seen) < 2_000  # one 1.5 kB sentence at a time, never the 150 kB rest of the section
