"""Parser dispatch. Every parser returns list[ChunkIn] and must not raise; the dispatcher also guards.

Python: ast · other code: tree-sitter (functions/classes/methods, ~26 languages; windows fallback) · Markdown/RST/txt: heading sections · PDF: PyMuPDF pages ·
config/OpenAPI/SQL/logs/test reports: small dedicated parsers · images: metadata chunk, then Gemini vision
(multimodal/vision.py) turns the image into structured text.
"""
import logging
from pathlib import Path

from ...schemas import ChunkIn
from . import (config_files, logs, markdown, openapi, pdf, python_ast, sql, test_reports,
               tree_sitter_code)
from .image import parse_image

log = logging.getLogger(__name__)

PARSERS = {
    "python": python_ast.parse,
    "code": tree_sitter_code.parse,
    "doc": markdown.parse,
    "config": config_files.parse,
    "openapi": openapi.parse,
    "sql": sql.parse,
    "log": logs.parse,
    "test_report": test_reports.parse,
    "pdf": pdf.parse,
    "image": parse_image,
}


def parse_file(abs_path: Path, rel: str, kind: str) -> tuple[list[ChunkIn], str | None]:
    """Return (chunks, error). Errors are recorded, never fatal."""
    try:
        return PARSERS[kind](abs_path, rel), None
    except Exception as e:  # last-resort guard
        log.warning("parser %s failed on %s: %s", kind, rel, e)
        return [], f"{kind} parser failed: {type(e).__name__}: {str(e)[:200]}"
