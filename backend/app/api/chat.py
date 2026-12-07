"""POST /api/chat: Agentic RAG with evidence-backed citations, saved into a conversation of the project.

conversation_id omitted -> a new conversation is created (titled with the question).
conversation_id given   -> the question continues that chat; the last 3 turns are used for follow-ups (C16).
Nothing is saved when the LLM fails (503/502), so a failed question can simply be asked again.
"""
import json
import logging

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..agent.agent import answer_question, answer_question_events
from ..agent.llm import LLMBadRequest, LLMUnavailable
from ..auth.deps import get_current_user, get_owned_repo, require_ready
from ..db import SessionLocal, get_db
from ..models import Repository, User
from ..schemas import ChatIn, ChatOut
from .conversations import create_conversation, get_owned_conversation, history, save_turn

router = APIRouter(prefix="/api", tags=["chat"])
log = logging.getLogger(__name__)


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


@router.post("/chat/stream")
def chat_stream(body: ChatIn, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    """Same as /api/chat, streamed as NDJSON: {"type":"status"|"partial"|"final"|"error", ...}, one per line.
    The final event carries the ChatOut fields plus conversation_id / message_id. Nothing is saved on error."""
    repo = get_owned_repo(body.repo_id, db, user)          # 401/403/404/409 before the stream starts
    require_ready(repo)
    conv = get_owned_conversation(body.conversation_id, db, user, repo.id) if body.conversation_id else None
    past = history(db, conv) if conv else []
    repo_id, user_id, conv_id = repo.id, user.id, conv.id if conv else None

    def line(obj: dict) -> str:
        return json.dumps(obj, default=str) + "\n"

    def events():
        s = SessionLocal()                                  # own session: the request's one may close first
        try:
            for ev in answer_question_events(s, repo_id, body.question, body.top_k, history=past):
                if ev["type"] != "final":
                    yield line(ev)
                    continue
                out = ChatOut(**ev["result"])
                r, u = s.get(Repository, repo_id), s.get(User, user_id)
                c = get_owned_conversation(conv_id, s, u, repo_id) if conv_id else create_conversation(s, r, u, None)
                message_id = save_turn(s, c, body.question, out.model_dump(mode="json"))
                final = out.model_copy(update={"conversation_id": c.id, "message_id": message_id})
                yield line({"type": "final", "result": final.model_dump(mode="json")})
        except LLMUnavailable:
            yield line({"type": "error", "status": 503, "detail": "LLM provider unavailable, try again shortly"})
        except LLMBadRequest:
            yield line({"type": "error", "status": 502, "detail": "LLM request rejected: check LLM_MODEL / GEMINI_API_KEY"})
        except Exception:
            log.exception("chat stream failed")
            yield line({"type": "error", "status": 500, "detail": "internal error while answering"})
        finally:
            s.close()

    return StreamingResponse(events(), media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
