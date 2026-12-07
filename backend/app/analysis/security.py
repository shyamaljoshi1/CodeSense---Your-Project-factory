"""Phase 2: static security analysis (ARCHITECTURE §13). Never executes repository code.

Steps: bandit -f json -r <repo or target> (subprocess on files only) + regex rules (secrets, eval/exec,
shell=True, pickle.loads, yaml.load, raw SQL formatting, DEBUG=True, ALLOWED_HOSTS ['*'], csrf_exempt)
-> dedupe by file:line -> read_lines ±10 -> LLM explanation labelled POTENTIAL. tests/ findings downgraded (N10).
"""
from sqlalchemy.orm import Session

from ..schemas import AnalyzeIn, AnalyzeOut


def run(db: Session, req: AnalyzeIn) -> AnalyzeOut:
    raise NotImplementedError("Phase 2: security")
