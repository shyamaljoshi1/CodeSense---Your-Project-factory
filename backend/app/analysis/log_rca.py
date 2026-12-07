"""Phase 2: log / test-report root-cause analysis (ARCHITECTURE §12).

Steps: parse_frames(log_text) -> map frame paths to repo by suffix (N8) -> deepest repo frame -> read_lines ±15
-> callers -> docs mentioning the exception -> LLM hypothesis + fix + confidence. No frames -> keyword path (N6);
only third-party frames -> report external failure (N7).
"""
from sqlalchemy.orm import Session

from ..schemas import AnalyzeIn, AnalyzeOut


def run(db: Session, req: AnalyzeIn) -> AnalyzeOut:
    raise NotImplementedError("Phase 2: log_rca")
