"""PDF: one chunk per page (page number preserved). Edge cases F13, F14."""
from pathlib import Path

from ...schemas import ChunkIn, Modality

MAX_CHARS = 6000


def parse(path: Path, rel: str) -> list[ChunkIn]:
    import pymupdf  # PyMuPDF

    chunks = []
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            return []  # encrypted: pipeline records it as skipped
        for i, page in enumerate(doc, 1):
            text = page.get_text("text").strip()
            if not text:
                continue  # scanned page without text layer (OCR is P1)
            for part in range(0, len(text), MAX_CHARS):
                chunks.append(ChunkIn(path=rel, modality=Modality.pdf, language="pdf", page=i,
                                      symbol_type="page", text=text[part:part + MAX_CHARS]))
    return chunks
