"""TG3 / TG6: generated tests are only parsed, never executed; there is no exec path in the code."""
import ast
import subprocess
from pathlib import Path

from backend.app.analysis import testgen
from backend.app.schemas import GenerateTestsOut

SRC = Path(testgen.__file__)


def test_response_contract_never_executed():
    out = GenerateTestsOut(target_behaviour="x", test_code="def test_a():\n    assert 1\n", assumptions=[],
                           citations=[], syntax_valid=True)
    assert out.executed is False and out.review_required is True


def test_testgen_module_has_no_execution_calls():
    tree = ast.parse(SRC.read_text(encoding="utf-8"))
    banned = {"exec", "eval", "compile", "system", "popen", "Popen", "run", "call", "check_output", "spawn"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            assert not {a.name.split(".")[0] for a in node.names} & {"subprocess", "pytest", "runpy"}
        if isinstance(node, ast.Call):
            f = node.func
            name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
            recv = getattr(getattr(f, "value", None), "id", "")
            assert not (name in banned and recv in {"", "os", "subprocess", "builtins"}), ast.unparse(node)


def test_safety_helpers_spawn_no_process(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a process was spawned")
    monkeypatch.setattr(subprocess, "Popen", boom)
    code = "import requests\ndef test_net():\n    requests.get('http://x')\n\ndef test_ok():\n    assert 2 == 2\n"
    kept, removed = testgen.strip_unsafe(code)
    assert testgen.check_syntax(kept) and "test_ok" in kept and removed
