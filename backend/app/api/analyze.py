"""POST /api/analyze: targeted investigations (fixed tool plans + LLM synthesis)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..agent.llm import LLMBadRequest, LLMUnavailable
from ..analysis import architecture, impact, log_rca, security
from ..auth.deps import get_current_user, get_owned_repo, require_ready
from ..db import get_db
from ..models import User
from ..schemas import AnalyzeIn, AnalyzeOut

router = APIRouter(prefix="/api", tags=["analyze"])

MODES = {"architecture_consistency": (architecture.run, "artefact_ref"),
         "log_rca": (log_rca.run, "log_text"),
         "security": (security.run, None),
         "impact": (impact.run, "target")}


@router.post("/analyze", response_model=AnalyzeOut)
def analyze(body: AnalyzeIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    repo = get_owned_repo(body.repo_id, db, user)
    require_ready(repo)
    fn, required = MODES[body.mode]
    if required and not getattr(body, required):                                     # N2
        raise HTTPException(422, f"mode '{body.mode}' requires field '{required}'")
    try:
        return fn(db, body)
    except NotImplementedError as e:
        raise HTTPException(501, str(e))
    except LookupError as e:                                                          # N3, N11
        raise HTTPException(404, str(e))
    except LLMUnavailable:
        raise HTTPException(503, "LLM provider unavailable, try again shortly")
    except LLMBadRequest:
        raise HTTPException(502, "LLM request rejected: check LLM_MODEL / GEMINI_API_KEY")
    except ValueError as e:                                                           # unparseable LLM JSON
        raise HTTPException(502, f"LLM returned invalid output: {str(e)[:120]}")
