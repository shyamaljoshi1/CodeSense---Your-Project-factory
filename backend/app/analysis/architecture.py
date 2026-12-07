"""Phase 2: diagram <-> code consistency (ARCHITECTURE §10).

Steps: image facts -> entity_link each component -> for each diagram edge check code_graph path within 3 hops
-> label confirmed / not found in code / undocumented in diagram / unmapped -> LLM narrative with citations.
"""
from sqlalchemy.orm import Session

from ..schemas import AnalyzeIn, AnalyzeOut


def run(db: Session, req: AnalyzeIn) -> AnalyzeOut:
    raise NotImplementedError("Phase 2: architecture_consistency")
