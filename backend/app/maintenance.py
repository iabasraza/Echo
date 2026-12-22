"""Safe SQLite backups and complete profile data deletion."""

import os
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from sqlalchemy import delete, select

from app.database import (
    ChatSession,
    ChatTurn,
    Conversation,
    Database,
    DerivedArtifact,
    LiveMemory,
    Message,
    Profile,
    ProfileStyle,
    SemanticIndex,
    TurnStyle,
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


def delete_profile_data(database: Database, retrieval: RetrievalService, profile_id: str) -> bool:
    """Delete a profile and all derived/live records. Returns False if missing."""
    with retrieval.build_lock, database.sessions.begin() as session:
        profile = session.get(Profile, profile_id)
        if profile is None:
            # Earlier versions could delete the SQL owner before retiring snapshots.
            return bool(retrieval.remove_collections(profile_id))

        index = session.get(SemanticIndex, profile_id)
        retrieval.remove_collections(profile_id, current=index.collection_name if index else None)

        session_ids = select(ChatSession.id).where(ChatSession.profile_id == profile_id)
        turn_ids = select(ChatTurn.id).where(ChatTurn.session_id.in_(session_ids))
        conversation_ids = select(Conversation.id).where(Conversation.profile_id == profile_id)

        session.execute(delete(TurnStyle).where(TurnStyle.turn_id.in_(turn_ids)))
        session.execute(delete(LiveMemory).where(LiveMemory.session_id.in_(session_ids)))
        session.execute(delete(ChatTurn).where(ChatTurn.session_id.in_(session_ids)))
        session.execute(delete(ChatSession).where(ChatSession.profile_id == profile_id))
        session.execute(delete(ProfileStyle).where(ProfileStyle.profile_id == profile_id))
        session.execute(delete(DerivedArtifact).where(DerivedArtifact.conversation_id.in_(conversation_ids)))
        session.execute(delete(Message).where(Message.conversation_id.in_(conversation_ids)))
        session.execute(delete(Conversation).where(Conversation.profile_id == profile_id))
        session.execute(delete(SemanticIndex).where(SemanticIndex.profile_id == profile_id))
        session.delete(profile)

    return True
