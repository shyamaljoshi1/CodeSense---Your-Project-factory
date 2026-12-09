"""POST /api/generate-tests: suggested unit tests, returned for review, NEVER executed."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..agent.byot import LLMConfig, use_llm
from ..agent.llm import LLMBadRequest, LLMRateLimited, LLMUnavailable
from .llm_errors import MODEL_REJECTED, unavailable_msg
from ..analysis import testgen
from ..auth.deps import get_current_user, get_owned_repo, require_llm, require_ready
from ..db import get_db
from ..models import User
from ..schemas import GenerateTestsIn, GenerateTestsOut

router = APIRouter(prefix="/api", tags=["tests"])


@router.post("/generate-tests", response_model=GenerateTestsOut)
def generate_tests(body: GenerateTestsIn, db: Session = Depends(get_db), user: User = Depends(get_current_user),
                   llm: LLMConfig = Depends(require_llm)):
    repo = get_owned_repo(body.repo_id, db, user)
    require_ready(repo)
    try:
        with use_llm(llm):
            return testgen.run(db, body)
    except NotImplementedError as e:
        raise HTTPException(501, str(e))
    except LookupError as e:                                                          # TG1
        raise HTTPException(404, str(e))
    except LLMUnavailable as e:
        raise HTTPException(429 if isinstance(e, LLMRateLimited) else 503, unavailable_msg(e))
    except LLMBadRequest:
        raise HTTPException(502, MODEL_REJECTED)
    except ValueError as e:                                                           # unparseable LLM JSON
        raise HTTPException(502, f"LLM returned invalid output: {str(e)[:120]}")
