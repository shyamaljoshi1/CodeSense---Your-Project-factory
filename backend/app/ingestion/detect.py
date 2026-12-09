"""File-type detection and skip-list (edge cases F1, F4, F10, F19, F20)."""
import json
import re
from pathlib import Path

SKIP_DIRS = {".git", "node_modules", "venv", ".venv", "env", "dist", "build", "__pycache__", ".tox",
             ".mypy_cache", ".pytest_cache", ".next", "coverage", "site-packages", "vendor", ".idea",
             ".vscode", "__MACOSX", ".gradle", "target", "bower_components"}
SENSITIVE = re.compile(r"(^\.env(\..*)?$|\.pem$|\.key$|^id_rsa|^id_ed25519|\.p12$|\.pfx$|^\.npmrc$|^\.pypirc$)")
GENERATED = re.compile(r"(\.min\.(js|css)$|^package-lock\.json$|^yarn\.lock$|^pnpm-lock\.yaml$|^poetry\.lock$|"
                       r"^Pipfile\.lock$|^composer\.lock$|^Cargo\.lock$|\.map$)")

CODE_EXT = {".py": "python", ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript",
            ".jsx": "javascript", ".ts": "typescript", ".mts": "typescript", ".cts": "typescript",
            ".tsx": "typescript", ".java": "java", ".go": "go", ".rs": "rust", ".c": "c", ".h": "c",
            ".cpp": "cpp", ".cc": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp", ".hxx": "cpp",
            ".cs": "csharp", ".php": "php", ".rb": "ruby", ".kt": "kotlin", ".kts": "kotlin", ".swift": "swift",
            ".scala": "scala", ".sc": "scala", ".lua": "lua", ".sh": "bash", ".bash": "bash", ".r": "r",
            ".dart": "dart", ".ex": "elixir", ".exs": "elixir", ".hs": "haskell", ".ml": "ocaml", ".pl": "perl",
            ".pm": "perl", ".jl": "julia", ".zig": "zig", ".groovy": "groovy", ".gradle": "groovy",
            ".m": "objc", ".vue": "vue", ".svelte": "svelte", ".html": "html"}
DOC_EXT = {".md", ".rst", ".txt"}
CONFIG_EXT = {".yaml", ".yml", ".json", ".toml", ".ini", ".cfg"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".svg"}
LOG_LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}|\[\d{4}-\d{2}-\d{2}|.*\b(ERROR|WARNING|WARN|INFO|DEBUG|"
                      r"CRITICAL|Traceback)\b)")


def is_binary(path: Path) -> bool:
    with open(path, "rb") as f:
        return b"\x00" in f.read(8192)


def read_text(path: Path) -> str:
    """UTF-8 with BOM handling and replacement (edge case F2)."""
    raw = path.read_bytes()
    if raw.startswith(b"\xff\xfe") or raw.startswith(b"\xfe\xff"):
        return raw.decode("utf-16", errors="replace")
    return raw.decode("utf-8-sig", errors="replace")


def _head(path: Path, n: int = 4096) -> str:
    with open(path, "rb") as f:
        return f.read(n).decode("utf-8", errors="replace")


def _looks_like_log(path: Path) -> bool:
    lines = [ln for ln in _head(path, 16384).splitlines() if ln.strip()][:200]
    return bool(lines) and sum(bool(LOG_LINE.match(ln)) for ln in lines) / len(lines) > 0.3


def _is_openapi(text: str) -> bool:
    return bool(re.search(r'^\s*["\']?(openapi|swagger)["\']?\s*:', text, re.M))


def _is_test_report(path: Path, text: str) -> bool:
    if path.suffix in {".xml", ".html"}:
        return "<testsuite" in text or "<testsuites" in text or ("pytest" in text and "report" in text.lower())
    if path.suffix == ".json":
        try:
            head = json.loads(path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            return False
        return isinstance(head, dict) and ("tests" in head and "summary" in head or "testResults" in head)
    return False


def classify(path: Path, rel: str, max_file_mb: int) -> tuple[str | None, str | None]:
    """Return (kind, None) or (None, skip_reason). kind is a parser key."""
    parts = rel.split("/")
    if any(p in SKIP_DIRS for p in parts[:-1]):
        return None, "skip_dir"
    name = parts[-1]
    if SENSITIVE.search(name):
        return None, "sensitive"
    if GENERATED.search(name):
        return None, "generated"
    try:
        size = path.stat().st_size
    except OSError:
        return None, "unreadable"
    if size == 0:
        return None, "empty"
    if size > max_file_mb * 1024 * 1024:
        return None, "too_large"
    ext = path.suffix.lower()

    if ext in IMAGE_EXT:
        return "image", None
    if ext == ".pdf":
        return "pdf", None
    if is_binary(path):
        return None, "binary"
    if ext == ".py":
        return "python", None
    if ext == ".log":
        return "log", None
    if ext == ".sql":
        return "sql", None
    if ext in {".xml", ".html"} or ext == ".json":
        head = _head(path)
        if _is_test_report(path, head):
            return "test_report", None
        if ext == ".json" and _is_openapi(head):
            return "openapi", None
        if ext == ".json":
            return "config", None
        if ext == ".html":
            return "code", None
        return None, "unsupported"
    if ext in {".yaml", ".yml"}:
        return ("openapi" if _is_openapi(_head(path)) else "config"), None
    if ext in CONFIG_EXT:
        return "config", None
    if ext in CODE_EXT:
        return "code", None
    if ext in DOC_EXT:
        return ("log" if ext == ".txt" and _looks_like_log(path) else "doc"), None
    if name in {"Dockerfile", "Makefile", "Procfile"}:
        return "config", None
    return None, "unsupported"
