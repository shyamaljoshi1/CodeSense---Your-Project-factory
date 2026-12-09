"""Tree-sitter parser for every non-Python language: function / method / class chunks with exact line ranges,
signatures, preceding comments, calls, imports and base types. Same chunk shape as python_ast.py, so search,
find_symbol, citations and the code graph work the same for all languages.

Grammars come from tree-sitter-language-pack (0.x: all grammars bundled in the wheel, no downloads at runtime).
Definitions are found with a generic rule (node type names such as *function_declaration*, *class_specifier*)
plus small per-language overrides. Code outside any definition (scripts, route registrations, top-level
statements) is still indexed as line windows, so no part of a file is lost. Any failure falls back to windows.
"""
import logging
import re
from functools import lru_cache
from pathlib import Path

from ...schemas import ChunkIn, Modality
from ..detect import read_text
from .text_windows import parse_code, windows

log = logging.getLogger(__name__)

MAX_SYMBOL_LINES = 300          # longer definitions are split into windows (same as python_ast)
MAX_SYMBOL_CHARS = 20_000       # very long lines (generated code) are windowed too
MIN_GAP_LINES = 3               # top-level code between definitions worth its own chunk

# extension -> tree-sitter grammar name
TS_LANG = {
    ".js": "javascript", ".mjs": "javascript", ".cjs": "javascript", ".jsx": "javascript",
    ".ts": "typescript", ".mts": "typescript", ".cts": "typescript", ".tsx": "tsx",
    ".java": "java", ".go": "go", ".rs": "rust",
    ".c": "c", ".h": "c", ".cc": "cpp", ".cpp": "cpp", ".cxx": "cpp", ".hpp": "cpp", ".hh": "cpp", ".hxx": "cpp",
    ".cs": "csharp", ".rb": "ruby", ".php": "php", ".kt": "kotlin", ".kts": "kotlin", ".swift": "swift",
    ".scala": "scala", ".sc": "scala", ".lua": "lua", ".sh": "bash", ".bash": "bash", ".r": "r",
    ".dart": "dart", ".ex": "elixir", ".exs": "elixir", ".hs": "haskell", ".ml": "ocaml", ".pl": "perl",
    ".pm": "perl", ".jl": "julia", ".zig": "zig", ".groovy": "groovy", ".gradle": "groovy", ".m": "objc",
}

# Generic rule: a node is a definition when its type matches; per-language sets override/extend it.
_FUNC_RE = re.compile(r"(^|_)(function|method|constructor|func|fn|procedure|subroutine)(_(declaration|definition|"
                      r"item|statement|signature))?$|^(method|singleton_method|function_item|init_declaration)$")
_CLASS_RE = re.compile(r"(^|_)(class|struct|interface|trait|enum|record|protocol|object|module|union|impl)_"
                       r"(declaration|definition|specifier|item)$|^(class|module)$")
FUNC_TYPES = {
    "javascript": {"function_declaration", "generator_function_declaration", "method_definition"},
    "typescript": {"function_declaration", "generator_function_declaration", "method_definition",
                   "function_signature", "abstract_method_signature"},
    "go": {"function_declaration", "method_declaration"},
    "c": {"function_definition"}, "cpp": {"function_definition"},
    "bash": {"function_definition"}, "lua": {"function_declaration"},
}
FUNC_TYPES["tsx"] = FUNC_TYPES["typescript"]
CLASS_TYPES = {
    "javascript": {"class_declaration"},
    "typescript": {"class_declaration", "abstract_class_declaration", "interface_declaration", "enum_declaration"},
    "go": {"type_spec"},
    "c": {"struct_specifier", "union_specifier", "enum_specifier"},
    "cpp": {"class_specifier", "struct_specifier", "union_specifier", "enum_specifier"},
}
CLASS_TYPES["tsx"] = CLASS_TYPES["typescript"]
CALL_TYPES = {"call_expression", "call", "method_invocation", "invocation_expression", "function_call",
              "function_call_expression", "member_call_expression", "scoped_call_expression", "new_expression",
              "object_creation_expression", "macro_invocation", "command"}
IMPORT_TYPES = {"import_statement", "import_declaration", "import_spec", "import_header", "use_declaration",
                "using_directive", "preproc_include", "namespace_use_declaration", "import_from_statement"}
NAME_TYPES = {"identifier", "type_identifier", "field_identifier", "property_identifier", "constant",
              "simple_identifier", "name", "word", "qualified_identifier", "scoped_identifier",
              "destructor_name", "operator_name", "private_property_identifier"}
BASE_HINT = re.compile(r"superclass|super_class|extends|heritage|base_class|base_list|implements|"
                       r"delegation_specifier|inheritance|superinterfaces|interfaces|trait_bounds")
REQUIRE_CALLS = {"require", "require_relative", "import", "load", "include", "include_once", "require_once"}
IDENT = re.compile(r"[A-Za-z_$][\w$]*")
WRAPPERS = {"export_statement", "type_declaration", "lexical_declaration", "variable_declaration",
            "template_declaration", "decorated_definition", "ambient_declaration"}


@lru_cache(maxsize=None)
def _parser(lang: str):
    from tree_sitter_language_pack import get_parser
    return get_parser(lang)


def language_for(path: Path) -> str | None:
    return TS_LANG.get(path.suffix.lower())


def _text(node, src: bytes) -> str:
    return src[node.start_byte:node.end_byte].decode("utf-8", errors="replace")


def _is_func(node, lang: str) -> bool:
    if lang in FUNC_TYPES:
        return node.type in FUNC_TYPES[lang]
    return bool(_FUNC_RE.search(node.type))


def _is_class(node, lang: str) -> bool:
    if lang in CLASS_TYPES:
        if node.type in CLASS_TYPES[lang]:
            # C/C++ "struct foo x;" uses a struct_specifier without a body: not a definition
            return node.child_by_field_name("body") is not None or lang not in {"c", "cpp"}
        return False
    return bool(_CLASS_RE.search(node.type))


def _js_function_value(node) -> bool:
    """const handler = (req, res) => {...} / const f = function () {...} (JS/TS)."""
    value = node.child_by_field_name("value")
    return value is not None and value.type in {"arrow_function", "function_expression", "function",
                                                "generator_function"}


def _name_from(node, src: bytes, depth: int = 0) -> str | None:
    if node is None or depth > 6:
        return None
    if node.type in NAME_TYPES:
        return _text(node, src).strip()
    for field in ("name", "declarator", "type"):
        child = node.child_by_field_name(field)
        if child is not None:
            found = _name_from(child, src, depth + 1)
            if found:
                return found
    for child in node.named_children:
        if child.type in NAME_TYPES:
            return _text(child, src).strip()
    return None


def _def_name(node, lang: str, src: bytes) -> str | None:
    if lang == "rust" and node.type == "impl_item":                      # impl Trait for Type -> Type
        t = node.child_by_field_name("type")
        trait = node.child_by_field_name("trait")
        base = _text(t, src) if t is not None else None
        return f"{base}<{_text(trait, src)}>" if base and trait is not None else base
    if lang in {"c", "cpp"} and node.type == "function_definition":
        return _name_from(node.child_by_field_name("declarator"), src)
    name = node.child_by_field_name("name")
    if name is not None:
        return _text(name, src).strip()
    return _name_from(node, src)


def _receiver_type(node, src: bytes) -> str | None:
    """Go: func (s *Server) Start() -> "Server"."""
    recv = node.child_by_field_name("receiver")
    if recv is None:
        return None
    idents = re.findall(r"[A-Za-z_]\w*", _text(recv, src))
    return idents[-1] if idents else None


def _call_name(node, src: bytes) -> str | None:
    for field in ("function", "name", "method", "constructor", "type", "macro", "callee"):
        child = node.child_by_field_name(field)
        if child is not None:
            parts = IDENT.findall(_text(child, src))
            return parts[-1] if parts else None
    first = node.named_children[0] if node.named_children else None
    if first is not None:
        parts = IDENT.findall(_text(first, src)[:200])
        return parts[-1] if parts else None
    return None


def _calls(node, src: bytes) -> list[str]:
    names: set[str] = set()
    stack = list(node.children)
    while stack:
        n = stack.pop()
        if n.type in CALL_TYPES:
            nm = _call_name(n, src)
            if nm and len(nm) < 80:
                names.add(nm)
        stack.extend(n.children)
    return sorted(names)


_STRING = re.compile(r"""["'<`]([^"'<>`\n]{1,200})["'>`]""")


def _import_targets(node, src: bytes) -> list[str]:
    raw = _text(node, src)[:2000]
    found = [m.strip() for m in _STRING.findall(raw)]  # JS/TS 'x', Go "fmt" (grouped too), C <stdio.h> / "x.h"
    if found:
        return found
    raw = re.sub(r"^\s*(import|using|use|package|from|static|#include|require)\b", " ", raw)
    raw = re.sub(r"\b(static|as|alias|=|;|\{.*)", " ", raw).strip()
    tok = re.findall(r"[\w$.:\\/*]+", raw)
    return [tok[0].strip(".:")] if tok else []


def _imports(root, src: bytes) -> list[str]:
    out: set[str] = set()
    stack = [root]
    while stack:
        n = stack.pop()
        if n.type in IMPORT_TYPES:
            out.update(t for t in _import_targets(n, src) if t)
            continue
        if n.type in {"call_expression", "call"}:                          # require("x") / require_relative "x"
            nm = _call_name(n, src)
            if nm in REQUIRE_CALLS:
                m = _STRING.search(_text(n, src)[:300])
                if m:
                    out.add(m.group(1))
        stack.extend(n.children)
    return sorted(out)[:200]


def _bases(node, src: bytes) -> list[str]:
    out: list[str] = []
    for child in node.children:
        if BASE_HINT.search(child.type) or child.type in {"class_heritage", "superclass", "superinterfaces"}:
            for ident in re.findall(r"[A-Za-z_][\w.:<>]*", _text(child, src)):
                bare = re.sub(r"<.*", "", ident).split(".")[-1].split("::")[-1]
                if bare and bare not in {"extends", "implements", "public", "private", "protected", "virtual",
                                         "class", "struct"} and bare not in out:
                    out.append(bare)
    return out[:10]


def _leading_comment(node, src: bytes) -> tuple[str, int]:
    """Comments directly above a definition (docstring equivalent) and the row where they start."""
    while node.parent is not None and node.parent.type in WRAPPERS:   # export class X / type X struct / const f = ...
        node = node.parent
    texts, start_row, prev = [], node.start_point[0], node.prev_sibling
    while (prev is not None and "comment" in prev.type and start_row - prev.end_point[0] <= 1
           and not _text(prev, src).startswith("#!")):                     # a shebang is not documentation
        texts.insert(0, _text(prev, src))
        start_row = prev.start_point[0]
        prev = prev.prev_sibling
    doc = re.sub(r"^\s*(/\*\*?|\*/|\*|//+|#+|--+)\s?", "", "\n".join(texts), flags=re.M)
    doc = re.sub(r"\s*\*/\s*$", "", doc, flags=re.M).strip()
    return doc[:500], start_row


def _signature(node, src: bytes) -> str:
    head = _text(node, src)[:400]
    cut = min([i for i in (head.find("{"), head.find("\n\n"), head.find(" do\n"), head.find("=>"))
               if i > 0] or [len(head)])
    return " ".join(head[:cut].split())[:240]


class _Builder:
    def __init__(self, rel: str, lang: str, language: str, src: bytes, lines: list[str], imports: list[str]):
        self.rel, self.lang, self.language, self.src, self.lines = rel, lang, language, src, lines
        self.imports, self.chunks, self.symbols = imports, [], []
        self.covered: list[tuple[int, int]] = []   # 1-based line ranges of top-level definitions

    def emit(self, node, qualname: str, kind: str, members: list | None = None, top_level: bool = False):
        doc, comment_row = _leading_comment(node, self.src)
        start, end = comment_row + 1, node.end_point[0] + 1
        if node.end_point[1] == 0 and end > start:            # node ends at column 0 of the next line
            end -= 1
        if top_level:
            self.covered.append((start, end))
        extra = {"signature": _signature(node, self.src), "docstring": doc, "imports": self.imports,
                 "calls": [] if kind == "class" else _calls(node, self.src), "parser": "tree-sitter"}
        if kind == "class":
            extra["bases"] = _bases(node, self.src)
        body = self.lines[start - 1:end]
        if kind == "class" and members:
            # Class chunk = header + fields up to the first member; members get their own chunks.
            first = min(m.start_point[0] for m in members) + 1
            header = self.lines[start - 1:max(start, first - 1)]
            names = [n for n in (_def_name(m, self.lang, self.src) for m in members) if n]
            body = header + [f"  … members: {', '.join(names[:60])}"]
            extra["members"] = names[:100]
        text = "\n".join(body)
        self.symbols.append(qualname)
        common = dict(path=self.rel, modality=Modality.code, language=self.language, symbol=qualname,
                      symbol_type=kind)
        if len(body) <= MAX_SYMBOL_LINES and len(text) <= MAX_SYMBOL_CHARS:
            self.chunks.append(ChunkIn(**common, start_line=start, end_line=end, text=text, extra=extra))
            return
        for i, (s, e, t) in enumerate(windows(body, size=150, overlap=10)):
            self.chunks.append(ChunkIn(**common, start_line=start + s - 1, end_line=start + e - 1, text=t,
                                       extra={**extra, "part": i + 1}))

    def walk(self, node, prefix: str = "", in_class: bool = False, depth: int = 0):
        if depth > 40:
            return
        for child in node.named_children:
            if _is_class(child, self.lang):
                name = _def_name(child, self.lang, self.src) or "anonymous"
                qn = f"{prefix}{name}"
                members = self._members(child)
                self.emit(child, qn, "class", members, top_level=not prefix)
                self.walk(child, f"{qn}.", in_class=True, depth=depth + 1)
            elif _is_func(child, self.lang) or (self.lang in {"javascript", "typescript", "tsx"}
                                                 and child.type == "variable_declarator"
                                                 and _js_function_value(child)):
                name = _def_name(child, self.lang, self.src)
                if not name:
                    self.walk(child, prefix, in_class, depth + 1)
                    continue
                owner = _receiver_type(child, self.src) if self.lang == "go" else None   # func (s *Server) Start
                qn = f"{prefix}{owner + '.' if owner else ''}{name}"
                target = child.parent if child.type == "variable_declarator" else child   # include "const"
                self.emit(target, qn, "method" if in_class or owner else "function", top_level=not prefix)
                self.walk(child, f"{qn}.<locals>.", in_class=False, depth=depth + 1)  # nested definitions
            else:
                self.walk(child, prefix, in_class, depth + 1)

    def _members(self, node) -> list:
        found, stack = [], list(node.named_children)
        while stack:
            n = stack.pop()
            if _is_func(n, self.lang) or (n.type == "variable_declarator" and _js_function_value(n)):
                found.append(n)
                continue
            if _is_class(n, self.lang):
                found.append(n)
                continue
            stack.extend(n.named_children)
        return found

    def gaps(self) -> list[ChunkIn]:
        """Top-level code outside every definition, as windows (imports, constants, routes, scripts)."""
        covered = [False] * (len(self.lines) + 2)
        for s, e in self.covered:
            for i in range(max(1, s), min(len(self.lines), e) + 1):
                covered[i] = True
        out, run_start = [], None
        for i in range(1, len(self.lines) + 2):
            inside = i <= len(self.lines) and not covered[i]
            if inside and run_start is None:
                run_start = i
            elif not inside and run_start is not None:
                seg = self.lines[run_start - 1:i - 1]
                if sum(1 for ln in seg if ln.strip()) >= MIN_GAP_LINES:
                    for s, e, t in windows(seg):
                        out.append(ChunkIn(path=self.rel, modality=Modality.code, language=self.language,
                                           start_line=run_start + s - 1, end_line=run_start + e - 1,
                                           symbol_type="window", text=t, extra={"parser": "tree-sitter"}))
                run_start = None
        return out


def parse(path: Path, rel: str, language: str | None = None) -> list[ChunkIn]:
    lang = language_for(path)
    language = language or (lang if lang not in {"tsx"} else "typescript")
    if lang is None:
        return parse_code(path, rel)
    text = read_text(path)
    src = text.encode("utf-8")
    try:
        tree = _parser(lang).parse(src)
    except Exception as e:                                      # missing grammar / parser crash: windows
        log.warning("tree-sitter %s failed on %s: %s", lang, rel, e)
        return _fallback(path, rel, language, f"tree-sitter unavailable: {type(e).__name__}")
    lines = text.splitlines()
    b = _Builder(rel, lang, language, src, lines, _imports(tree.root_node, src))
    b.walk(tree.root_node)
    if not b.symbols:
        chunks = parse_code(path, rel, language=language)
        for c in chunks:
            c.extra["imports"] = b.imports
        return chunks
    chunks = b.chunks + b.gaps()
    summary = (f"Module {rel} ({language})\nImports: {', '.join(b.imports[:50])}\n"
               f"Defines: {', '.join(b.symbols[:100])}")
    chunks.append(ChunkIn(path=rel, modality=Modality.code, language=language, symbol=rel, symbol_type="module",
                          start_line=1, end_line=max(1, len(lines)), text=summary,
                          extra={"imports": b.imports, "symbols": b.symbols, "parser": "tree-sitter",
                                 "parse_errors": bool(tree.root_node.has_error)}))
    return chunks


def _fallback(path: Path, rel: str, language: str | None, why: str) -> list[ChunkIn]:
    chunks = parse_code(path, rel, language=language)
    for c in chunks:
        c.extra["parse_warning"] = why
    return chunks
