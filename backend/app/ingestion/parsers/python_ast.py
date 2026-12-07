"""Python AST parser: function/class/method chunks with exact line ranges, imports and calls."""
import ast
from pathlib import Path

from ...schemas import ChunkIn, Modality
from ..detect import read_text
from .text_windows import parse_code, windows

MAX_SYMBOL_LINES = 300  # edge case F5


def _imports(tree: ast.Module, rel: str) -> list[str]:
    """Module names imported at any level; relative imports resolved against the package (F8)."""
    pkg = rel.rsplit("/", 1)[0].replace("/", ".") if "/" in rel else ""
    out: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            out += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                parts = pkg.split(".") if pkg else []
                parts = parts[: len(parts) - (node.level - 1)] if node.level > 1 else parts
                base = ".".join([p for p in parts if p] + ([base] if base else []))
            out.append(base)
            out += [f"{base}.{a.name}" for a in node.names if a.name != "*"]
    return sorted({m for m in out if m})


def _calls(node: ast.AST) -> list[str]:
    names = set()
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name):
                names.add(f.id)
            elif isinstance(f, ast.Attribute):
                names.add(f.attr)
    return sorted(names)


def _signature(node: ast.AST) -> str:
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
        return f"{prefix} {node.name}({ast.unparse(node.args)})"
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in node.bases)
        return f"class {node.name}({bases})"
    return ""


def _emit(node, qualname: str, kind: str, lines: list[str], rel: str, module_imports: list[str]) -> list[ChunkIn]:
    start = min([node.lineno] + [d.lineno for d in getattr(node, "decorator_list", [])])  # F7
    end = node.end_lineno or node.lineno
    extra = {
        "signature": _signature(node),
        "docstring": (ast.get_docstring(node) or "")[:500],
        "decorators": [ast.unparse(d) for d in getattr(node, "decorator_list", [])],
        "calls": _calls(node) if kind != "class" else [],
        "imports": module_imports,
    }
    if isinstance(node, ast.ClassDef):
        extra["bases"] = [ast.unparse(b) for b in node.bases]
    body = lines[start - 1:end]
    if len(body) <= MAX_SYMBOL_LINES:
        return [ChunkIn(path=rel, modality=Modality.code, language="python", symbol=qualname,
                        symbol_type=kind, start_line=start, end_line=end, text="\n".join(body), extra=extra)]
    out = []
    for i, (s, e, t) in enumerate(windows(body, size=150, overlap=10)):
        out.append(ChunkIn(path=rel, modality=Modality.code, language="python", symbol=qualname,
                           symbol_type=kind, start_line=start + s - 1, end_line=start + e - 1, text=t,
                           extra={**extra, "part": i + 1}))
    return out


def parse(path: Path, rel: str) -> list[ChunkIn]:
    src = read_text(path)
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):
        chunks = parse_code(path, rel, language="python")   # F3 fallback
        for c in chunks:
            c.extra["parse_warning"] = "syntax error: window chunking used"
        return chunks
    lines = src.splitlines()
    imports = _imports(tree, rel)
    chunks: list[ChunkIn] = []
    symbols: list[str] = []

    def visit(node, prefix: str = ""):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                qn = f"{prefix}{child.name}"
                kind = "method" if prefix and not prefix.endswith("<locals>.") else "function"
                chunks.extend(_emit(child, qn, kind, lines, rel, imports))
                symbols.append(qn)
                visit(child, f"{qn}.<locals>.")
            elif isinstance(child, ast.ClassDef):
                qn = f"{prefix}{child.name}"
                chunks.extend(_emit(child, qn, "class", lines, rel, imports))
                symbols.append(qn)
                visit(child, f"{qn}.")

    visit(tree)
    # Module summary chunk: path, docstring, imports, symbols (helps "where is X" questions)
    summary = (f"Module {rel}\nDocstring: {(ast.get_docstring(tree) or '')[:500]}\n"
               f"Imports: {', '.join(imports[:50])}\nDefines: {', '.join(symbols[:100])}")
    if symbols or ast.get_docstring(tree) or imports:
        chunks.append(ChunkIn(path=rel, modality=Modality.code, language="python", symbol=rel,
                              symbol_type="module", start_line=1, end_line=max(1, len(lines)), text=summary,
                              extra={"imports": imports, "symbols": symbols}))
    # Module-level code not inside any def/class (settings files, scripts)
    if not symbols and lines:
        chunks.extend(parse_code(path, rel, language="python"))
    return chunks
