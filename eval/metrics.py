"""Retrieval and answer metrics. Only metrics computed here (or recorded by human review) are reported."""


def _norm(p: str) -> str:
    return (p or "").replace("\\", "/").lstrip("./").lower()


def match(ev: dict, gold: dict) -> bool:
    """ev: citation dict from the API; gold: {path, lines?}. Path match + optional line-range overlap."""
    ev_path = _norm(ev.get("image_ref") or ev.get("path"))
    if ev_path != _norm(gold["path"]) and not ev_path.endswith("/" + _norm(gold["path"])):
        return False
    if "lines" not in gold or not ev.get("start_line"):
        return True
    a, b = gold["lines"]
    return ev["start_line"] <= b and (ev.get("end_line") or ev["start_line"]) >= a


def recall_at_k(retrieved: list[dict], gold: list[dict], k: int) -> float | None:
    if not gold:
        return None  # N/A for abstention / injection questions (EV4)
    return sum(any(match(r, g) for r in retrieved[:k]) for g in gold) / len(gold)


def precision_at_k(retrieved: list[dict], gold: list[dict], k: int) -> float | None:
    if not gold:
        return None
    top = retrieved[:k]
    return sum(any(match(r, g) for g in gold) for r in top) / max(1, len(top))


def mrr(retrieved: list[dict], gold: list[dict]) -> float | None:
    if not gold:
        return None
    for i, r in enumerate(retrieved):
        if any(match(r, g) for g in gold):
            return 1.0 / (i + 1)
    return 0.0


def citation_accuracy(citations: list[dict], gold: list[dict]) -> float | None:
    """Share of cited items that match gold evidence (non-gold citations need judge/human review)."""
    if not citations or not gold:
        return None
    return sum(any(match(c, g) for g in gold) for c in citations) / len(citations)


def keyword_correctness(answer: str, must_include: list[str], must_not_include: list[str]) -> bool:
    low = answer.lower()
    return all(m.lower() in low for m in must_include) and not any(m.lower() in low for m in must_not_include)


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(sum(xs) / len(xs), 3) if xs else None
