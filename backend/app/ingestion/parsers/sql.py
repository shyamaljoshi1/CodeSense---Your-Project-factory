"""SQL: one chunk per CREATE TABLE (with FKs); remaining statements in windows."""
import re
from pathlib import Path

from ...schemas import ChunkIn, Modality
from ..detect import read_text
from .text_windows import windows

CREATE = re.compile(r"create\s+table\s+(?:if\s+not\s+exists\s+)?[`\"\[]?([\w.]+)[`\"\]]?", re.I)
FK = re.compile(r"references\s+[`\"\[]?([\w.]+)", re.I)


def parse(path: Path, rel: str) -> list[ChunkIn]:
    text = read_text(path)
    lines = text.splitlines()
    chunks, covered = [], set()
    for m in CREATE.finditer(text):
        start = text.count("\n", 0, m.start()) + 1
        end_idx = text.find(";", m.end())
        end = text.count("\n", 0, end_idx if end_idx != -1 else len(text)) + 1
        body = "\n".join(lines[start - 1:end])
        covered.update(range(start, end + 1))
        chunks.append(ChunkIn(path=rel, modality=Modality.sql, language="sql", symbol=m.group(1),
                              symbol_type="table", start_line=start, end_line=end, text=body,
                              extra={"references": sorted(set(FK.findall(body)))}))
    if not chunks:
        chunks = [ChunkIn(path=rel, modality=Modality.sql, language="sql", symbol_type="statements",
                          start_line=s, end_line=e, text=t) for s, e, t in windows(lines, 80, 5) if t.strip()]
    return chunks
