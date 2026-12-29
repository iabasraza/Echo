"""Persistent new conversations and explicitly saved user statements."""

import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select, update

from app.api import SessionDependency, require_profile
from app.artifacts import tokens
from app.database import (
    ChatSession, ChatTurn, Database, LiveMemory, MemoryTerm, Message, PrivacyBoundary,
    Conversation, SessionMood, TurnContext, TurnExamples, TurnPersona, TurnStyle, new_id,
)
from app.memory_search import index_memory, profile_memories
from app.mood import Mood, read_mood, save_mood
from app.reply_examples import ExamplePreview, ExampleSource, PROMPT_CHARS, REPLY_CHARS


router = APIRouter(prefix="/profiles/{profile_id}", tags=["Sessions and live memory"])


class SessionInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    title: str = Field(default="New chat", min_length=1, max_length=200)


class SessionOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    profile_id: str
    title: str
    revision: int
    turn_count: int
    topic: str | None
    created_at: datetime


class SessionDetail(SessionOutput):
    mood: Mood


class MoodChange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0, strict=True)
    action: Literal["reset", "enable", "disable"]


class MemoryOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    session_id: str | None
    source_turn_id: str | None
    content: str
    active: bool
    created_at: datetime
    source: str = "live"


def require_session(session, profile_id, session_id):
    record = session.get(ChatSession, session_id)
    if record is None or record.profile_id != profile_id:
        raise HTTPException(404, "Chat session not found in this profile")
    return record


@router.post("/sessions", response_model=SessionOutput, status_code=201)
def create_session(profile_id: str, body: SessionInput, session: SessionDependency):
    require_profile(session, profile_id)
    record = ChatSession(profile_id=profile_id, title=body.title)
    session.add(record)
    session.commit()
    return record


@router.get("/sessions", response_model=list[SessionOutput])
def list_sessions(profile_id: str, session: SessionDependency, limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    require_profile(session, profile_id)
    return session.scalars(select(ChatSession).where(ChatSession.profile_id == profile_id).order_by(
        ChatSession.created_at, ChatSession.id,
    ).limit(limit).offset(offset)).all()


@router.get("/sessions/{session_id}", response_model=SessionDetail)
def inspect_session(profile_id: str, session_id: str, session: SessionDependency):
    require_profile(session, profile_id)
    record = require_session(session, profile_id, session_id)
    return SessionDetail(**SessionOutput.model_validate(record).model_dump(), mood=read_mood(session, session_id))


@router.patch("/sessions/{session_id}/mood", response_model=SessionDetail)
def change_mood(profile_id: str, session_id: str, body: MoodChange, session: SessionDependency):
    require_session(session, profile_id, session_id)
    # Invalidate any answer already in flight. A settings change is not an
    # exchange, so preserve the remaining follow-up cooldown.
    changed = session.execute(update(ChatSession).where(
        ChatSession.id == session_id, ChatSession.profile_id == profile_id, ChatSession.revision == body.revision,
    ).values(revision=body.revision + 1, last_follow_up_revision=ChatSession.last_follow_up_revision + 1))
    if not changed.rowcount:
        raise HTTPException(409, "Session changed. Reload before changing the mood.")
    current = read_mood(session, session_id)
    enabled = current.enabled if body.action == "reset" else body.action == "enable"
    save_mood(session, session_id, Mood(enabled=enabled))
    session.flush()
    result = inspect_session(profile_id, session_id, session)
    session.commit()
    return result


class TurnOutput(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: str
    session_id: str
    sequence_number: int
    role: str
    content: str
    status: str | None
    citations: list[dict]
    live_citations: list[dict]
    follow_up_question: str | None
    model: str | None
    created_at: datetime
    style: dict | None = None
    persona: dict | None = None
    conversational_length: int = 0
    reply_example_sources: list[ExampleSource] = Field(default_factory=list)


class TurnPage(BaseModel):
    items: list[TurnOutput]
    total: int
    limit: int
    offset: int


@router.get("/sessions/{session_id}/turns", response_model=TurnPage)
def list_turns(profile_id: str, session_id: str, session: SessionDependency,
               limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    require_profile(session, profile_id)
    record = require_session(session, profile_id, session_id)
    items = session.scalars(select(ChatTurn).where(ChatTurn.session_id == session_id).order_by(
        ChatTurn.sequence_number,
    ).limit(limit).offset(offset)).all()
    ids = [item.id for item in items]
    styles = {style.turn_id: {"revision": style.revision, "settings": style.settings}
              for style in session.scalars(select(TurnStyle).where(TurnStyle.turn_id.in_(ids)))}
    personas = {item.turn_id: {"revision": item.revision, "habits": item.habits}
                for item in session.scalars(select(TurnPersona).where(TurnPersona.turn_id.in_(ids)))}
    lengths = dict(session.execute(select(TurnContext.turn_id, TurnContext.conversational_length).where(
        TurnContext.turn_id.in_(ids))).all())
    examples = {item.turn_id: item.sources for item in session.scalars(
        select(TurnExamples).where(TurnExamples.turn_id.in_(ids)))}
    rows = [{**TurnOutput.model_validate(item).model_dump(), "style": styles.get(item.id),
             "reply_example_sources": examples.get(item.id, []),
             "persona": personas.get(item.id), "conversational_length": lengths.get(item.id, 0)} for item in items]
    return {"items": rows, "total": record.turn_count, "limit": limit, "offset": offset}


@router.get("/sessions/{session_id}/turns/{turn_id}/reply-examples")
def inspect_examples(profile_id: str, session_id: str, turn_id: str,
                     session: SessionDependency) -> list[ExamplePreview]:
    """Resolve only the original excerpts shared for this turn, even after a persona edit."""
    require_session(session, profile_id, session_id)
    row = session.scalar(select(TurnExamples).join(ChatTurn).where(
        ChatTurn.id == turn_id, ChatTurn.session_id == session_id))
    if not row:
        raise HTTPException(404, "No reply examples found for this turn.")
    ids = {item[key] for item in row.sources for key in ("prompt_id", "reply_id")}
    texts = {(msg.conversation_id, msg.id): msg.text for msg in session.scalars(
        select(Message).join(Conversation).where(Conversation.profile_id == profile_id, Message.id.in_(ids)))}
    previews = []
    for item in row.sources:
        prompt = texts.get((item["conversation_id"], item["prompt_id"]))
        reply = texts.get((item["conversation_id"], item["reply_id"]))
        if prompt is None or reply is None:
            raise HTTPException(404, "Original exchange unavailable.")
        previews.append(ExamplePreview(**item, prompt=prompt[:PROMPT_CHARS], reply=reply[:REPLY_CHARS]))
    return previews


class MemoryPage(BaseModel):
    items: list[MemoryOutput]
    total: int
    limit: int
    offset: int


@router.get("/live-memories", response_model=MemoryPage)
def list_memories(profile_id: str, session: SessionDependency, active: bool | None = None,
                  limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    require_profile(session, profile_id)
    query = profile_memories(profile_id)
    if active is not None:
        query = query.where(LiveMemory.active == active)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    items = session.scalars(query.order_by(LiveMemory.created_at, LiveMemory.id).limit(limit).offset(offset)).all()
    return {"items": items, "total": total, "limit": limit, "offset": offset}


class MemoryInput(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")
    content: str = Field(min_length=1, max_length=220)


@router.post("/live-memories", response_model=MemoryOutput, status_code=201)
def add_memory(profile_id: str, body: MemoryInput, session: SessionDependency):
    """Save a user-supplied statement independently of any conversation."""
    require_profile(session, profile_id)
    memory = LiveMemory(profile_id=profile_id, content=body.content)
    session.add(memory)
    session.flush()
    index_memory(session, memory)
    session.commit()
    session.refresh(memory)
    return memory


def require_memory(session, profile_id, memory_id):
    memory = session.scalar(profile_memories(profile_id).where(LiveMemory.id == memory_id))
    if memory is None:
        raise HTTPException(404, "Live memory not found in this profile")
    return memory


def reset_context(session, profile_id):
    session.merge(PrivacyBoundary(profile_id=profile_id, cutoff=datetime.now(timezone.utc).replace(tzinfo=None)))
    session.execute(update(ChatSession).where(ChatSession.profile_id == profile_id).values(topic=None, topic_query=None))
    session.execute(delete(SessionMood).where(
        SessionMood.session_id.in_(select(ChatSession.id).where(ChatSession.profile_id == profile_id)),
        SessionMood.enabled.is_(True),
    ))


@router.delete("/live-memories/{memory_id}", status_code=204)
def delete_memory(profile_id: str, memory_id: str, session: SessionDependency):
    memory = require_memory(session, profile_id, memory_id)
    if memory.active:
        reset_context(session, profile_id)
    session.delete(memory)  # memory_terms cascade. Saved chat transcripts remain intact.
    session.commit()


class MemoryReview(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool


@router.patch("/live-memories/{memory_id}", response_model=MemoryOutput)
def review_memory(profile_id: str, memory_id: str, body: MemoryReview, session: SessionDependency):
    memory = require_memory(session, profile_id, memory_id)
    if memory.active and not body.active:
        reset_context(session, profile_id)
        session.execute(delete(MemoryTerm).where(MemoryTerm.memory_id == memory.id))
    elif not memory.active and body.active:
        index_memory(session, memory)
    memory.active = body.active
    session.commit()
    return memory


@dataclass
class SessionContext:
    record: ChatSession
    history: list[dict]
    questions: list[str]
    trimmed: bool
    cutoff: datetime | None
    casual_history: list[dict]
    previous_kind: str | None
    mood: Mood


def load_context(database: Database, profile_id: str, session_id: str, revision: int) -> SessionContext:
    with database.sessions() as session:
        record = require_session(session, profile_id, session_id)
        if record.revision != revision:
            raise HTTPException(409, "Session changed. Reload its revision before sending another message.")
        boundary = session.get(PrivacyBoundary, profile_id)
        cutoff = boundary.cutoff if boundary else None
        visible = [ChatTurn.session_id == session_id]
        if cutoff:
            visible.append(ChatTurn.created_at > cutoff)
            if not session.scalar(select(ChatTurn.id).where(*visible).limit(1)):
                session.expunge(record)
                record.topic = record.topic_query = None
        turns = list(session.scalars(select(ChatTurn).where(*visible).order_by(
            ChatTurn.sequence_number.desc(),
        ).limit(8)))
        turns.reverse()
        history = []
        trimmed = record.turn_count > len(turns)
        for turn in turns:
            text = turn.content + ("\n" + turn.follow_up_question if turn.follow_up_question else "")
            trimmed = trimmed or len(text) > 1000
            history.append({"role": turn.role, "content": text[:1000]})
        questions = list(session.scalars(select(ChatTurn.follow_up_question).where(
            *visible, ChatTurn.follow_up_question.is_not(None),
        ).order_by(ChatTurn.sequence_number.desc()).limit(10)))
        # Retain conversational segments separately, including the first part of
        # mixed replies. Old sessions without metadata still have a status.
        metadata = {row.turn_id: row for row in session.scalars(select(TurnContext).where(
            TurnContext.turn_id.in_([turn.id for turn in turns])))}
        recent = []
        kind = None
        for i in range(1, len(turns), 2):
            turn = turns[i]
            meta = metadata.get(turn.id)
            kind = meta.kind if meta else ("conversation" if turn.status == "casual" else turn.status)
            if kind not in {"conversation", "present", "mixed"} or (meta and meta.intent == "close"):
                recent.clear()
                continue
            if meta and meta.intent in {"switch", "listen"}:
                recent.clear()
            reply = history[i]
            if kind == "mixed":
                reply = {"role": "assistant", "content": turn.content[:min(1000, meta.conversational_length)]}
            recent.extend([history[i - 1], reply])
        return SessionContext(record, history, questions, trimmed, cutoff, recent, kind, read_mood(session, session_id))


def normalize_question(text: str) -> str:
    return " ".join(re.findall(r"\w+", text.casefold()))


def persist_exchange(database: Database, profile_id: str, state: SessionContext, message: str,
                     result: dict, remember: list[str], *, topic_query: str | None,
                     kind: str | None, intent: str | None) -> dict:
    topic_query = topic_query or state.record.topic_query
    topic = " ".join(dict.fromkeys(tokens(topic_query or "")))[:120] or state.record.topic
    revision = state.record.revision + 1
    with database.sessions.begin() as session:
        values = {"revision": revision, "turn_count": state.record.turn_count + 2,
                  "topic": topic, "topic_query": topic_query}
        if result["follow_up_question"]:
            values["last_follow_up_revision"] = revision
        changed = session.execute(update(ChatSession).where(
            ChatSession.id == state.record.id, ChatSession.profile_id == profile_id,
            ChatSession.revision == state.record.revision,
        ).values(**values))
        if not changed.rowcount:
            raise HTTPException(409, "Session changed while generating the reply. Reload before retrying.")
        boundary = session.get(PrivacyBoundary, profile_id)
        if (boundary.cutoff if boundary else None) != state.cutoff:
            raise HTTPException(409, "Live memory changed while generating the reply. Retry with current context.")
        cited = {citation.memory_id for citation in result["live_citations"]}
        if cited:
            active = set(session.scalars(profile_memories(profile_id).with_only_columns(LiveMemory.id).where(
                LiveMemory.active.is_(True), LiveMemory.id.in_(cited),
            )))
            if active != cited:
                raise HTTPException(409, "Live memory changed while generating the reply. Retry with current context.")
        user_turn = ChatTurn(id=new_id(), session_id=state.record.id, sequence_number=state.record.turn_count + 1,
                             role="user", content=message)
        session.add(user_turn)
        session.flush()
        assistant = ChatTurn(
            id=new_id(), session_id=state.record.id, sequence_number=state.record.turn_count + 2,
            role="assistant", content=result["answer"], status=result["status"],
            citations=[citation.model_dump() for citation in result["citations"]],
            live_citations=[citation.model_dump() for citation in result["live_citations"]],
            follow_up_question=result["follow_up_question"], model=result["model"],
        )
        session.add(assistant)
        if kind:
            session.flush()
            session.add(TurnContext(turn_id=assistant.id, kind=kind, intent=intent,
                                    conversational_length=result.get("conversational_length", 0)))
        if result.get("reply_example_sources"):
            session.add(TurnExamples(turn_id=assistant.id, sources=result["reply_example_sources"]))
        if result.get("persona"):
            session.add(TurnPersona(turn_id=assistant.id, **result["persona"]))
        if result.get("style"):
            session.add(TurnStyle(turn_id=assistant.id, **result["style"]))
        if result["mood"] != state.mood:
            save_mood(session, state.record.id, result["mood"])
        saved_ids = []
        for fact in dict.fromkeys(remember):
            memory = LiveMemory(id=new_id(), session_id=state.record.id, source_turn_id=user_turn.id, content=fact)
            session.add(memory)
            session.flush()
            index_memory(session, memory)
            saved_ids.append(memory.id)
    return {**result, "session_id": state.record.id, "session_revision": revision,
            "topic": topic, "saved_memory_ids": saved_ids}
