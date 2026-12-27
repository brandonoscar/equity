"""Build a tiny valid PDF in pure Python, for tests, with no writer library.

Each entry in `pages` is that page's text, or None for a page with no text layer (a scan)."""

from __future__ import annotations


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


def build_pdf(pages: list[str | None]) -> bytes:
    objs: list[bytes] = []

    def add(body: bytes) -> int:
        objs.append(body)
        return len(objs)

    n = 2  # obj 1 = catalog, obj 2 = pages tree
    plan: list[tuple[int, int | None, str | None]] = []
    for text in pages:
        n += 1
        page_obj = n
        content_obj: int | None = None
        if text is not None:
            n += 1
            content_obj = n
        plan.append((page_obj, content_obj, text))
    font = n + 1
    kids = " ".join(f"{p} 0 R" for p, _, _ in plan)

    add(b"<< /Type /Catalog /Pages 2 0 R >>")
    add(f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode())
    for _page_obj, content_obj, text in plan:
        if text is None:
            add(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << >> >>")
        else:
            add(
                f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                f"/Contents {content_obj} 0 R "
                f"/Resources << /Font << /F1 {font} 0 R >> >> >>".encode()
            )
            stream = f"BT /F1 12 Tf 72 720 Td ({_esc(text)}) Tj ET".encode()
            add(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
    add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")

    out = bytearray(b"%PDF-1.4\n")
    offsets: list[int] = []
    for i, body in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + body + b"\nendobj\n"
    xref_at = len(out)
    out += f"xref\n0 {len(objs) + 1}\n".encode() + b"0000000000 65535 f \n"
    for off in offsets:
        out += f"{off:010d} 00000 n \n".encode()
    out += (
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\n"
        f"startxref\n{xref_at}\n%%EOF"
    ).encode()
    return bytes(out)
