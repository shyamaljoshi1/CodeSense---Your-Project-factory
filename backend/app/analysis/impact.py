"""Phase 2: change-impact analysis (ARCHITECTURE §14).

Steps: find_symbol(target) (404 + suggestions if missing, candidates if ambiguous: N11) -> callers depth 2
-> dependents depth 2 -> tests mentioning the symbol -> docs/OpenAPI mentions -> rank by graph distance -> LLM summary.
"""
from sqlalchemy.orm import Session

from ..schemas import AnalyzeIn, AnalyzeOut


def run(db: Session, req: AnalyzeIn) -> AnalyzeOut:
    raise NotImplementedError("Phase 2: impact")
