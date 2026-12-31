"""Saved chats. Every exchange is stored locally."""

from datetime import datetime

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, update

from app.api import SessionDependency, require_profile
from app.database import ChatSession, ChatTurn, Database
from app.maintenance import delete_sessions


router = APIRouter(prefix="/profiles/{profile_id}", tags=["Saved chats"])
HISTORY_TURNS = 20
HISTORY_CHARS = 6000


class SessionInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(default="New chat", min_length=1, max_length=200)


class SessionOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    title: str
    revision: int
    turn_count: int
    created_at: datetime


class SourceMessage(BaseModel):
    message_id: str | None = None
    speaker: str | None = None
    timestamp: datetime | None = None
    quote: str


class TurnOutput(BaseModel):
    id: str
    role: str
    content: str
    sources: list[SourceMessage]


class TurnPage(BaseModel):
    items: list[TurnOutput]
    total: int


def require_session(session, profile_id, session_id) -> ChatSession:
    record = session.get(ChatSession, session_id)
    if record is None or record.profile_id != profile_id:
        raise HTTPException(404, "Chat not found in this profile")
    return record


def full_text(turn: ChatTurn) -> str:
    # Chats from earlier versions stored a closing question separately.
    return turn.content + ("\n" + turn.follow_up_question if turn.follow_up_question else "")


@router.post("/sessions", response_model=SessionOutput, status_code=201)
def create_session(profile_id: str, body: SessionInput, session: SessionDependency):
    require_profile(session, profile_id)
    record = ChatSession(profile_id=profile_id, title=body.title)
    session.add(record)
    session.commit()
    return record


@router.get("/sessions", response_model=list[SessionOutput])
def list_sessions(profile_id: str, session: SessionDependency,
                  limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    require_profile(session, profile_id)
    return session.scalars(select(ChatSession).where(ChatSession.profile_id == profile_id).order_by(
        ChatSession.created_at.desc(), ChatSession.id,
    ).limit(limit).offset(offset)).all()


@router.get("/sessions/{session_id}", response_model=SessionOutput)
def inspect_session(profile_id: str, session_id: str, session: SessionDependency):
    return require_session(session, profile_id, session_id)


@router.delete("/sessions/{session_id}", status_code=204)
def delete_session(profile_id: str, session_id: str, session: SessionDependency):
    require_session(session, profile_id, session_id)
    delete_sessions(session, [session_id])
    session.commit()
    return Response(status_code=204)


@router.get("/sessions/{session_id}/turns", response_model=TurnPage)
def list_turns(profile_id: str, session_id: str, session: SessionDependency,
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    record = require_session(session, profile_id, session_id)
    turns = session.scalars(select(ChatTurn).where(ChatTurn.session_id == session_id).order_by(
        ChatTurn.sequence_number,
    ).limit(limit).offset(offset))
    return {"total": record.turn_count, "items": [
        {"id": turn.id, "role": turn.role, "content": full_text(turn), "sources": turn.citations} for turn in turns
    ]}


def load_history(session, profile_id: str, session_id: str, revision: int) -> list[dict]:
    record = require_session(session, profile_id, session_id)
    if record.revision != revision:
        raise HTTPException(409, "This chat changed in another tab. Reload it before sending another message.")
    turns = session.scalars(select(ChatTurn).where(ChatTurn.session_id == session_id).order_by(
        ChatTurn.sequence_number.desc(),
    ).limit(HISTORY_TURNS))
    history: list[dict] = []
    remaining = HISTORY_CHARS
    for turn in turns:
        text = full_text(turn)
        remaining -= len(text)
        if remaining < 0:
            break
        history.insert(0, {"role": turn.role, "content": text})
    # A model expects the oldest message to come from the user.
    return history[1:] if history and history[0]["role"] == "assistant" else history


def persist_exchange(database: Database, session_id: str, revision: int, message: str, answer: str,
                     sources: list[SourceMessage], model: str) -> int:
    with database.sessions.begin() as session:
        changed = session.execute(update(ChatSession).where(
            ChatSession.id == session_id, ChatSession.revision == revision,
        ).values(revision=revision + 1, turn_count=ChatSession.turn_count + 2))
        if not changed.rowcount:
            raise HTTPException(409, "This chat changed while the reply was being written. Reload before retrying.")
        count = session.scalar(select(ChatSession.turn_count).where(ChatSession.id == session_id))
        session.add(ChatTurn(session_id=session_id, sequence_number=count - 1, role="user", content=message))
        session.add(ChatTurn(session_id=session_id, sequence_number=count, role="assistant", content=answer, model=model,
                             citations=[item.model_dump(mode="json") for item in sources]))
    return revision + 1
