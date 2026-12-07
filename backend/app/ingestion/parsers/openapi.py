"""OpenAPI/Swagger: one chunk per operation (edge cases F11, F12)."""
import json
from pathlib import Path

import yaml

from ...schemas import ChunkIn, Modality
from ..detect import read_text
from .config_files import parse as parse_config

METHODS = {"get", "post", "put", "patch", "delete", "head", "options"}


def _line_of(lines: list[str], needle: str, start: int = 0) -> int | None:
    for i in range(start, len(lines)):
        if needle in lines[i]:
            return i + 1
    return None


def parse(path: Path, rel: str) -> list[ChunkIn]:
    text = read_text(path)
    try:
        spec = json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
    except Exception:
        return parse_config(path, rel)   # F12: templated / invalid YAML
    if not isinstance(spec, dict) or not isinstance(spec.get("paths"), dict):
        return parse_config(path, rel)
    lines = text.splitlines()
    chunks = []
    for route, ops in spec["paths"].items():
        if not isinstance(ops, dict):
            continue
        route_line = _line_of(lines, str(route)) or 1
        for method, op in ops.items():
            if method.lower() not in METHODS or not isinstance(op, dict):
                continue
            ln = _line_of(lines, f"{method}", route_line - 1) or route_line
            body = {k: op.get(k) for k in ("operationId", "summary", "description", "parameters",
                                             "requestBody", "responses", "tags") if k in op}
            symbol = f"{method.upper()} {route}"
            chunks.append(ChunkIn(path=rel, modality=Modality.openapi, language="openapi", symbol=symbol,
                                  symbol_type="endpoint", start_line=ln, end_line=ln,
                                  text=f"{symbol}\n" + json.dumps(body, default=str)[:4000],
                                  extra={"method": method.upper(), "route": route,
                                         "operation_id": op.get("operationId")}))
    return chunks or parse_config(path, rel)
