"""Shared helpers for /api/analyze modes and /api/generate-tests.

Each mode is a FIXED tool sequence (deterministic, reliable) followed by ONE optional LLM call that writes the
narrative. If the LLM is unavailable or rate-limited the mode still returns its deterministic findings.
"""
import logging
import re
import time

from rapidfuzz import fuzz, process
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agent.agent import Investigation
from ..agent.guardrails import scrub_secrets, wrap_untrusted
from ..agent.llm import LLMBadRequest, LLMUnavailable, chat_json
from ..agent.prompts import evidence_block
from ..agent.verifier import normalize_markers
from ..indexing import code_graph
from ..models import Chunk
from ..schemas import Citation, Finding

log = logging.getLogger(__name__)
CITE = re.compile(r"\[(\d{1,3})\]")


class Analysis(Investigation):
    """Investigation with a larger step budget (fixed plans are bounded by construction) and citation lookup."""

    def __init__(self, db: Session, repo_id: str, question: str, max_steps: int = 40):
        super().__init__(db, repo_id, question)
        self.max_steps = max_steps
        self.max_evidence = 40
        self.by_chunk: dict[str, int] = {}

    def add(self, chunks, tool):
        added = super().add(chunks, tool)
        for e in self.evidence:
            self.by_chunk.setdefault(e.chunk_id, e.id)
        return added

    def cite(self, chunk: Chunk | None, tool: str = "analysis") -> Citation | None:
        """Add `chunk` as evidence if needed and return its citation."""
        if chunk is None:
            return None
        if chunk.id not in self.by_chunk:
            self.add([chunk], tool)
        n = self.by_chunk.get(chunk.id)
        return self.evidence[n - 1].citation if n else None

    def log_step(self, tool: str, **info) -> None:
        self.steps += 1
        self.trace.append({"step": self.steps, "tool": tool, **info})

    def citations(self, ids: list[int]) -> list[Citation]:
        return [self.evidence[i - 1].citation for i in ids if 1 <= i <= len(self.evidence)]

    def evidence_prompt(self) -> str:
        return wrap_untrusted([evidence_block(e.id, e.citation.label(), e.citation.symbol, e.snippet,
                                              e.injection_flag) for e in self.evidence])

    def public_trace(self) -> list[dict]:
        return [{k: v for k, v in t.items() if k != "key"} for t in self.trace]


def narrate(an: Analysis, system: str, user: str, max_tokens: int = 1500) -> dict | None:
    """One JSON LLM call; returns None (and records why in the trace) if the LLM cannot answer."""
    t0 = time.perf_counter()
    messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    try:
        try:
            out = chat_json(messages, max_tokens=max_tokens, temperature=0.1)
        except ValueError:                       # truncated / malformed JSON: one retry, more room, terser
            messages[0]["content"] += "\nKeep every string short. Return complete, valid JSON only."
            out = chat_json(messages, max_tokens=max_tokens * 2, temperature=0.1)
        an.trace.append({"step": an.steps + 1, "tool": "llm_synthesis", "ms": round((time.perf_counter() - t0) * 1000)})
        return out if isinstance(out, dict) else None
    except (LLMUnavailable, LLMBadRequest, ValueError) as e:
        log.warning("analysis narrative skipped: %s", e)
        an.trace.append({"step": an.steps + 1, "tool": "llm_synthesis",
                         "error": f"LLM unavailable, deterministic findings only: {str(e)[:120]}"})
        return None


def cited_ids(text: str, n_evidence: int) -> list[int]:
    return sorted({int(m) for m in CITE.findall(normalize_markers(text or "")) if 1 <= int(m) <= n_evidence})


def clean(text: str, n_evidence: int) -> str:
    """Drop citation markers that point outside the evidence list (C7) and scrub secrets (P5)."""
    text = normalize_markers(text or "")
    return scrub_secrets(CITE.sub(lambda m: m.group(0) if 1 <= int(m.group(1)) <= n_evidence else "", text))


def llm_findings(an: Analysis, raw: list, default_severity: str | None = None) -> list[Finding]:
    """Turn LLM {title, detail, severity?, cites:[n]} items into Findings with verified citations."""
    out = []
    n = len(an.evidence)
    for item in raw or []:
        if not isinstance(item, dict) or not item.get("title"):
            continue
        detail = clean(str(item.get("detail", "")), n)
        ids = sorted({int(i) for i in item.get("cites", []) if str(i).isdigit() and 1 <= int(i) <= n}
                     | set(cited_ids(detail, n)))
        if not ids:                         # uncited claims are not reported as findings
            continue
        out.append(Finding(title=scrub_secrets(str(item["title"]))[:200], detail=detail,
                           severity=item.get("severity") or default_severity, citations=an.citations(ids)))
    return out


# ---------------- Target resolution (impact, generate-tests) ----------------
SYMBOL_TYPES = ["function", "method", "class"]


def all_symbols(db: Session, repo_id: str) -> list[tuple[str, str]]:
    return [(p, s) for p, s in db.execute(select(Chunk.path, Chunk.symbol).where(
        Chunk.repo_id == repo_id, Chunk.symbol_type.in_(SYMBOL_TYPES)).distinct()).all() if s]


def suggestions(db: Session, repo_id: str, name: str, limit: int = 5) -> list[str]:
    """Closest symbol names (compared on the last name part, not the whole path)."""
    syms = all_symbols(db, repo_id)
    if not syms:
        return []
    short = name.rpartition("::")[2].split(".")[-1].lower()
    choices = [s.split(".")[-1].lower() for _, s in syms]
    hits = process.extract(short, choices, scorer=fuzz.ratio, limit=limit * 3, score_cutoff=70)
    out = list(dict.fromkeys(f"{syms[i][0]}::{syms[i][1]}" for _, _, i in hits))
    return out[:limit]


def resolve_target(db: Session, repo_id: str, target: str) -> tuple[Chunk, list[Chunk]]:
    """'path::Qual.name', 'Qual.name' or 'name' -> (chosen chunk, all candidates). LookupError if none (N11, TG1).
    Several definitions without a path (C6): the most-called one is chosen and the others are returned."""
    target = target.strip().replace("\\", "/")
    path, _, sym = target.rpartition("::")
    if not sym:
        raise LookupError("empty target")
    stmt = select(Chunk).where(Chunk.repo_id == repo_id, Chunk.symbol_type.in_(SYMBOL_TYPES),
                               (Chunk.symbol == sym) | Chunk.symbol.endswith("." + sym, autoescape=True))
    if path:
        stmt = stmt.where(Chunk.path == path)
    rows = [c for c in db.scalars(stmt.order_by(Chunk.path, Chunk.start_line)).all()
            if not (c.extra or {}).get("part", 1) > 1]
    if not rows:
        sugg = suggestions(db, repo_id, target)
        raise LookupError(f"symbol '{target}' not found" + (f"; did you mean: {', '.join(sugg)}" if sugg else ""))
    if len(rows) > 1:
        rows.sort(key=lambda c: -len(code_graph.callers(repo_id, f"{c.path}::{c.symbol}")))
    return rows[0], rows


def symbol_parts(db: Session, chunk: Chunk) -> list[Chunk]:
    """All sub-chunks of a long symbol (F5), in line order."""
    return list(db.scalars(select(Chunk).where(Chunk.repo_id == chunk.repo_id, Chunk.path == chunk.path,
                                               Chunk.symbol == chunk.symbol, Chunk.symbol_type == chunk.symbol_type)
                           .order_by(Chunk.start_line)).all())
