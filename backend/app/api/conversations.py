"""Saved chats per project (repository): list, create, open, rename, delete.

Every conversation belongs to one repository and one user. Another user's conversation, or a conversation of a
different repository, is reported as 404 (its existence is not revealed).
"""
from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth.deps import get_current_user, get_owned_repo
from ..db import get_db
from ..models import ChatMessage, Conversation, Repository, User
from ..schemas import ConversationDetailOut, ConversationIn, ConversationOut, MessageOut

router = APIRouter(prefix="/api", tags=["conversations"])
HISTORY_TURNS = 3          # follow-up questions see the last 3 question/answer pairs (edge case C16)


def get_owned_conversation(conversation_id: str, db: Session, user: User, repo_id: str | None = None) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.owner_id != user.id or (repo_id and conv.repo_id != repo_id):
        raise HTTPException(404, "conversation not found")
    return conv


def _out(db: Session, conv: Conversation) -> ConversationOut:
    n = db.scalar(select(func.count()).select_from(ChatMessage).where(ChatMessage.conversation_id == conv.id))
    return ConversationOut(id=conv.id, repo_id=conv.repo_id, title=conv.title, created_at=conv.created_at,
                           updated_at=conv.updated_at, message_count=n or 0)


def history(db: Session, conv: Conversation, turns: int = HISTORY_TURNS) -> list[dict]:
    """Last `turns` user/assistant pairs, oldest first: [{"question", "answer"}]."""
    rows = db.scalars(select(ChatMessage).where(ChatMessage.conversation_id == conv.id)
                      .order_by(ChatMessage.id.desc()).limit(turns * 2)).all()[::-1]
    out, q = [], None
    for m in rows:
        if m.role == "user":
            q = m.content
        elif q is not None:
            out.append({"question": q, "answer": m.content})
            q = None
    return out


def create_conversation(db: Session, repo: Repository, user: User, title: str | None) -> Conversation:
    conv = Conversation(repo_id=repo.id, owner_id=user.id, title=(title or "New chat").strip()[:200] or "New chat")
    db.add(conv)
    db.flush()
    return conv


def save_turn(db: Session, conv: Conversation, question: str, result: dict) -> int:
    """Store the question and the answer (with citations, evidence, trace) and bump the conversation."""
    db.add(ChatMessage(conversation_id=conv.id, role="user", content=question, payload={}))
    payload = {k: result.get(k) for k in ("citations", "evidence", "trace", "abstained", "intent")}
    msg = ChatMessage(conversation_id=conv.id, role="assistant", content=result["answer"], payload=payload)
    db.add(msg)
    if conv.title == "New chat":
        conv.title = question.strip().splitlines()[0][:80]
    conv.updated_at = func.now()
    db.commit()
    return msg.id


@router.get("/repository/{repo_id}/conversations", response_model=list[ConversationOut])
def list_conversations(repo_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    repo = get_owned_repo(repo_id, db, user)
    rows = db.scalars(select(Conversation).where(Conversation.repo_id == repo.id, Conversation.owner_id == user.id)
                      .order_by(Conversation.updated_at.desc())).all()
    return [_out(db, c) for c in rows]


@router.post("/repository/{repo_id}/conversations", response_model=ConversationOut, status_code=201)
def new_conversation(repo_id: str, body: ConversationIn | None = None, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    repo = get_owned_repo(repo_id, db, user)
    conv = create_conversation(db, repo, user, body.title if body else None)
    db.commit()
    return _out(db, conv)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetailOut)
def get_conversation(conversation_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    conv = get_owned_conversation(conversation_id, db, user)
    msgs = db.scalars(select(ChatMessage).where(ChatMessage.conversation_id == conv.id)
                      .order_by(ChatMessage.id)).all()
    return ConversationDetailOut(**_out(db, conv).model_dump(), messages=[
        MessageOut(id=m.id, role=m.role, content=m.content, payload=m.payload or {}, created_at=m.created_at)
        for m in msgs])


@router.patch("/conversations/{conversation_id}", response_model=ConversationOut)
def rename_conversation(conversation_id: str, body: ConversationIn, db: Session = Depends(get_db),
                        user: User = Depends(get_current_user)):
    conv = get_owned_conversation(conversation_id, db, user)
    if not (body.title or "").strip():
        raise HTTPException(422, "title must not be empty")
    conv.title = body.title.strip()[:200]
    db.commit()
    return _out(db, conv)


@router.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    conv = get_owned_conversation(conversation_id, db, user)
    db.query(ChatMessage).filter(ChatMessage.conversation_id == conv.id).delete()
    db.delete(conv)
    db.commit()
    return Response(status_code=204)
