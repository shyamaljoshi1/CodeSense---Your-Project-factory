"""Logs: 50-line windows + one chunk per stack trace with parsed frames."""
import re
from pathlib import Path

from ...schemas import ChunkIn, Modality
from ..detect import read_text
from .text_windows import windows

PY_FRAME = re.compile(r'File "([^"]+)", line (\d+), in (\S+)')
JS_FRAME = re.compile(r"at (?:(\S+) \()?([^\s()]+):(\d+):\d+\)?")
PHP_FRAME = re.compile(r"#\d+ ([^\s(]+)\((\d+)\): (\S+)")
# "ValueError: ..." or a module-qualified custom exception such as "itsdangerous.exc.SignatureExpired: ..."
EXC_LINE = re.compile(r"^(\w[\w.]*(?:Error|Exception|Exit|Interrupt|Warning)[\w]*|(?:[a-z_]\w*\.)+[A-Z]\w*)(?::\s*(.*))?$")


def parse_frames(text: str) -> list[dict]:
    frames = [{"file": f.replace("\\", "/"), "line": int(n), "func": fn} for f, n, fn in PY_FRAME.findall(text)]
    frames += [{"file": f.replace("\\", "/"), "line": int(n), "func": fn or "?"} for fn, f, n in JS_FRAME.findall(text)]
    frames += [{"file": f.replace("\\", "/"), "line": int(n), "func": fn} for f, n, fn in PHP_FRAME.findall(text)]
    return frames


def exception_of(text: str) -> tuple[str | None, str | None]:
    for ln in reversed(text.strip().splitlines()):
        m = EXC_LINE.match(ln.strip())
        if m:
            return m.group(1), (m.group(2) or "").strip()
    return None, None


def parse(path: Path, rel: str) -> list[ChunkIn]:
    lines = read_text(path).splitlines()
    chunks: list[ChunkIn] = []
    i = 0
    while i < len(lines):  # stack traces as their own chunks
        if lines[i].startswith("Traceback (most recent call last)"):
            j = i + 1
            while j < len(lines) and j < i + 200 and (lines[j].startswith((" ", "\t")) or not EXC_LINE.match(lines[j].strip())):
                j += 1
            end = min(j, len(lines) - 1)
            body = "\n".join(lines[max(0, i - 3):end + 1])
            exc, msg = exception_of(body)
            chunks.append(ChunkIn(path=rel, modality=Modality.log, language="log", symbol=exc,
                                  symbol_type="stacktrace", start_line=max(1, i - 2), end_line=end + 1, text=body,
                                  extra={"frames": parse_frames(body), "exception": exc, "message": msg}))
            i = end + 1
        else:
            i += 1
    for s, e, t in windows(lines, size=50, overlap=5):
        if t.strip():
            level = next((lv for lv in ("CRITICAL", "ERROR", "WARNING", "INFO", "DEBUG") if lv in t), None)
            chunks.append(ChunkIn(path=rel, modality=Modality.log, language="log", symbol_type="window",
                                  start_line=s, end_line=e, text=t, extra={"level": level}))
    return chunks
