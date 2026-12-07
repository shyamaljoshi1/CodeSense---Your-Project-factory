"""Code-aware tokenisation for Postgres full-text search (search_text column)."""
import re

_CAMEL = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+")
_ZERO_WIDTH = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")


def strip_invisible(text: str) -> str:
    return _ZERO_WIDTH.sub("", text)


def identifier_parts(token: str) -> list[str]:
    """try_consume_file -> [try_consume_file, try, consume, file]; HTTPServerError -> [httpservererror, http, server, error]"""
    parts = [p for piece in token.split("_") for p in _CAMEL.split(piece) if p]
    out = [token.lower()] + [p.lower() for p in parts if len(p) > 1]
    return list(dict.fromkeys(out))


def code_tokens(text: str) -> list[str]:
    toks: list[str] = []
    for w in _WORD.findall(strip_invisible(text)):
        toks.extend(identifier_parts(w))
    return toks


def build_search_text(path: str, symbol: str | None, text: str, max_tokens: int = 20000) -> str:
    """path + symbol + text tokens; dotted/slashed paths are split too."""
    head = " ".join(code_tokens(path.replace("/", " ").replace(".", " ")) + code_tokens(symbol or ""))
    return (head + " " + " ".join(code_tokens(text)[:max_tokens])).strip()


def query_tokens(query: str) -> list[str]:
    stop = {"the", "a", "an", "is", "are", "of", "to", "in", "and", "or", "how", "what", "where", "which",
            "does", "do", "for", "on", "with", "this", "that", "it", "be", "by", "from", "when", "why"}
    return [t for t in dict.fromkeys(code_tokens(query)) if t not in stop]
