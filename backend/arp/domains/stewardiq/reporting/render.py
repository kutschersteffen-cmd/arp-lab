"""PDF and PPTX writers for the VOICE reports (spec D3, D11). The PDF needs no dependency."""

from __future__ import annotations

import io
import textwrap

from arp.core.errors import NotConfigured

_LINES_PER_PAGE = 52  # title + summary + 50 rows fit on the first page
_WIDTH = 120  # characters per printed line at 9 pt Helvetica on A4


def _pdf_escape(line: str) -> str:
    latin = line.encode("latin-1", errors="replace").decode("latin-1")
    return latin.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def _wrap(lines: list[str]) -> list[str]:
    """Long lines continue on the next printed line instead of running off the page."""
    return [part for line in lines for part in (textwrap.wrap(line, _WIDTH, subsequent_indent="  ") or [""])]


def render_pdf(lines: list[str]) -> bytes:
    """A PDF 1.4 with Helvetica text, uncompressed, one page per 52 lines, each line printed whole."""
    pages = [lines[i : i + _LINES_PER_PAGE] for i in range(0, len(lines), _LINES_PER_PAGE)] or [[]]
    font_obj = 3 + 2 * len(pages)
    objs: list[bytes] = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        ("<< /Type /Pages /Kids [" + " ".join(f"{3 + 2 * i} 0 R" for i in range(len(pages)))
         + f"] /Count {len(pages)} >>").encode("ascii"),
    ]
    for i, page in enumerate(pages):
        ops = ["BT", "/F1 9 Tf", "40 800 Td", "14 TL"]
        ops += [f"({_pdf_escape(line)}) Tj T*" for line in page]
        ops.append("ET")
        stream = "\n".join(ops).encode("latin-1")
        objs.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents {4 + 2 * i} 0 R "
            f"/Resources << /Font << /F1 {font_obj} 0 R >> >> >>".encode("ascii")
        )
        objs.append(f"<< /Length {len(stream)} >>\nstream\n".encode("ascii") + stream + b"\nendstream")
    objs.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objs, start=1):
        offsets.append(buf.tell())
        buf.write(f"{n} 0 obj\n".encode("ascii") + body + b"\nendobj\n")
    xref = buf.tell()
    buf.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode("ascii"))
    for off in offsets:
        buf.write(f"{off:010d} 00000 n \n".encode("ascii"))
    buf.write(f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode("ascii"))
    return buf.getvalue()


def render_markdown_pdf(markdown: str) -> bytes:
    lines = markdown.splitlines()
    title = next((ln.lstrip("# ").strip() for ln in lines if ln.startswith("# ")), "FIR VOICE report")
    return render_pdf(_wrap([title, "", *[ln for ln in lines if not ln.startswith("# ")]]))


def render_markdown_pptx(markdown: str) -> bytes:
    """One title slide, then one slide per `##` section."""
    try:
        from pptx import Presentation
    except ImportError as exc:
        raise NotConfigured("PPTX export needs the 'reporting' extra: pip install 'arp[reporting]'") from exc

    title, sections, current = "FIR VOICE report", [], None
    intro: list[str] = []
    for line in markdown.splitlines():
        if line.startswith("# "):
            title = line[2:].strip()
        elif line.startswith("## "):
            current = (line[3:].strip(), [])
            sections.append(current)
        elif line.strip():
            (current[1] if current else intro).append(line.lstrip("- "))
    prs = Presentation()
    first = prs.slides.add_slide(prs.slide_layouts[1])
    first.shapes.title.text = title[:200]
    first.placeholders[1].text_frame.text = "\n".join(intro)[:3000]
    for heading, body in sections:
        slide = prs.slides.add_slide(prs.slide_layouts[1])
        slide.shapes.title.text = heading[:200]
        slide.placeholders[1].text_frame.text = "\n".join(body)[:3000]
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()
