"""Citation verifier and abstention (edge cases C4, C7, C8)."""
import re

from ..schemas import Citation, Evidence
from .prompts import ABSTAIN_TEXT

MARKER = re.compile(r"\[(\d{1,3})\]")
FACTUAL = re.compile(r"(`[^`]+`|\w+\.\w{1,5}\b|\w+\(\)|\b[a-z]+_[a-z_]+\b|\b\d+\b)")


def verify(answer: str, evidence: list[Evidence]) -> tuple[str, list[Citation], bool]:
    """Return (clean_answer, citations, abstained)."""
    if ABSTAIN_TEXT.lower() in answer.lower() or not evidence:
        return answer if evidence else ABSTAIN_TEXT, [], True
    by_id = {e.id: e for e in evidence}
    used: dict[int, Citation] = {}

    def keep(m: re.Match) -> str:
        n = int(m.group(1))
        if n in by_id:
            used[n] = by_id[n].citation
            return m.group(0)
        return ""                                                   # C7: invalid marker removed

    cleaned = MARKER.sub(keep, answer)
    sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z`*-])", cleaned)
    factual = [s for s in sentences if FACTUAL.search(s)]
    supported = [s for s in factual if MARKER.search(s)]
    if not used or (factual and len(supported) / len(factual) < 0.5):
        return ABSTAIN_TEXT + "\n\nClosest evidence found: " + ", ".join(
            e.citation.label() for e in evidence[:5]), [], True
    return cleaned.strip(), [used[k] for k in sorted(used)], False
