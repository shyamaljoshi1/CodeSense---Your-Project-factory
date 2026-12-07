"""Agentic RAG loop: route -> fixed plan per intent -> tools -> synthesize -> verify.

Plain Python (LangGraph optional). Every step is appended to `trace` so the UI can show the investigation.
"""
import time

from sqlalchemy.orm import Session

from ..models import Chunk
from ..schemas import Citation, Evidence, Modality
from . import tools
from .guardrails import looks_like_injection, scrub_secrets, wrap_untrusted
from .llm import LLMUnavailable, chat, chat_json
from .prompts import ABSTAIN_TEXT, ROUTER, SYSTEM_ANSWER, evidence_block
from .verifier import verify

INTENTS = {"code_lookup", "flow_explain", "dependency_impact", "cross_modal", "log_investigation",
           "security", "test_gen", "out_of_scope"}
MAX_EVIDENCE = 20
MAX_STEPS = 6
SNIPPET_LINES = 80


class Investigation:
    def __init__(self, db: Session, repo_id: str, question: str):
        self.db, self.repo_id, self.question = db, repo_id, question
        self.evidence: list[Evidence] = []
        self.seen: set[str] = set()
        self.trace: list[dict] = []
        self.steps = 0

    def add(self, chunks: list[Chunk], tool: str) -> list[Chunk]:
        new = []
        for c in chunks:
            if c.id in self.seen or len(self.evidence) >= MAX_EVIDENCE:
                continue
            self.seen.add(c.id)
            snippet = "\n".join(c.text.splitlines()[:SNIPPET_LINES])
            cit = Citation(id=len(self.evidence) + 1, path=c.path, modality=Modality(c.modality),
                           start_line=c.start_line, end_line=c.end_line, symbol=c.symbol, page=c.page,
                           image_ref=c.image_ref)
            self.evidence.append(Evidence(id=cit.id, chunk_id=c.id, citation=cit, snippet=snippet,
                                          source_tool=tool, injection_flag=bool(c.injection_flag)))
            new.append(c)
        return new

    def run_tool(self, name: str, fn, *args, **kwargs) -> list[Chunk]:
        """Execute one tool with step cap, timing and error capture (edge cases C10, C11)."""
        key = f"{name}:{args}:{kwargs}"
        if self.steps >= MAX_STEPS or any(t.get("key") == key for t in self.trace):
            return []
        self.steps += 1
        t0 = time.perf_counter()
        try:
            chunks = fn(self.db, self.repo_id, *args, **kwargs)
            added = self.add(chunks, name)
            self.trace.append({"step": self.steps, "tool": name, "args": [str(a)[:80] for a in args],
                               "results": len(chunks), "new_evidence": len(added),
                               "ms": round((time.perf_counter() - t0) * 1000), "key": key})
            return chunks
        except Exception as e:
            self.trace.append({"step": self.steps, "tool": name, "error": str(e)[:200], "key": key})
            return []


def route(question: str) -> tuple[str, list[str]]:
    try:
        out = chat_json([{"role": "system", "content": ROUTER}, {"role": "user", "content": question}],
                        fast=True, max_tokens=150, temperature=0)
        intent = out.get("intent", "code_lookup")
        return (intent if intent in INTENTS else "code_lookup"), [str(e) for e in out.get("entities", [])][:5]
    except Exception:
        return "code_lookup", []                                          # C9 fallback


def execute_plan(inv: Investigation, intent: str, entities: list[str], top_k: int) -> None:
    """Fixed plan templates per intent (reliable in a 3-hour build). Extend in Phase 2."""
    q = inv.question
    first = inv.run_tool("hybrid_search", tools.tool_hybrid_search, q, top_k)
    for ent in entities[:2]:
        inv.run_tool("find_symbol", tools.tool_find_symbol, ent)
    code_hits = [c for c in first if c.modality == "code" and c.symbol_type in {"function", "method", "class"}]

    if intent == "flow_explain" and code_hits:
        inv.run_tool("get_callees", tools.tool_callees, code_hits[0])
        inv.run_tool("hybrid_search_docs", tools.tool_hybrid_search, q, 4, "doc")
    elif intent == "dependency_impact" and code_hits:
        inv.run_tool("get_callers", tools.tool_callers, code_hits[0])
        inv.run_tool("get_dependents", tools.tool_dependents, code_hits[0].path)
        inv.run_tool("search_tests", tools.tool_keyword_search, code_hits[0].symbol or q, 4)
    elif intent == "cross_modal":
        inv.run_tool("search_images", tools.tool_hybrid_search, q, 4, "image")
        # TODO Phase 2: get_image_facts + entity links -> code (multimodal/entity_link.py)
    elif intent == "log_investigation":
        inv.run_tool("search_logs", tools.tool_hybrid_search, q, 4, "log")
        inv.run_tool("search_test_reports", tools.tool_hybrid_search, q, 3, "test_report")
    elif intent == "security":
        inv.run_tool("keyword_security", tools.tool_keyword_search,
                     "eval exec subprocess shell pickle yaml load password secret csrf_exempt", 6)


def synthesize(inv: Investigation) -> str:
    blocks = [evidence_block(e.id, e.citation.label(), e.citation.symbol, e.snippet, e.injection_flag)
              for e in inv.evidence]
    user = f"Question: {inv.question}\n\n{wrap_untrusted(blocks)}"
    return chat([{"role": "system", "content": SYSTEM_ANSWER}, {"role": "user", "content": user}],
                 max_tokens=1200, temperature=0.1)


def answer_question(db: Session, repo_id: str, question: str, top_k: int = 8) -> dict:
    inv = Investigation(db, repo_id, question)
    intent, entities = route(question)
    inv.trace.append({"step": 0, "tool": "router", "intent": intent, "entities": entities,
                      "question_flagged": looks_like_injection(question)})
    if intent == "out_of_scope":                                                     # C3
        return {"answer": ABSTAIN_TEXT + " The question does not appear to be about this repository.",
                "citations": [], "evidence": [], "trace": inv.trace, "abstained": True, "intent": intent}
    execute_plan(inv, intent, entities, top_k)
    if not inv.evidence:
        return {"answer": ABSTAIN_TEXT, "citations": [], "evidence": [], "trace": inv.trace,
                "abstained": True, "intent": intent}
    try:
        draft = synthesize(inv)
    except LLMUnavailable:
        raise
    answer, citations, abstained = verify(draft, inv.evidence)
    for t in inv.trace:
        t.pop("key", None)
    return {"answer": scrub_secrets(answer), "citations": citations,
            "evidence": [e.model_copy(update={"snippet": scrub_secrets(e.snippet)}) for e in inv.evidence],
            "trace": inv.trace, "abstained": abstained, "intent": intent}
