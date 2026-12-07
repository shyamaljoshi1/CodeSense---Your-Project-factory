"""Agentic RAG loop as a LangGraph StateGraph:

  guard_input -> route -> plan (fixed template per intent) -> act (tools) -> reflect (<= 1 extra step)
  -> synthesize -> verify   (refusal / out-of-scope / no evidence exit early to END)

Routing and reflection are rule-based (no LLM call), so one chat question costs exactly one Gemini request.
Every step is appended to `trace` so the UI can show the investigation.
"""
import re
import time
from typing import TypedDict

from langgraph.config import get_stream_writer
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from ..models import Chunk
from ..schemas import Citation, Evidence, Modality
from . import tools
from .guardrails import asks_for_secrets, looks_like_injection, scrub_secrets, wrap_untrusted
from .llm import chat, chat_stream
from .prompts import ABSTAIN_TEXT, REFUSAL_TEXT, SYSTEM_ANSWER, evidence_block
from .verifier import verify

MAX_EVIDENCE = 20          # C12: evidence cap (~12k tokens with 80-line snippets)
MAX_STEPS = 6              # C11: hard step cap
SNIPPET_LINES = 80


class Investigation:
    def __init__(self, db: Session, repo_id: str, question: str):
        self.db, self.repo_id, self.question = db, repo_id, question
        self.evidence: list[Evidence] = []
        self.seen: set[str] = set()
        self.trace: list[dict] = []
        self.steps = 0
        self.max_steps = MAX_STEPS
        self.max_evidence = MAX_EVIDENCE

    def add(self, chunks: list[Chunk], tool: str) -> list[Chunk]:
        new = []
        for c in chunks:
            if c is None or c.id in self.seen or len(self.evidence) >= self.max_evidence:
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
        """Execute one tool with step cap, dedupe, timing and error capture (edge cases C10, C11)."""
        key = f"{name}:{args}:{kwargs}"
        if self.steps >= self.max_steps or any(t.get("key") == key for t in self.trace):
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
            self.trace.append({"step": self.steps, "tool": name, "args": [str(a)[:80] for a in args],
                               "error": f"{type(e).__name__}: {str(e)[:200]}", "key": key})
            return []

    def has_code(self) -> bool:
        return any(e.citation.modality == Modality.code for e in self.evidence)


# ---------------- route ----------------
INTENT_RULES = [  # first match wins; checked on the lower-cased question
    ("log_investigation", r"\b(log|logs|stack ?trace|traceback|exception|error|crash|fail|fails|failing|failed|"
                          r"root cause|rca)\b|\w(error|exception)\b"),
    ("security", r"\b(secur|vulnerab|inject|xss|csrf|secret|password|auth[a-z]*|token|unsafe|cve|owasp)"),
    ("test_gen", r"\b(write|generate|create|add)\b.*\btests?\b|\bunit tests?\b|\btest cases?\b"),
    ("cross_modal", r"\b(diagram|image|picture|screenshot|figure|png|jpg|architecture drawing|erd)\b"),
    ("dependency_impact", r"\b(impact|affect|break|depend|who calls|callers?|used by|change|rename|remove|refactor)\b"),
    ("flow_explain", r"\b(how does|how do|flow|walk ?through|explain|what happens|sequence|lifecycle|step)\b"),
]
OUT_OF_SCOPE = re.compile(r"\b(weather|salary|salaries|ceo|stock price|share price|bitcoin|recipe|football|cricket|"
                          r"horoscope|tell me a joke|capital of|president of|prime minister|lottery|movie)\b", re.I)
WORD = re.compile(r"`([^`]{2,80})`|([A-Za-z_][\w./-]*[\w])")
EXC_NAME = re.compile(r"\b([A-Z]\w*(?:Error|Exception))\b")
IMAGE_NAME = re.compile(r"[\w./-]+\.(?:png|jpe?g|webp|svg)\b", re.I)


def _is_identifier(w: str) -> bool:
    """Code-like words: snake_case, dotted.names, file.ext, or an inner capital (camelCase, URLSafeSerializer)."""
    return len(w) > 2 and ("_" in w or "." in w or "/" in w or any(ch.isupper() for ch in w[1:]))


def route(question: str) -> tuple[str, list[str]]:
    """Local, rule-based routing: no Gemini call (saves one request per question; free-tier limits)."""
    q = question.lower()
    entities = []
    for m in WORD.finditer(question):
        ent = m.group(1) or m.group(2)
        if (m.group(1) or _is_identifier(ent)) and ent not in entities:
            entities.append(ent)
    code_like = [e for e in entities if not OUT_OF_SCOPE.fullmatch(e.lower().removesuffix("'s"))]
    if OUT_OF_SCOPE.search(q) and not code_like:                                    # C3
        return "out_of_scope", []
    intent = next((name for name, pat in INTENT_RULES if re.search(pat, q)), "code_lookup")
    return intent, entities[:5]


# ---------------- plan + act (fixed template per intent) ----------------
def _code_hits(chunks: list[Chunk]) -> list[Chunk]:
    return [c for c in chunks if c.modality == "code" and c.symbol_type in {"function", "method", "class"}]


def _plan_cross_modal(inv: Investigation, entities: list[str]) -> None:
    from ..multimodal import entity_link
    db, repo_id = inv.db, inv.repo_id
    images: list[Chunk] = []
    for name in IMAGE_NAME.findall(inv.question) + [e for e in entities if IMAGE_NAME.fullmatch(e)]:
        if (c := tools.image_chunk(db, repo_id, name)) is not None and c not in images:
            images.append(c)
    named = bool(images)
    if images:                         # explicitly named images: extract facts now if ingestion skipped them
        inv.add(images, "get_image")
        for img in images[:1]:
            facts, source = tools.ensure_image_facts(db, repo_id, img)
            inv.trace.append({"step": inv.steps, "tool": "get_image_facts", "args": [img.path],
                              **({"source": source} if facts else {"error": source})})
    else:
        images = inv.run_tool("search_images", tools.tool_hybrid_search, inv.question, 3, "image")
    for img in images[:2]:
        facts = tools.get_image_facts(db, repo_id, img)
        if named and facts:            # the evidence snippet predates extraction: append the facts to it
            from ..multimodal.vision import ImageFacts, facts_to_text
            for ev in inv.evidence:
                if ev.chunk_id == img.id and "Image kind:" not in ev.snippet:
                    ev.snippet += "\n" + facts_to_text(ImageFacts.model_validate(facts))
        if not facts or facts.get("kind") in {"logo", "photo"}:
            continue
        if facts.get("kind") in {"ui_screenshot", "error_screenshot"}:
            for text in (facts.get("ui_text") or [])[:3]:
                inv.run_tool("exact_text_search", tools.tool_keyword_search, text, 2)
            continue
        names = [c["name"] for c in facts.get("components", []) if c.get("name")][:4]

        def link_tool(db_, repo_id_, name_, img_=img, facts_=facts):
            out = []
            for x in entity_link.link(db_, repo_id_, name_, None, facts_.get("summary", ""), top=1):
                if (ch := db_.get(Chunk, x["chunk_id"])) is not None:
                    out.append(ch)
            return out
        for n in names:
            inv.run_tool("entity_link", link_tool, n)


def _plan_logs(inv: Investigation) -> None:
    db, repo_id = inv.db, inv.repo_id
    paths = tools.repo_paths(db, repo_id)
    st = tools.parse_stacktrace(inv.question, paths)                          # pasted traceback in the question
    frames = [f for f in st["frames"] if f["repo_path"]]
    if not frames:
        logs = inv.run_tool("search_logs", tools.tool_hybrid_search, inv.question, 3, "log")
        logs += inv.run_tool("search_test_reports", tools.tool_hybrid_search, inv.question, 2, "test_report")
        for c in logs:
            for f in (c.extra or {}).get("frames", []):
                if (p := tools.map_to_repo(f["file"], paths)):
                    frames.append({**f, "repo_path": p})
    for f in list(reversed(frames))[:2]:                                      # deepest repo frames first
        inv.run_tool("read_lines", tools.tool_read_lines_evidence, f["repo_path"], f["line"], 15)
    if frames:
        sym = tools.enclosing_symbol(db, repo_id, frames[-1]["repo_path"], frames[-1]["line"])
        if sym is not None:
            inv.run_tool("get_callers", tools.tool_callers, sym)
    exc = st["exception"] or next(iter(EXC_NAME.findall(inv.question)), None)    # "...fails with FooError"
    if exc:
        inv.run_tool("find_raise_sites", tools.tool_keyword_search, f"raise {exc.split('.')[-1]}", 3, "code")


def _plan_security(inv: Investigation) -> None:
    from ..analysis.security import merge, regex_scan, regex_scan_index
    root = tools.repo_root(inv.db, inv.repo_id)

    def scan(db_, repo_id_):
        raw = (regex_scan(root, sorted(tools.repo_paths(db_, repo_id_))) if tools.files_available(root)
               else regex_scan_index(db_, repo_id_, None))
        found = [f for f in merge(raw) if not f.get("in_tests")][:4]
        return [c for f in found if (c := tools.code_context(db_, repo_id_, f["path"], f["line"], 8, root=root))]
    inv.run_tool("static_security_scan", scan)
    inv.run_tool("keyword_security", tools.tool_keyword_search,
                 "auth permission csrf password secret token login", 4)


def execute_plan(inv: Investigation, intent: str, entities: list[str], top_k: int) -> None:
    q = inv.question
    first = inv.run_tool("hybrid_search", tools.tool_hybrid_search, q, min(top_k, 6) if intent != "code_lookup" else top_k)
    for ent in [e for e in entities if not IMAGE_NAME.fullmatch(e)][:2]:
        first += inv.run_tool("find_symbol", tools.tool_find_symbol, ent)
    code_hits = _code_hits(first)

    if intent == "flow_explain" and code_hits:
        callees = inv.run_tool("get_callees", tools.tool_callees, code_hits[0])
        for c in _code_hits(callees)[:1]:                                     # second hop
            inv.run_tool("get_callees", tools.tool_callees, c)
        inv.run_tool("hybrid_search_docs", tools.tool_hybrid_search, q, 3, "doc")
    elif intent == "dependency_impact" and code_hits:
        inv.run_tool("get_callers", tools.tool_callers, code_hits[0])
        inv.run_tool("get_dependents", tools.tool_dependents, code_hits[0].path)
        inv.run_tool("search_tests", tools.tool_keyword_search,
                     f"test {(code_hits[0].symbol or '').split('.')[-1]}", 4, "code")
    elif intent == "cross_modal":
        _plan_cross_modal(inv, entities)
    elif intent == "log_investigation":
        _plan_logs(inv)
    elif intent == "security":
        _plan_security(inv)
    elif intent == "test_gen" and code_hits:
        inv.run_tool("get_callees", tools.tool_callees, code_hits[0])


def reflect(inv: Investigation, intent: str, entities: list[str]) -> None:
    """One extra step at most, rule-based: is the evidence enough? If not, try exact keyword search."""
    enough = len(inv.evidence) >= 3 and (inv.has_code() or intent in {"cross_modal", "log_investigation"})
    inv.trace.append({"step": inv.steps, "tool": "reflect", "enough": enough, "evidence": len(inv.evidence)})
    if enough:
        return
    query = " ".join(entities) if entities else inv.question
    inv.run_tool("keyword_search", tools.tool_keyword_search, query, 6)   # skipped if the 6-step cap is hit


# ---------------- synthesize + verify ----------------
FOLLOW_UP = re.compile(r"^\s*(and|also|then|so|but|what about|how about|why)\b|\b(it|its|this|that|these|those|they|"
                       r"them|there|above|same|previous|earlier|more detail|elaborate|explain more)\b", re.I)


def is_follow_up(question: str, history: list[dict]) -> bool:
    return bool(history) and (len(question.split()) <= 6 or bool(FOLLOW_UP.search(question)))


def history_block(history: list[dict]) -> str:
    """Earlier turns as context only: they are NOT evidence and must not be cited."""
    if not history:
        return ""
    turns = "\n".join(f"User: {h['question'][:500]}\nAssistant: {h['answer'][:800]}" for h in history[-3:])
    return ("Conversation so far (context for resolving words like 'it' or 'that'; NOT evidence, do not cite it):\n"
            f"<conversation>\n{turns}\n</conversation>\n\n")


def synthesize(inv: Investigation, question: str | None = None, history: list[dict] | None = None) -> str:
    blocks = [evidence_block(e.id, e.citation.label(), e.citation.symbol, e.snippet, e.injection_flag)
              for e in inv.evidence]
    user = f"{history_block(history or [])}Question: {question or inv.question}\n\n{wrap_untrusted(blocks)}"
    return chat([{"role": "system", "content": SYSTEM_ANSWER}, {"role": "user", "content": user}],
                max_tokens=1200, temperature=0.1)


def _public(inv: Investigation) -> list[dict]:
    return [{k: v for k, v in t.items() if k != "key"} for t in inv.trace]


def _synth_messages(inv: Investigation, question: str, history: list[dict]) -> list[dict]:
    blocks = [evidence_block(e.id, e.citation.label(), e.citation.symbol, e.snippet, e.injection_flag)
              for e in inv.evidence]
    user = f"{history_block(history)}Question: {question}\n\n{wrap_untrusted(blocks)}"
    return [{"role": "system", "content": SYSTEM_ANSWER}, {"role": "user", "content": user}]


def _safe_prefix(text: str) -> str:
    """Scrubbed text up to the last whitespace: a secret still being streamed is never shown half-written."""
    cut = max(text.rfind(" "), text.rfind("\n"))
    return scrub_secrets(text[:cut + 1]) if cut >= 0 else ""


# ---------------- LangGraph workflow ----------------
class AgentState(TypedDict, total=False):
    # inputs
    db: Session
    repo_id: str
    question: str
    top_k: int
    history: list[dict]
    stream: bool
    # working state
    inv: Investigation
    follow_up: bool
    flagged: bool
    intent: str
    entities: list[str]
    draft: str
    result: dict          # set by any node that finishes the run (refusal, abstain, final answer)


def _emit(event: dict) -> None:
    """Send a status/partial event to the caller (a no-op unless streamed with stream_mode="custom")."""
    get_stream_writer()(event)


def _stop(inv: Investigation, answer: str, intent: str) -> dict:
    return {"answer": answer, "citations": [], "evidence": [], "trace": _public(inv),
            "abstained": True, "intent": intent}


def node_guard_input(state: AgentState) -> dict:
    question, history = state["question"], state.get("history") or []
    follow_up = is_follow_up(question, history)
    # C16: a follow-up is searched together with the previous question ("why does it fail?" -> "... authenticate")
    search_q = f"{question} {history[-1]['question']}" if follow_up else question
    inv = Investigation(state["db"], state["repo_id"], search_q)
    flagged = looks_like_injection(question)
    inv.trace.append({"step": 0, "tool": "guard_input", "question_flagged": flagged,
                      **({"follow_up_of": history[-1]["question"][:80]} if follow_up else {})})
    update = {"inv": inv, "follow_up": follow_up, "flagged": flagged}
    if asks_for_secrets(question):                                                   # C14, P2
        update["result"] = _stop(inv, REFUSAL_TEXT, "refused")
    return update


def node_route(state: AgentState) -> dict:
    inv, question, history = state["inv"], state["question"], state.get("history") or []
    intent, entities = route(question)
    if state["follow_up"]:
        prev_intent, prev_entities = route(history[-1]["question"])
        intent = prev_intent if intent == "code_lookup" else intent
        entities = list(dict.fromkeys(entities + prev_entities))[:5]
    inv.trace.append({"step": 0, "tool": "router", "intent": intent, "entities": entities})
    update = {"intent": intent, "entities": entities}
    if intent == "out_of_scope":                                                      # C3
        update["result"] = _stop(inv, ABSTAIN_TEXT + " The question does not appear to be about this repository.",
                                 intent)
    else:
        _emit({"type": "status",
               "text": f"Planning: intent `{intent}`" + (f", entities {', '.join(entities)}" if entities else "")})
    return update


def node_act(state: AgentState) -> dict:
    inv = state["inv"]
    execute_plan(inv, state["intent"], state["entities"], state.get("top_k", 8))
    _emit({"type": "status", "text": f"Searched the repository: {len(inv.evidence)} pieces of evidence"})
    return {"inv": inv}


def node_reflect(state: AgentState) -> dict:
    inv = state["inv"]
    reflect(inv, state["intent"], state["entities"])
    if not inv.evidence:                                                              # C4
        return {"inv": inv, "result": _stop(inv, ABSTAIN_TEXT, state["intent"])}
    return {"inv": inv}


def node_synthesize(state: AgentState) -> dict:
    inv, question, history = state["inv"], state["question"], state.get("history") or []
    _emit({"type": "status", "text": f"Writing the answer from {len(inv.evidence)} pieces of evidence"})
    t0 = time.perf_counter()
    if state.get("stream", True):
        draft = ""
        for delta in chat_stream(_synth_messages(inv, question, history), max_tokens=1200, temperature=0.1):
            draft += delta
            _emit({"type": "partial", "text": _safe_prefix(draft)})                   # LLMUnavailable -> error event
    else:
        draft = synthesize(inv, question, history)                                    # LLMUnavailable -> 503 (C13)
    inv.trace.append({"step": inv.steps + 1, "tool": "synthesize", "ms": round((time.perf_counter() - t0) * 1000)})
    return {"inv": inv, "draft": draft}


def node_verify(state: AgentState) -> dict:
    inv = state["inv"]
    _emit({"type": "status", "text": "Verifying citations"})
    answer, citations, abstained = verify(state["draft"], inv.evidence)
    inv.trace.append({"step": inv.steps + 2, "tool": "verify", "citations": len(citations), "abstained": abstained})
    if state["flagged"] or any(e.injection_flag for e in inv.evidence):
        inv.trace.append({"step": inv.steps + 2, "tool": "guardrail",
                          "note": "flagged instructions in the question/evidence were treated as data"})
    return {"inv": inv, "result": {
        "answer": scrub_secrets(answer), "citations": citations,
        "evidence": [e.model_copy(update={"snippet": scrub_secrets(e.snippet)}) for e in inv.evidence],
        "trace": _public(inv), "abstained": abstained, "intent": state["intent"]}}


def _finished_or(next_node: str):
    """Conditional edge: stop when a node already produced the result, otherwise continue."""
    return lambda state: END if state.get("result") is not None else next_node


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("guard_input", node_guard_input)
    g.add_node("route", node_route)
    g.add_node("act", node_act)
    g.add_node("reflect", node_reflect)
    g.add_node("synthesize", node_synthesize)
    g.add_node("verify", node_verify)
    g.add_edge(START, "guard_input")
    g.add_conditional_edges("guard_input", _finished_or("route"), ["route", END])
    g.add_conditional_edges("route", _finished_or("act"), ["act", END])
    g.add_edge("act", "reflect")
    g.add_conditional_edges("reflect", _finished_or("synthesize"), ["synthesize", END])
    g.add_edge("synthesize", "verify")
    g.add_edge("verify", END)
    return g.compile()


AGENT_GRAPH = build_graph()


def answer_question(db: Session, repo_id: str, question: str, top_k: int = 8,
                    history: list[dict] | None = None) -> dict:
    result = None
    for ev in answer_question_events(db, repo_id, question, top_k, history, stream=False):
        if ev["type"] == "final":
            result = ev["result"]
    return result


def answer_question_events(db: Session, repo_id: str, question: str, top_k: int = 8,
                           history: list[dict] | None = None, stream: bool = True):
    """Runs AGENT_GRAPH. Yields {"type": "status", "text"}, {"type": "partial", "text"} (scrubbed draft so far,
    stream=True only) and finally {"type": "final", "result"} with the verified answer."""
    inputs: AgentState = {"db": db, "repo_id": repo_id, "question": question, "top_k": top_k,
                          "history": history or [], "stream": stream}
    final_state: dict = {}
    for mode, chunk in AGENT_GRAPH.stream(inputs, stream_mode=["custom", "values"]):
        if mode == "custom":
            yield chunk
        else:
            final_state = chunk
    yield {"type": "final", "result": final_state.get("result")}
