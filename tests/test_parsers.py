"""Edge cases F1-F5, F7, F8, F12 and parser metadata."""
from backend.app.ingestion.detect import classify
from backend.app.ingestion.parsers import logs, markdown, openapi, python_ast

PY = '''"""Module doc."""
import os
from .utils import helper


@decorator
def top(a, b=1):
    """Top doc."""
    return helper(a)


class Consumer(Base):
    def try_consume_file(self, path):
        self._prepare()
        return top(path)

    async def _prepare(self):
        def inner():
            pass
        return inner
'''


def test_python_symbols_and_lines(tmp_path):
    f = tmp_path / "pkg" / "consumer.py"
    f.parent.mkdir()
    f.write_text(PY, encoding="utf-8")
    chunks = python_ast.parse(f, "pkg/consumer.py")
    by = {c.symbol: c for c in chunks}
    assert by["top"].start_line == 6 and by["top"].end_line == 9          # decorator line included (F7)
    assert by["Consumer.try_consume_file"].symbol_type == "method"
    assert by["Consumer._prepare.<locals>.inner"].symbol_type == "function"
    assert "pkg.utils" in by["pkg/consumer.py"].extra["imports"]           # relative import resolved (F8)
    assert "_prepare" in by["Consumer.try_consume_file"].extra["calls"]


def test_python_syntax_error_fallback(tmp_path):
    f = tmp_path / "bad.py"
    f.write_text("print 'py2'\n" * 10, encoding="utf-8")
    chunks = python_ast.parse(f, "bad.py")
    assert chunks and chunks[0].symbol_type == "window"


def test_huge_function_split(tmp_path):
    f = tmp_path / "big.py"
    f.write_text("def big():\n" + "    x = 1\n" * 400, encoding="utf-8")
    parts = [c for c in python_ast.parse(f, "big.py") if c.symbol == "big"]
    assert len(parts) > 1 and all(c.end_line - c.start_line < 160 for c in parts)


def test_classify(tmp_path):
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules" / "x.js").write_text("x")
    (tmp_path / "bin.py").write_bytes(b"\x00\x01\x02")
    (tmp_path / ".env").write_text("SECRET=1")
    (tmp_path / "api.yaml").write_text("openapi: 3.0.0\npaths: {}\n")
    (tmp_path / "app.min.js").write_text("x")
    assert classify(tmp_path / "node_modules/x.js", "node_modules/x.js", 5) == (None, "skip_dir")
    assert classify(tmp_path / "bin.py", "bin.py", 5) == (None, "binary")
    assert classify(tmp_path / ".env", ".env", 5) == (None, "sensitive")
    assert classify(tmp_path / "api.yaml", "api.yaml", 5) == ("openapi", None)
    assert classify(tmp_path / "app.min.js", "app.min.js", 5) == (None, "generated")


def test_markdown_sections_and_images(tmp_path):
    f = tmp_path / "README.md"
    f.write_text("# Title\nintro\n![Architecture](docs/arch.png)\n## Setup\nrun it\n```\n# not a heading\n```\n",
                 encoding="utf-8")
    chunks = markdown.parse(f, "README.md")
    assert [c.heading for c in chunks] == ["Title", "Title > Setup"]
    assert chunks[0].extra["images"][0]["src"] == "docs/arch.png"


def test_openapi_operations(tmp_path):
    f = tmp_path / "api.yaml"
    f.write_text("openapi: 3.0.0\npaths:\n  /docs/{id}:\n    get:\n      operationId: getDoc\n", encoding="utf-8")
    chunks = openapi.parse(f, "api.yaml")
    assert chunks[0].symbol == "GET /docs/{id}"


def test_invalid_yaml_falls_back(tmp_path):
    f = tmp_path / "t.yaml"
    f.write_text("openapi: {{ templated }}\n  - : :\n", encoding="utf-8")
    assert openapi.parse(f, "t.yaml")


def test_log_stacktrace_frames(tmp_path):
    f = tmp_path / "app.log"
    f.write_text(
        "2026-01-01 10:00:00 ERROR consume failed\n"
        "Traceback (most recent call last):\n"
        '  File "/home/ci/app/src/documents/consumer.py", line 120, in try_consume_file\n'
        "    self._run()\n"
        "ValueError: bad file\n", encoding="utf-8")
    st = [c for c in logs.parse(f, "app.log") if c.symbol_type == "stacktrace"][0]
    assert st.extra["exception"] == "ValueError"
    assert st.extra["frames"][0]["line"] == 120



def test_vision_facts_to_text():
    from backend.app.multimodal.vision import ImageFacts, facts_to_text
    f = ImageFacts.model_validate({"kind": "architecture", "components": [{"name": "Consumer", "type": "module"}],
                                   "edges": [{"from": "API", "to": "Consumer", "label": "enqueue"}],
                                   "ui_text": [], "summary": "Upload pipeline"})
    t = facts_to_text(f)
    assert "Consumer (module)" in t and "API -> Consumer [enqueue]" in t and "Upload pipeline" in t
