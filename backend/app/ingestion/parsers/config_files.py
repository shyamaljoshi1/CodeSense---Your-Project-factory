"""YAML/TOML/JSON/INI/Dockerfile: small files whole, large files in windows."""
from pathlib import Path

from ...schemas import ChunkIn, Modality
from ..detect import read_text
from .text_windows import windows


def parse(path: Path, rel: str) -> list[ChunkIn]:
    lines = read_text(path).splitlines()
    lang = path.suffix.lstrip(".") or path.name
    return [ChunkIn(path=rel, modality=Modality.config, language=lang, symbol_type="config",
                    start_line=s, end_line=e, text=t) for s, e, t in windows(lines, size=80, overlap=5)
            if t.strip()]
