"""JUnit XML / pytest-json / jest-json test reports: one chunk per failing test + a summary."""
import json
import xml.etree.ElementTree as ET
from pathlib import Path

from ...schemas import ChunkIn, Modality
from ..detect import read_text
from .logs import parse_frames


def _junit(rel: str, text: str) -> list[ChunkIn]:
    root = ET.fromstring(text)
    cases = list(root.iter("testcase"))
    failed = []
    for c in cases:
        bad = c.find("failure") if c.find("failure") is not None else c.find("error")
        if bad is None:
            continue
        name = f"{c.get('classname', '')}::{c.get('name', '')}"
        body = f"FAILED {name}\n{bad.get('message', '')}\n{(bad.text or '')[:4000]}"
        failed.append(ChunkIn(path=rel, modality=Modality.test_report, language="junit", symbol=name,
                              symbol_type="failed_test", text=body,
                              extra={"frames": parse_frames(bad.text or ""), "file": c.get("file"),
                                     "line": c.get("line")}))
    summary = ChunkIn(path=rel, modality=Modality.test_report, language="junit", symbol_type="summary",
                      text=f"Test report {rel}: {len(cases)} tests, {len(failed)} failed/errored. Failed: "
                           + ", ".join(f.symbol for f in failed[:50]))
    return failed + [summary]


def _json(rel: str, text: str) -> list[ChunkIn]:
    data = json.loads(text)
    out = []
    for t in data.get("tests", []):  # pytest-json-report
        if t.get("outcome") in {"failed", "error"}:
            longrepr = json.dumps(t.get("call", {}).get("longrepr", ""))[:4000]
            out.append(ChunkIn(path=rel, modality=Modality.test_report, language="pytest-json",
                               symbol=t.get("nodeid"), symbol_type="failed_test", text=f"FAILED {t.get('nodeid')}\n{longrepr}",
                               extra={"frames": parse_frames(longrepr)}))
    for suite in data.get("testResults", []):  # jest
        for a in suite.get("assertionResults", []):
            if a.get("status") == "failed":
                msg = "\n".join(a.get("failureMessages", []))[:4000]
                out.append(ChunkIn(path=rel, modality=Modality.test_report, language="jest-json",
                                   symbol=a.get("fullName"), symbol_type="failed_test", text=f"FAILED {a.get('fullName')}\n{msg}",
                                   extra={"frames": parse_frames(msg), "file": suite.get("name")}))
    out.append(ChunkIn(path=rel, modality=Modality.test_report, symbol_type="summary",
                       text=f"Test report {rel}: {len(out)} failed tests. Summary: {json.dumps(data.get('summary', ''))[:1000]}"))
    return out


def parse(path: Path, rel: str) -> list[ChunkIn]:
    text = read_text(path)
    try:
        return _json(rel, text) if path.suffix == ".json" else _junit(rel, text)
    except Exception:
        return [ChunkIn(path=rel, modality=Modality.test_report, symbol_type="raw", text=text[:6000],
                        extra={"parse_warning": "could not parse test report"})]
