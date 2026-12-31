"""Safe SQLite backups and complete profile data deletion."""

import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from sqlalchemy import bindparam, delete, select, text

from app.database import (
    ChatSession,
    ChatTurn,
    ChunkTerm,
    Conversation,
    Database,
    Message,
    Participants,
    Profile,
    SemanticIndex,
)
from app.retrieval import RetrievalService


def backup_database(source_path: Path, destination_path: Path) -> Path:
    """Create a consistent SQLite backup with owner-only permissions (0600)."""
    source = source_path.resolve()
    destination = destination_path.resolve()
    if not source.exists():
        raise FileNotFoundError(f"Database file not found: {source}")
    if source == destination:
        raise ValueError("Backup destination must differ from the live database path.")

    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as staging:
        temporary = Path(staging.name)
    try:
        with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as src:
            with closing(sqlite3.connect(temporary)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                    raise ValueError("Backup integrity check failed.")
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


# Tables from earlier versions stay in existing databases. Clear their rows as
# well, so deleting a chat or profile leaves nothing private behind.
OLD_SESSION_ROWS = {
    "live_memories": "session_id IN :ids",
    "turn_styles": "turn_id IN (SELECT id FROM chat_turns WHERE session_id IN :ids)",
    "turn_personas": "turn_id IN (SELECT id FROM chat_turns WHERE session_id IN :ids)",
    "turn_contexts": "turn_id IN (SELECT id FROM chat_turns WHERE session_id IN :ids)",
    "turn_examples": "turn_id IN (SELECT id FROM chat_turns WHERE session_id IN :ids)",
    "session_moods": "session_id IN :ids",
}
OLD_PROFILE_ROWS = {
    "live_memories": "profile_id IN :ids",
    "privacy_boundaries": "profile_id IN :ids",
    "profile_styles": "profile_id IN :ids",
    "example_sharing": "profile_id IN :ids",
    "profile_personas": "profile_id IN :ids",
    "derived_artifacts": "conversation_id IN (SELECT id FROM conversations WHERE profile_id IN :ids)",
}


def delete_old_rows(session, rules: dict[str, str], ids: list[str]) -> None:
    existing = set(session.scalars(text("SELECT name FROM sqlite_master WHERE type = 'table'")))
    for table, condition in rules.items():
        if table in existing:
            session.execute(text(f"DELETE FROM {table} WHERE {condition}").bindparams(
                bindparam("ids", expanding=True)), {"ids": ids})


def delete_sessions(session, ids: list[str]) -> None:
    delete_old_rows(session, OLD_SESSION_ROWS, ids)
    session.execute(delete(ChatTurn).where(ChatTurn.session_id.in_(ids)))
    session.execute(delete(ChatSession).where(ChatSession.id.in_(ids)))


def delete_profile_data(database: Database, retrieval: RetrievalService, profile_id: str) -> bool:
    """Delete a profile and everything stored for it. Returns False if missing."""
    with retrieval.build_lock, database.sessions.begin() as session:
        profile = session.get(Profile, profile_id)
        if profile is None:
            # Earlier versions could delete the SQL owner before retiring snapshots.
            return bool(retrieval.remove_collections(profile_id))

        index = session.get(SemanticIndex, profile_id)
        retrieval.remove_collections(profile_id, current=index.collection_name if index else None)

        delete_sessions(session, list(session.scalars(select(ChatSession.id).where(ChatSession.profile_id == profile_id))))
        delete_old_rows(session, OLD_PROFILE_ROWS, [profile_id])
        conversation_ids = select(Conversation.id).where(Conversation.profile_id == profile_id)
        for table in (Participants, ChunkTerm, SemanticIndex):
            session.execute(delete(table).where(table.profile_id == profile_id))
        session.execute(delete(Message).where(Message.conversation_id.in_(conversation_ids)))
        session.execute(delete(Conversation).where(Conversation.profile_id == profile_id))
        session.delete(profile)

    return True
