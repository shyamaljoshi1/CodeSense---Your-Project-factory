"""POST /api/analyze: targeted investigations (fixed tool plans + LLM synthesis)."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..agent.byot import LLMConfig, use_llm
from ..agent.llm import LLMBadRequest, LLMRateLimited, LLMUnavailable
from .llm_errors import MODEL_REJECTED, unavailable_msg
from ..analysis import architecture, impact, log_rca, security
from ..auth.deps import get_current_user, get_owned_repo, require_llm, require_ready
from ..db import get_db
from ..models import User
from ..schemas import AnalyzeIn, AnalyzeOut

router = APIRouter(prefix="/api", tags=["analyze"])

MODES = {"architecture_consistency": (architecture.run, "artefact_ref"),
         "log_rca": (log_rca.run, "log_text"),
         "security": (security.run, None),
         "impact": (impact.run, "target")}


@router.post("/analyze", response_model=AnalyzeOut)
def analyze(body: AnalyzeIn, db: Session = Depends(get_db), user: User = Depends(get_current_user),
            llm: LLMConfig = Depends(require_llm)):
    repo = get_owned_repo(body.repo_id, db, user)
    require_ready(repo)
    fn, required = MODES[body.mode]
    if required and not getattr(body, required):                                     # N2
        raise HTTPException(422, f"mode '{body.mode}' requires field '{required}'")
    try:
        with use_llm(llm):
            return fn(db, body)
    except NotImplementedError as e:
        raise HTTPException(501, str(e))
    except LookupError as e:                                                          # N3, N11
        raise HTTPException(404, str(e))
    except LLMUnavailable as e:
        raise HTTPException(429 if isinstance(e, LLMRateLimited) else 503, unavailable_msg(e))
    except LLMBadRequest:
        raise HTTPException(502, MODEL_REJECTED)
    except ValueError as e:                                                           # unparseable LLM JSON
        raise HTTPException(502, f"LLM returned invalid output: {str(e)[:120]}")
