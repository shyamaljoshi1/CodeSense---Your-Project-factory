"""Markdown / RST / text: split by headings, keep line numbers and collect image references."""
import re
from pathlib import Path

from ...schemas import ChunkIn, Modality
from ..detect import read_text
from .text_windows import windows

MD_HEADING = re.compile(r"^(#{1,6})\s+(.*)")
RST_UNDERLINE = re.compile(r"^([=\-~^\"'`#*+]{3,})\s*$")
MD_IMAGE = re.compile(r"!\[([^\]]*)\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
HTML_IMAGE = re.compile(r"<img[^>]*src=[\"']([^\"']+)[\"'][^>]*?(?:alt=[\"']([^\"']*)[\"'])?", re.I)
RST_IMAGE = re.compile(r"^\.\.\s+(?:image|figure)::\s*(\S+)", re.M)
MAX_SECTION_LINES = 120


def image_refs(text: str) -> list[dict]:
    refs = [{"src": s, "alt": a} for a, s in MD_IMAGE.findall(text)]
    refs += [{"src": s, "alt": a} for s, a in HTML_IMAGE.findall(text)]
    refs += [{"src": s, "alt": ""} for s in RST_IMAGE.findall(text)]
    return refs


def parse(path: Path, rel: str) -> list[ChunkIn]:
    lines = read_text(path).splitlines()
    sections: list[tuple[int, int, str]] = []  # (start, end, heading)
    stack: list[str] = []
    start, heading, in_fence = 1, "", False
    for i, line in enumerate(lines, 1):
        if line.strip().startswith("```"):
            in_fence = not in_fence
        if in_fence:
            continue
        m = MD_HEADING.match(line)
        rst = (i >= 2 and RST_UNDERLINE.match(line) and lines[i - 2].strip()
               and len(line.strip()) >= len(lines[i - 2].strip()) - 1)
        if m or rst:
            new_start = i if m else i - 1
            if new_start > start:
                sections.append((start, new_start - 1, heading))
            title = m.group(2).strip() if m else lines[i - 2].strip()
            level = len(m.group(1)) if m else 1
            stack = stack[: level - 1] + [title]
            heading, start = " > ".join(stack), new_start
    sections.append((start, len(lines), heading))

    chunks = []
    for s, e, h in sections:
        body = lines[s - 1:e]
        if not "\n".join(body).strip():
            continue
        for ws, we, text in windows(body, size=MAX_SECTION_LINES, overlap=5):
            chunks.append(ChunkIn(path=rel, modality=Modality.doc, language=path.suffix.lstrip(".") or "text",
                                  heading=h or None, symbol_type="section", start_line=s + ws - 1,
                                  end_line=s + we - 1, text=text, extra={"images": image_refs(text)}))
    return chunks
