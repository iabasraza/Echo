"""Tests for Milestone 10 bearer-token auth, SQLite backups, and profile deletion."""

import sqlite3
import stat
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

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
from app.main import create_app
from app.maintenance import backup_database, delete_profile_data
from scripts.manage_data import main as manage_data_main


SAMPLE_TRANSCRIPT = (
    "14/10/2026, 09:01 - Ali: Shall we study Python?\n"
    "14/10/2026, 09:02 - Sara: Yes, let's start with functions."
)


def test_auth_disabled_by_default_allows_local_requests(tmp_path: Path):
    app = create_app(tmp_path / "echo.db", api_token="")
    with TestClient(app) as client:
        assert client.get("/health").status_code == 200
        assert client.get("/profiles").status_code == 200


def test_auth_enabled_protects_routes_and_keeps_health_public(tmp_path: Path):
    secret = "test-bearer-token-value-123"
    app = create_app(tmp_path / "echo.db", api_token=secret)
    with TestClient(app) as client:
        health = client.get("/health")
        assert health.status_code == 200
        assert health.json() == {"status": "ok"}

        missing = client.get("/profiles")
        assert missing.status_code == 401
        assert missing.headers["www-authenticate"] == "Bearer"
        assert missing.headers.get("x-request-id")
        assert secret not in missing.text

        wrong_scheme = client.get("/profiles", headers={"Authorization": f"Basic {secret}"})
        assert wrong_scheme.status_code == 401

        wrong_token = client.get("/profiles", headers={"Authorization": "Bearer wrong-token"})
        assert wrong_token.status_code == 401

        docs_blocked = client.get("/docs")
        assert docs_blocked.status_code == 401

        ok = client.get("/profiles", headers={"Authorization": f"Bearer {secret}"})
        assert ok.status_code == 200
        assert ok.json() == []

        docs_ok = client.get("/docs", headers={"Authorization": f"Bearer {secret}"})
        assert docs_ok.status_code == 200


def test_auth_reads_env_variable(tmp_path: Path, monkeypatch):
    monkeypatch.setenv("ECHO_API_TOKEN", "env-token-abc")
    app = create_app(tmp_path / "echo.db")
    with TestClient(app) as client:
        assert client.get("/profiles").status_code == 401
        resp = client.get("/profiles", headers={"Authorization": "Bearer env-token-abc"})
        assert resp.status_code == 200


def test_backup_database_creates_private_consistent_copy(tmp_path: Path):
    db_path = tmp_path / "echo.db"
    database = Database(db_path)
    database.initialize()
    with database.sessions.begin() as session:
        session.add(Profile(id="p1", name="Primary"))
    database.engine.dispose()

    backup_path = tmp_path / "backups" / "echo-copy.db"
    result = backup_database(db_path, backup_path)
    assert result == backup_path.resolve()
    assert backup_path.exists()
    mode = stat.S_IMODE(backup_path.stat().st_mode)
    assert mode == 0o600

    with sqlite3.connect(str(backup_path)) as conn:
        rows = conn.execute("SELECT id, name FROM profiles").fetchall()
    assert rows == [("p1", "Primary")]

    with pytest.raises(ValueError, match="differ"):
        backup_database(db_path, db_path)

    with pytest.raises(FileNotFoundError):
        backup_database(tmp_path / "missing.db", tmp_path / "out.db")


def test_delete_profile_removes_only_target_profile_records(tmp_path: Path):
    db_path = tmp_path / "echo.db"
    app = create_app(db_path, api_token="")
    with TestClient(app) as client:
        p1 = client.post("/profiles", json={"name": "Remove me"}).json()["id"]
        p2 = client.post("/profiles", json={"name": "Keep me"}).json()["id"]

        conv1 = client.post(
            f"/profiles/{p1}/imports",
            json={"title": "C1", "date_order": "day-first", "transcript": SAMPLE_TRANSCRIPT},
        ).json()["id"]
        conv2 = client.post(
            f"/profiles/{p2}/imports",
            json={"title": "C2", "date_order": "day-first", "transcript": SAMPLE_TRANSCRIPT},
        ).json()["id"]

        database = app.state.database
        with database.sessions.begin() as session:
            msg_id = session.query(Message).filter_by(conversation_id=conv1).first().id
            session.add(DerivedArtifact(
                conversation_id=conv1, kind="summary", artifact_key="s1",
                content="Summary", source_message_ids=[msg_id],
                generated_content="Summary", generated_source_message_ids=[msg_id],
                method="extractive", uncertain=False,
            ))
            chat = ChatSession(profile_id=p1, title="Chat 1")
            session.add(chat)
            session.flush()
            turn = ChatTurn(session_id=chat.id, sequence_number=1, role="user", content="Hi")
            session.add(turn)
            session.flush()
            session.add(LiveMemory(session_id=chat.id, source_turn_id=turn.id, content="Fact"))
            session.add(TurnStyle(turn_id=turn.id, revision=1, settings={"enabled": False}))
            session.add(ProfileStyle(profile_id=p1, settings={"enabled": False}))
            session.add(SemanticIndex(
                profile_id=p1, collection_name="echo-missing-collection",
                fingerprint="fp", model="m", chunk_count=0,
            ))

        deleted = client.delete(f"/profiles/{p1}")
        assert deleted.status_code == 204
        assert client.delete(f"/profiles/{p1}").status_code == 404

        remaining_profiles = client.get("/profiles").json()
        assert [p["id"] for p in remaining_profiles] == [p2]
        assert client.get(f"/profiles/{p2}/conversations").json()[0]["id"] == conv2

        with database.sessions() as session:
            assert session.get(Profile, p1) is None
            assert session.query(Conversation).filter_by(profile_id=p1).count() == 0
            assert session.query(Message).filter_by(conversation_id=conv1).count() == 0
            assert session.query(DerivedArtifact).filter_by(conversation_id=conv1).count() == 0
            assert session.query(ChatSession).filter_by(profile_id=p1).count() == 0
            assert session.query(ProfileStyle).filter_by(profile_id=p1).count() == 0
            assert session.get(SemanticIndex, p1) is None


def test_manage_data_cli_backup_and_delete(tmp_path: Path, capsys):
    db_path = tmp_path / "echo.db"
    database = Database(db_path)
    database.initialize()
    with database.sessions.begin() as session:
        session.add(Profile(id="cli-profile", name="CLI User"))
    database.engine.dispose()

    backup_path = tmp_path / "backup.db"
    assert manage_data_main(["--db", str(db_path), "backup", "--dest", str(backup_path)]) == 0
    assert backup_path.exists()
    assert "Backup written" in capsys.readouterr().out

    assert manage_data_main(["--db", str(db_path), "delete-profile", "--profile-id", "cli-profile"]) == 0
    assert "Deleted profile cli-profile" in capsys.readouterr().out

    assert manage_data_main(["--db", str(db_path), "delete-profile", "--profile-id", "cli-profile"]) == 1


def test_invalid_source_preserves_existing_backup(tmp_path):
    source, destination = tmp_path / "invalid.db", tmp_path / "backup.db"
    source.write_bytes(b"invalid database")
    destination.write_bytes(b"previous recovery copy")
    with pytest.raises(sqlite3.DatabaseError):
        backup_database(source, destination)
    assert destination.read_bytes() == b"previous recovery copy"
    assert set(tmp_path.iterdir()) == {source, destination}
