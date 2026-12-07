"""POST /api/chat: Agentic RAG with evidence-backed citations, saved into a conversation of the project.

conversation_id omitted -> a new conversation is created (titled with the question).
conversation_id given   -> the question continues that chat; the last 3 turns are used for follow-ups (C16).
Nothing is saved when the LLM fails (503/502), so a failed question can simply be asked again.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..agent.agent import answer_question
from ..agent.llm import LLMBadRequest, LLMUnavailable
from ..auth.deps import get_current_user, get_owned_repo, require_ready
from ..db import get_db
from ..models import User
from ..schemas import ChatIn, ChatOut
from .conversations import create_conversation, get_owned_conversation, history, save_turn

router = APIRouter(prefix="/api", tags=["chat"])


@router.post("/chat", response_model=ChatOut)
def chat(body: ChatIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    repo = get_owned_repo(body.repo_id, db, user)
    require_ready(repo)
    conv = get_owned_conversation(body.conversation_id, db, user, repo.id) if body.conversation_id else None
    past = history(db, conv) if conv else []
    try:
        result = answer_question(db, repo.id, body.question, body.top_k, history=past)
    except LLMUnavailable:
        raise HTTPException(503, "LLM provider unavailable, try again shortly")
    except LLMBadRequest:
        raise HTTPException(502, "LLM request rejected: check LLM_MODEL / GEMINI_API_KEY")       # C13
    out = ChatOut(**result)
    if conv is None:
        conv = create_conversation(db, repo, user, None)
    message_id = save_turn(db, conv, body.question, out.model_dump(mode="json"))
    return out.model_copy(update={"conversation_id": conv.id, "message_id": message_id})
