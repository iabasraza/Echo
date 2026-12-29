"""Rank active saved statements across a profile, keeping transcript indexes separate."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from sqlalchemy.dialects.sqlite import insert

from app.database import ChatSession, LiveMemory, MemoryTerm
from app.lexical import terms


def index_memory(session: Session, memory: LiveMemory) -> None:
    # An empty term marks statements with no searchable words as indexed.
    rows = [{"memory_id": memory.id, "term": word} for word in terms(memory.content) or {""}]
    session.execute(insert(MemoryTerm).on_conflict_do_nothing(), rows)


def backfill_memory_terms(session: Session) -> None:
    indexed = select(MemoryTerm.memory_id).where(MemoryTerm.memory_id == LiveMemory.id).exists()
    missing = select(LiveMemory).where(LiveMemory.active.is_(True), ~indexed).execution_options(yield_per=200)
    for memory in session.scalars(missing):
        index_memory(session, memory)


def profile_memories(profile_id: str):
    sessions = select(ChatSession.id).where(ChatSession.profile_id == profile_id)
    return select(LiveMemory).where(
        (LiveMemory.profile_id == profile_id) | LiveMemory.session_id.in_(sessions)
    )


def select_memories(session: Session, profile_id: str, question: str) -> list[LiveMemory]:
    active = profile_memories(profile_id).where(LiveMemory.active.is_(True))
    newest = (LiveMemory.created_at.desc(), LiveMemory.id.desc())
    words = terms(question)
    if not words:
        return list(session.scalars(active.order_by(*newest).limit(20)))

    # Count each matching term only among this profile's active statements.
    matches = active.join(MemoryTerm, MemoryTerm.memory_id == LiveMemory.id).where(
        MemoryTerm.term.in_(words)
    ).with_only_columns(
        LiveMemory.id.label("memory_id"),
        func.count().over(partition_by=MemoryTerm.term).label("frequency"),
    ).subquery()
    scores = select(matches.c.memory_id, func.sum(1.0 / matches.c.frequency).label("score")).group_by(
        matches.c.memory_id
    ).subquery()
    ranked = active.outerjoin(scores, scores.c.memory_id == LiveMemory.id).order_by(
        scores.c.score.desc(), *newest
    ).limit(20)
    return list(session.scalars(ranked))
