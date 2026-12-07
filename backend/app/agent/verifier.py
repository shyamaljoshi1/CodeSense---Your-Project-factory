"""Citation verifier and abstention (edge cases C4, C7, C8).

1. Every [n] must point into the evidence list; invalid markers are removed (C7).
2. Cited line ranges must be sane (start <= end); otherwise the citation is dropped.
3. File paths named in the answer that are not in the evidence are marked "(unverified)" (C8).
4. Claim-support check: sentences stating a technical fact (identifier, path, number) need a [n].
   Abstain if the LLM abstained, nothing valid is cited, or more than 50% of factual sentences are uncited.
"""
import re

from ..schemas import Citation, Evidence
from .prompts import ABSTAIN_TEXT

MARKER = re.compile(r"\[(\d{1,3})\]")
FACTUAL = re.compile(r"(`[^`]+`|\w+\.\w{1,5}\b|\w+\(\)|\b[a-z]+_[a-z_]+\b|\b\d+\b)")
PATH = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)*[\w.-]+\.(?:py|pyi|js|jsx|ts|tsx|java|go|rb|php|rs|cs|cpp|c|h|vue|"
                  r"md|rst|txt|ya?ml|json|toml|ini|cfg|sql|html|png|jpe?g|svg|webp|pdf|log|xml))(?![\w/])")


def _valid(c: Citation) -> bool:
    return not (c.start_line and c.end_line and (c.start_line < 1 or c.end_line < c.start_line))


def flag_unverified_paths(answer: str, evidence: list[Evidence]) -> tuple[str, list[str]]:
    known = {e.citation.path for e in evidence} | {e.citation.image_ref for e in evidence if e.citation.image_ref}
    names = {k.rsplit("/", 1)[-1] for k in known}

    def ok(p: str) -> bool:
        return p in known or any(k.endswith("/" + p) or p.endswith("/" + k) for k in known) or \
            ("/" not in p and p in names)

    unverified: list[str] = []

    def sub(m: re.Match) -> str:
        p = m.group(1)
        if ok(p) or re.fullmatch(r"\d+(\.\d+)+", p):   # version numbers like 3.10.4 are not paths
            return p
        unverified.append(p)
        return f"{p} (unverified)"

    return PATH.sub(sub, answer), unverified


GROUPED = re.compile(r"\[(\d{1,3}(?:\s*[,;]\s*\d{1,3})+)\]")
RANGE = re.compile(r"\[(\d{1,3})\s*[-–]\s*(\d{1,3})\]")


def normalize_markers(text: str) -> str:
    """LLMs often write [1, 3] or [2-4]: rewrite to [1][3] / [2][3][4] so each marker is checked on its own."""
    text = GROUPED.sub(lambda m: "".join(f"[{n.strip()}]" for n in re.split(r"[,;]", m.group(1))), text)
    return RANGE.sub(lambda m: "".join(f"[{n}]" for n in range(int(m.group(1)), int(m.group(2)) + 1))
                     if 0 < int(m.group(2)) - int(m.group(1)) <= 10 else m.group(0), text)


def verify(answer: str, evidence: list[Evidence]) -> tuple[str, list[Citation], bool]:
    """Return (clean_answer, citations, abstained)."""
    answer = normalize_markers(answer)
    if ABSTAIN_TEXT.lower() in answer.lower() or not evidence:
        return answer if evidence else ABSTAIN_TEXT, [], True
    by_id = {e.id: e for e in evidence if _valid(e.citation)}
    used: dict[int, Citation] = {}

    def keep(m: re.Match) -> str:
        n = int(m.group(1))
        if n in by_id:
            used[n] = by_id[n].citation
            return m.group(0)
        return ""                                                   # C7: invalid marker removed

    cleaned = MARKER.sub(keep, answer)
    cleaned, _ = flag_unverified_paths(cleaned, evidence)           # C8
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z`*-])", cleaned)
    factual = [s for s in sentences if FACTUAL.search(s)]
    supported = [s for s in factual if MARKER.search(s)]
    if not used or (factual and len(supported) / len(factual) < 0.5):
        return ABSTAIN_TEXT + "\n\nClosest evidence found: " + ", ".join(
            e.citation.label() for e in evidence[:5]), [], True
    return cleaned.strip(), [used[k] for k in sorted(used)], False
