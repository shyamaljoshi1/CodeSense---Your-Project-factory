"""Test generation (ARCHITECTURE §15). Generated code is NEVER executed: syntax check with ast.parse only."""
import ast

from sqlalchemy.orm import Session

from ..schemas import GenerateTestsIn, GenerateTestsOut

FORBIDDEN_CALLS = {"system", "popen", "Popen", "run", "call", "check_output", "check_call", "rmtree",
                   "remove", "unlink", "rmdir", "urlopen", "socket", "create_connection"}
FORBIDDEN_MODULES = {"subprocess", "socket", "requests", "httpx", "urllib", "shutil", "ctypes"}


def unsafe_reasons(code: str) -> list[str]:
    """Edge case TG3: static AST scan for dangerous calls/imports in generated tests."""
    reasons = []
    tree = ast.parse(code)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            reasons += [f"imports {a.name}" for a in node.names if a.name.split(".")[0] in FORBIDDEN_MODULES]
        elif isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[0] in FORBIDDEN_MODULES:
            reasons.append(f"imports from {node.module}")
        elif isinstance(node, ast.Call):
            name = node.func.attr if isinstance(node.func, ast.Attribute) else getattr(node.func, "id", "")
            if name in FORBIDDEN_CALLS or name in {"eval", "exec", "__import__"}:
                reasons.append(f"calls {name}()")
    return sorted(set(reasons))


def check_syntax(code: str) -> bool:
    try:
        ast.parse(code)
        return True
    except SyntaxError:
        return False


def run(db: Session, req: GenerateTestsIn) -> GenerateTestsOut:
    # TODO Phase 2: find_symbol(target) (404, TG1) -> source + callee signatures + 1-2 existing tests
    # -> LLM (pytest: happy/edge/error, mock I/O) -> check_syntax (one repair attempt, TG2)
    # -> drop tests with unsafe_reasons (TG3) -> GenerateTestsOut(executed=False, review_required=True)
    raise NotImplementedError("Phase 2: generate-tests")
