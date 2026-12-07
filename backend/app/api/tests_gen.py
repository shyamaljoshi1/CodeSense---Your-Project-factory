"""POST /api/generate-tests: suggested unit tests, returned for review, NEVER executed."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..agent.llm import LLMBadRequest, LLMUnavailable
from ..analysis import testgen
from ..auth.deps import get_current_user, get_owned_repo, require_ready
from ..db import get_db
from ..models import User
from ..schemas import GenerateTestsIn, GenerateTestsOut

router = APIRouter(prefix="/api", tags=["tests"])


@router.post("/generate-tests", response_model=GenerateTestsOut)
def generate_tests(body: GenerateTestsIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    repo = get_owned_repo(body.repo_id, db, user)
    require_ready(repo)
    try:
        return testgen.run(db, body)
    except NotImplementedError as e:
        raise HTTPException(501, str(e))
    except LookupError as e:                                                          # TG1
        raise HTTPException(404, str(e))
    except LLMUnavailable:
        raise HTTPException(503, "LLM provider unavailable, try again shortly")
    except LLMBadRequest:
        raise HTTPException(502, "LLM request rejected: check LLM_MODEL / GEMINI_API_KEY")
    except ValueError as e:                                                           # unparseable LLM JSON
        raise HTTPException(502, f"LLM returned invalid output: {str(e)[:120]}")
