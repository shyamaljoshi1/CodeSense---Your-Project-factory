"""POST /api/chat: Agentic RAG with evidence-backed citations."""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..agent.agent import answer_question
from ..agent.llm import LLMBadRequest, LLMUnavailable
from ..auth.deps import get_current_user, get_owned_repo, require_ready
from ..db import get_db
from ..models import User
from ..schemas import ChatIn, ChatOut

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    repo = get_owned_repo(body.repo_id, db, user)
    require_ready(repo)
    try:
        return ChatOut(**answer_question(db, repo.id, body.question, body.top_k))
    except LLMUnavailable:
        raise HTTPException(503, "LLM provider unavailable, try again shortly")
    except LLMBadRequest:
        raise HTTPException(502, "LLM request rejected: check LLM_MODEL / GEMINI_API_KEY")       # C13
