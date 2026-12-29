"""Local, directional reply search. Only conversational generation sees the sample text."""

import heapq
import logging
import math
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel
from sqlalchemy import select

from app.casual import day_question
from app.database import Conversation, ExampleSharing, Message, ProfilePersona
from app.lexical import terms
from app.persona import exchanges
from app.persona_patterns import markers
from app.retrieval import LocalEmbeddings, RetrievalService
from app.style import ARABIC_SCRIPT


logger = logging.getLogger(__name__)
MAX_EXAMPLES = 3
PROMPT_CHARS = 120
REPLY_CHARS = 180
POOL_SIZE = 30

# These aliases affect example similarity only. Never change factual ranking.
ALIASES = {word: group.split()[0] for group in (
    "nervous anxious worried anxiety ghabrahat ghabraya pareshan پریشان گھبراہٹ",
    "tired exhausted thak تھک", "sad upset udaas اداس", "happy khush خوش",
    "hello hey hi salaam salam سلام", "thanks shukriya شکریہ",
) for word in group.split()}
FILLERS = set("you your am im just feel feeling so really very today aaj main mujhe hoon bohat tum aap آج مجھے ہوں بہت".split())


def keywords(text: str) -> set[str]:
    return {ALIASES.get(word, word) for word in terms(text) - FILLERS if len(word) > 1}


def normalized(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split()).strip(" .!?؟۔")


class ExampleSource(BaseModel):
    source: Literal["reply_example"] = "reply_example"
    conversation_id: str
    prompt_id: str
    reply_id: str
    prompt_timestamp: datetime | None
    reply_timestamp: datetime | None
    score: float


class ExamplePreview(ExampleSource):
    prompt: str
    reply: str


@dataclass
class Candidate:
    prompt: Message
    reply: Message
    score: float

    def source(self) -> ExampleSource:
        return ExampleSource(
            conversation_id=self.prompt.conversation_id, prompt_id=self.prompt.id, reply_id=self.reply.id,
            prompt_timestamp=self.prompt.timestamp, reply_timestamp=self.reply.timestamp, score=round(self.score, 4),
        )

    def text(self) -> dict:
        return {"prompt": self.prompt.text[:PROMPT_CHARS], "reply": self.reply.text[:REPLY_CHARS]}


def similarity(query: set[str], prompt: set[str]) -> float:
    if not query or not prompt:
        return 0.0
    return len(query & prompt) / math.sqrt(len(query) * len(prompt))


def candidates(session, persona: ProfilePersona, message: str, previous: str, excluded: set[str]):
    current, topic = keywords(message), keywords(previous)
    asking_about_day = day_question(message)
    seen = set()
    for prompt, reply in exchanges(session, persona.conversation_id, persona.user_speaker, persona.target_speaker):
        if prompt.id in excluded or reply.id in excluded:
            continue
        # A common verb like "kar" can match an unrelated request or booking.
        if asking_about_day and not day_question(prompt.text):
            continue
        # Exclude known unapproved forms of address even when examples are enabled.
        if any(habit in {"nickname", "familiarity"} and persona.habits.get("approved_" + habit) != value
               for habit, value, _ in markers(prompt, reply)):
            continue
        key = (normalized(prompt.text[:PROMPT_CHARS]), normalized(reply.text[:REPLY_CHARS]))
        if key in seen:
            continue
        seen.add(key)
        words = keywords(prompt.text[:PROMPT_CHARS])
        direct = similarity(current, words)
        prior = similarity(topic, words)
        # Prefer a new match. A brief continuation can fall back to its preceding topic.
        score = max(direct + (1 - direct) * 0.25 * prior, 0.7 * prior)
        if normalized(message) == key[0]:
            score = 1.0
        yield Candidate(prompt, reply, score)


def rerank(retrieval: RetrievalService, message: str, pool: list[Candidate]) -> None:
    """Use a bounded local batch. An optional example lookup never needs an index build."""
    embedder = retrieval.embedder
    if isinstance(embedder, LocalEmbeddings) and not embedder.cached():
        return
    try:
        query, *vectors = retrieval.vectors([message] + [item.prompt.text[:PROMPT_CHARS] for item in pool])
        query_norm = math.hypot(*query)
        similarities = []
        for vector in vectors:
            cosine = sum(a * b for a, b in zip(query, vector, strict=True)) / (query_norm * math.hypot(*vector))
            similarities.append(min(1.0, cosine))
    except Exception:
        logger.warning("Local example embeddings unavailable. Using word matches only.")
        return
    for item, cosine in zip(pool, similarities, strict=True):
        # The English encoder maps many unrelated Urdu words to the same token.
        # Require a lexical or cross-script cue before boosting these samples.
        if not item.score and (ARABIC_SCRIPT.search(message) or ARABIC_SCRIPT.search(item.prompt.text)):
            continue
        if cosine >= 0.65 or item.score > 0:
            item.score = max(item.score, 0.75 * cosine + 0.25 * item.score)


def find_examples(retrieval: RetrievalService, profile_id: str, revision: int, message: str,
                  previous: str, excluded: set[str]) -> list[Candidate]:
    # Resolve all role labels from the reviewed revision. A client cannot supply them.
    with retrieval.database.sessions() as session:
        persona = session.scalar(select(ProfilePersona).join(ExampleSharing).join(
            Conversation, Conversation.id == ProfilePersona.conversation_id,
        ).where(
            ProfilePersona.profile_id == profile_id, Conversation.profile_id == profile_id,
            ProfilePersona.enabled.is_(True), ProfilePersona.revision == revision,
            ExampleSharing.revision == revision,
        ))
        if not persona:
            return []
        pool = heapq.nlargest(POOL_SIZE, candidates(session, persona, message, previous, excluded),
                              key=lambda item: (item.score, item.prompt.sequence_number))
    if not pool:
        return []
    rerank(retrieval, message, pool)
    selected = []
    seen = set()
    for item in sorted(pool, key=lambda item: -item.score):
        if item.score < 0.35:
            break
        keys = {normalized(text) for text in item.text().values()}
        if keys & seen:
            continue
        seen.update(keys)
        selected.append(item)
        if len(selected) == MAX_EXAMPLES:
            break
    if not selected:
        return []
    # An edit or role change while ranking cancels the earlier grant.
    with retrieval.database.sessions() as session:
        grant = session.get(ExampleSharing, profile_id)
        return selected if grant and grant.revision == revision else []
