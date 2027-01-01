"""SQLite schema and connection lifecycle."""

from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from sqlalchemy import JSON, DateTime, ForeignKey, String, Text, UniqueConstraint, create_engine, event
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
        from app.migrations import adopt_personas, allow_undated
        allow_undated(self.engine, self.path)
        Base.metadata.create_all(self.engine)
        adopt_personas(self.engine)


class Participants(Base):
    """Who the user is and who replies, within one imported conversation."""

    __tablename__ = "participants"
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id", ondelete="CASCADE"), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"))
    user_speaker: Mapped[str]
    target_speaker: Mapped[str]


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


class ChatSession(Base):
    __tablename__ = "chat_sessions"
    id: Mapped[str] = mapped_column(String, primary_key=True, default=new_id)
    profile_id: Mapped[str] = mapped_column(ForeignKey("profiles.id"), index=True)
    title: Mapped[str]
    revision: Mapped[int] = mapped_column(default=0)
    turn_count: Mapped[int] = mapped_column(default=0)
    # Unused, but required by databases from earlier versions.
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
    # Unused, but required by databases from earlier versions.
    live_citations: Mapped[list[dict]] = mapped_column(JSON, default=list)
    follow_up_question: Mapped[str | None]
    model: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(DateTime, default=lambda: datetime.now(timezone.utc))


class AppSetting(Base):
    """Persisted local UI tweaks for model parameters and memory context."""

    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[dict] = mapped_column(JSON, default=dict)
