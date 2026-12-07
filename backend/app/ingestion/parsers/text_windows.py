"""Line-window chunking: used for non-Python code and as a fallback (edge cases F3, F4)."""
from pathlib import Path

from ...schemas import ChunkIn, Modality
from ..detect import CODE_EXT, read_text

MAX_LINE_CHARS = 2000


def windows(lines: list[str], size: int = 60, overlap: int = 10):
    """Yield (start_line, end_line, text), 1-based inclusive."""
    if not lines:
        return
    step = max(1, size - overlap)
    for start in range(0, len(lines), step):
        chunk = lines[start:start + size]
        yield start + 1, start + len(chunk), "\n".join(ln[:MAX_LINE_CHARS] for ln in chunk)
        if start + size >= len(lines):
            break


def parse_code(path: Path, rel: str, language: str | None = None) -> list[ChunkIn]:
    lines = read_text(path).splitlines()
    lang = language or CODE_EXT.get(path.suffix.lower())
    return [ChunkIn(path=rel, modality=Modality.code, language=lang, start_line=s, end_line=e,
                    symbol_type="window", text=t) for s, e, t in windows(lines) if t.strip()]
