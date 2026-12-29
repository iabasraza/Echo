"""SQLite schema and connection lifecycle."""

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import JSON, CheckConstraint, DateTime, ForeignKey, String, Text, UniqueConstraint, create_engine, event
from sqlalchemy.engine import URL
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def new_id() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class Profile(Base):
    __tablename__ = "profiles"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    name: Mapped[str]
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (UniqueConstraint("profile_id", "source_hash"),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id"), index=True)
    title: Mapped[str]
    source_hash: Mapped[str]
    date_order: Mapped[str | None]
    transcript_format: Mapped[str] = mapped_column(default="whatsapp", server_default="whatsapp")
    message_count: Mapped[int]
    started_at: Mapped[datetime | None]
    ended_at: Mapped[datetime | None]


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (UniqueConstraint("conversation_id", "sequence_number"),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    sequence_number: Mapped[int]
    speaker: Mapped[str | None]
    text: Mapped[str] = mapped_column(Text)
    timestamp: Mapped[datetime | None]
    raw_timestamp: Mapped[str | None]
    message_type: Mapped[str]
    source_type: Mapped[str]
    source_line_start: Mapped[int]
    source_line_end: Mapped[int]
    raw_record: Mapped[str] = mapped_column(Text)


class Database:
    def __init__(self, path: Path):
        self.path = path.resolve()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(
            URL.create("sqlite", database=str(path.resolve())),
            connect_args={"check_same_thread": False},
        )

        @event.listens_for(self.engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")

        self.sessions = sessionmaker(self.engine, expire_on_commit=False)

    def initialize(self) -> None:
        from app.migrations import allow_undated, allow_standalone_memories
        allow_undated(self.engine, self.path)
        allow_standalone_memories(self.engine, LiveMemory.__table__)
        Base.metadata.create_all(self.engine)
        from app.memory_search import backfill_memory_terms
        with self.sessions.begin() as session:
            backfill_memory_terms(session)
        # Older databases may already contain retracted statements.
        with self.engine.begin() as connection:
            connection.exec_driver_sql("""
                INSERT OR IGNORE INTO privacy_boundaries(profile_id, cutoff)
                SELECT DISTINCT s.profile_id, ? FROM live_memories m
                JOIN chat_sessions s ON m.session_id = s.id WHERE m.active = 0
            """, (datetime.now(timezone.utc).replace(tzinfo=None).isoformat(" "),))


class PrivacyBoundary(Base):
    __tablename__ = "privacy_boundaries"
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True)
    cutoff: Mapped[datetime] = mapped_column(DateTime)


class ChunkTerm(Base):
    __tablename__ = "chunk_terms"
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True)
    term: Mapped[str] = mapped_column(primary_key=True)
    chunk_id: Mapped[str] = mapped_column(primary_key=True)


class SemanticIndex(Base):
    """Points to a fully built vector snapshot; original records stay in SQLite."""

    __tablename__ = "semantic_indexes"
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id"), primary_key=True)
    collection_name: Mapped[str]
    fingerprint: Mapped[str]
    model: Mapped[str]
    chunk_count: Mapped[int]


class DerivedArtifact(Base):
    """Reviewable derived content, separate from immutable imported messages."""

    __tablename__ = "derived_artifacts"
    __table_args__ = (UniqueConstraint("conversation_id", "kind", "artifact_key"),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id"), index=True)
    kind: Mapped[str]
    artifact_key: Mapped[str]
    content: Mapped[str] = mapped_column(Text)
    source_message_ids: Mapped[list[str]] = mapped_column(JSON)
    generated_content: Mapped[str] = mapped_column(Text)
    generated_source_message_ids: Mapped[list[str]] = mapped_column(JSON)
    method: Mapped[str]
    uncertain: Mapped[bool]
    status: Mapped[str] = mapped_column(default="pending")
    revision: Mapped[int] = mapped_column(default=1)


class ChatSession(Base):
    __tablename__ = "chat_sessions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id"), index=True)
    title: Mapped[str]
    revision: Mapped[int] = mapped_column(default=0)
    turn_count: Mapped[int] = mapped_column(default=0)
    topic: Mapped[str | None]
    topic_query: Mapped[str | None]
    last_follow_up_revision: Mapped[int] = mapped_column(default=-10)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class ChatTurn(Base):
    __tablename__ = "chat_turns"
    __table_args__ = (UniqueConstraint("session_id", "sequence_number"),)
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id"), index=True)
    sequence_number: Mapped[int]
    role: Mapped[str]
    content: Mapped[str] = mapped_column(Text)
    status: Mapped[str | None]
    citations: Mapped[list[dict]] = mapped_column(JSON, default=list)
    live_citations: Mapped[list[dict]] = mapped_column(JSON, default=list)
    follow_up_question: Mapped[str | None]
    model: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class LiveMemory(Base):
    __tablename__ = "live_memories"
    __table_args__ = (
        UniqueConstraint("source_turn_id", "content"),
        CheckConstraint(
            "(profile_id IS NOT NULL AND session_id IS NULL AND source_turn_id IS NULL) OR "
            "(profile_id IS NULL AND session_id IS NOT NULL AND source_turn_id IS NOT NULL)"
        ),
    )
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    # Standalone statements belong directly to a profile. Saved turns retain their provenance.
    profile_id: Mapped[str | None] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), index=True)
    session_id: Mapped[str | None] = mapped_column(ForeignKey("chat_sessions.id"), index=True)
    source_turn_id: Mapped[str | None] = mapped_column(ForeignKey("chat_turns.id"))
    content: Mapped[str]
    active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class MemoryTerm(Base):
    __tablename__ = "memory_terms"
    memory_id: Mapped[str] = mapped_column(ForeignKey("live_memories.id", ondelete="CASCADE"), primary_key=True)
    term: Mapped[str] = mapped_column(primary_key=True, index=True)


class ProfileStyle(Base):
    __tablename__ = "profile_styles"
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(default=1)
    speaker: Mapped[str | None]
    conversation_id: Mapped[str | None] = mapped_column(ForeignKey("conversations.id"))
    fingerprint: Mapped[str | None]
    analysis: Mapped[dict | None] = mapped_column(JSON)
    suggested_settings: Mapped[dict | None] = mapped_column(JSON)
    settings: Mapped[dict] = mapped_column(JSON)


class TurnStyle(Base):
    __tablename__ = "turn_styles"
    turn_id: Mapped[str] = mapped_column(ForeignKey("chat_turns.id"), primary_key=True)
    revision: Mapped[int]
    settings: Mapped[dict] = mapped_column(JSON)


class ProfilePersona(Base):
    """An explicitly reviewed pair of speakers and their conversation habits."""
    __tablename__ = "profile_personas"
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    user_speaker: Mapped[str]
    target_speaker: Mapped[str]
    revision: Mapped[int]
    enabled: Mapped[bool]
    habits: Mapped[dict] = mapped_column(JSON)


class TurnPersona(Base):
    """Snapshot of the reviewed settings used at generation time."""
    __tablename__ = "turn_personas"
    turn_id: Mapped[str] = mapped_column(ForeignKey("chat_turns.id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int]
    habits: Mapped[dict] = mapped_column(JSON)


class TurnContext(Base):
    """Track the boundary between generated conversation and checked recall."""
    __tablename__ = "turn_contexts"
    turn_id: Mapped[str] = mapped_column(ForeignKey("chat_turns.id", ondelete="CASCADE"), primary_key=True)
    kind: Mapped[str]
    intent: Mapped[str]
    conversational_length: Mapped[int]


class ExampleSharing(Base):
    """Only an explicit grant for the active persona revision enables sharing."""
    __tablename__ = "example_sharing"
    profile_id: Mapped[str] = mapped_column(ForeignKey("profile_personas.profile_id", ondelete="CASCADE"), primary_key=True)
    revision: Mapped[int]


class TurnExamples(Base):
    """Provenance only. The imported text stays in the original messages."""
    __tablename__ = "turn_examples"
    turn_id: Mapped[str] = mapped_column(ForeignKey("chat_turns.id", ondelete="CASCADE"), primary_key=True)
    sources: Mapped[list] = mapped_column(JSON)


class SessionMood(Base):
    """Only the current simulation settings, with no history of emotional signals."""
    __tablename__ = "session_moods"
    session_id: Mapped[str] = mapped_column(ForeignKey("chat_sessions.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool]
    energy: Mapped[int]
    playfulness: Mapped[int]
    updated_at: Mapped[datetime | None]
