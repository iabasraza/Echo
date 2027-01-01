"""Prepare imported history without keeping a browser request open."""

import logging
from dataclasses import dataclass
from threading import Lock
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from app.api import SessionDependency, require_profile
from app.database import Conversation, Participants, Profile, SemanticIndex
from app.llm import OpenAIProvider
from app.observability import work
from app.retrieval import RetrievalService, source_fingerprint

router = APIRouter(prefix="/profiles/{profile_id}", tags=["Chat setup"])
logger = logging.getLogger(__name__)


class PreparationStatus(BaseModel):
    state: Literal["empty", "pending", "running", "ready", "failed"]
    completed: int = 0
    total: int = 0
    model_configured: bool
    target_speaker: str | None = None
    proactive_messages: bool = True


@dataclass
class Job:
    completed: int = 0
    total: int = 0


class Preparation:
    """Only progress lives in memory. The published snapshot decides readiness after restart."""

    def __init__(self, retrieval: RetrievalService):
        self.retrieval = retrieval
        self.lock = Lock()
        self.capacity = 4
        self.running: dict[str, Job] = {}
        self.failed: set[str] = set()

    def ready(self, session, profile_id):
        index = session.get(SemanticIndex, profile_id)
        if (not index or index.model != self.retrieval.embedder.model
                or index.fingerprint != source_fingerprint(session, profile_id)):
            return False
        try:
            collection = self.retrieval.client.get_collection(index.collection_name, embedding_function=None)
            return collection.count() == index.chunk_count
        except Exception:
            return False

    def status(self, session, profile_id, tasks=None):
        if not session.scalar(select(Conversation.id).where(Conversation.profile_id == profile_id).limit(1)):
            return "empty", 0, 0
        with self.lock:
            if job := self.running.get(profile_id):
                return "running", job.completed, job.total
            failed = profile_id in self.failed
        if self.ready(session, profile_id):
            return "ready", 0, 0
        if tasks is None:
            return ("failed" if failed else "pending"), 0, 0
        with self.lock:
            if profile_id not in self.running:
                if len(self.running) >= self.capacity:
                    raise HTTPException(429, "Preparation queue full. Retry shortly.", headers={"Retry-After": "5"})
                self.running[profile_id] = Job()
                self.failed.discard(profile_id)
                tasks.add_task(self.build, profile_id)
            job = self.running[profile_id]
            return "running", job.completed, job.total

    def build(self, profile_id):
        job = self.running[profile_id]
        result = "skipped"

        def progress(completed, total):
            with self.lock:
                job.completed, job.total = completed, total

        try:
            # A second worker may have finished or the profile may have been
            # deleted while waiting for the shared snapshot lock.
            with self.retrieval.build_lock:
                with self.retrieval.database.sessions() as session:
                    if not session.get(Profile, profile_id) or self.ready(session, profile_id):
                        return
                self.retrieval.build(profile_id, progress=progress)
                result = "published"
        except Exception:
            result = "failed"
            logger.error("Chat preparation failed. Retry from the workspace.")
            with self.lock:
                self.failed.add(profile_id)
        finally:
            if stats := work.get():
                stats.preparation_result = result
            with self.lock:
                self.running.pop(profile_id, None)


def status(profile_id, request, session, tasks=None):
    require_profile(session, profile_id)
    provider = request.app.state.chat.provider
    configured = not isinstance(provider, OpenAIProvider) or provider.is_configured()
    people = session.get(Participants, profile_id)
    state, completed, total = request.app.state.preparation.status(session, profile_id, tasks)
    proactive = getattr(request.app.state.chat.context, "proactive_messages", True)
    return PreparationStatus(
        state=state, completed=completed, total=total, model_configured=configured,
        target_speaker=people.target_speaker if people else None,
        proactive_messages=proactive,
    )


@router.get("/preparation")
def inspect_preparation(profile_id: str, request: Request, session: SessionDependency) -> PreparationStatus:
    return status(profile_id, request, session)


@router.post("/preparation", status_code=202)
def prepare(profile_id: str, request: Request, session: SessionDependency,
            tasks: BackgroundTasks) -> PreparationStatus:
    return status(profile_id, request, session, tasks)
