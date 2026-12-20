"""Safe SQLite backups and complete profile data deletion."""

import os
import sqlite3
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
    if destination.exists():
        destination.unlink()

    with sqlite3.connect(f"file:{source}?mode=ro", uri=True) as src_conn:
        with sqlite3.connect(str(destination)) as dst_conn:
            src_conn.backup(dst_conn)
    os.chmod(destination, 0o600)
    return destination


def delete_profile_data(database: Database, retrieval: RetrievalService | None, profile_id: str) -> bool:
    """Delete a profile and all derived/live records. Returns False if missing."""
    collection_name: str | None = None
    with database.sessions.begin() as session:
        profile = session.get(Profile, profile_id)
        if profile is None:
            return False

        index = session.get(SemanticIndex, profile_id)
        if index is not None:
            collection_name = index.collection_name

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

    if collection_name and retrieval is not None:
        try:
            retrieval.client.delete_collection(collection_name)
        except Exception:
            pass  # Vector index may already be removed or never materialized on disk.
    return True
