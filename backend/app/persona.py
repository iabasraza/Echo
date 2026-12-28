"""Local, directional observations about how one participant replies to another."""

import re
from collections.abc import Generator, Iterable
from statistics import median
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.artifacts import usable
from app.database import Message
from app.persona_patterns import Candidate, Example, Observation, Patterns, example


SAMPLE_LIMIT = 1000
LAUGHTER = re.compile(r"😂|🤣|\b(?:lol|lmao|(?:ha){2,}|(?:ہا){2,})\b", re.IGNORECASE)
INFORMAL = re.compile(r"\b(?:tum|tumhe|tumhara|تم|تمہیں|تمہارا)\b", re.IGNORECASE)
FORMAL = re.compile(r"\b(?:aap|آپ)\b", re.IGNORECASE)


def optional_habit():
    # Preserve old four-field personas and omit unset preferences from prompts.
    return Field(default=None, exclude_if=lambda value: value is None)


class ResponseHabits(BaseModel):
    model_config = ConfigDict(extra="forbid")
    address: Literal["neutral", "tum", "aap"]
    humor: Literal["subtle", "playful"]
    questions: Literal["rare", "occasional", "frequent"]
    reply_length: Literal["brief", "balanced", "detailed"]
    greeting: Literal["salaam", "casual", "time_of_day"] | None = optional_habit()
    comfort: Literal["empathize", "reassure", "offer_support"] | None = optional_habit()
    disagreement: Literal["direct", "softened"] | None = optional_habit()
    language_switching: Literal["mix_scripts", "mix_english_roman_urdu", "switch_to_urdu_script",
                                "switch_to_latin_script"] | None = optional_habit()
    topic_initiation: Literal["change_subject", "suggest_activity"] | None = optional_habit()
    approved_nickname: str | None = Field(default=None, min_length=2, max_length=24, exclude_if=lambda v: v is None)
    approved_familiarity: Literal["friendly", "affectionate", "respectful"] | None = optional_habit()


class AppliedPersona(BaseModel):
    revision: int
    habits: ResponseHabits


class Preview(BaseModel):
    reply_count: int
    question_count: int
    laughter_count: int
    informal_count: int
    formal_count: int
    median_words: float
    truncated: bool
    suggestions: ResponseHabits
    examples: list[Example]
    observations: list[Observation]
    candidates: list[Candidate]


def exchanges(
    session: Session, conversation_id: str, user_speaker: str, target_speaker: str,
) -> Generator[tuple[Message, Message], None, None]:
    """Join original neighbors before excluding media, notices and unrelated speakers."""
    reply = aliased(Message)
    neighbors = (reply.conversation_id == Message.conversation_id) & (
        reply.sequence_number == Message.sequence_number + 1
    )
    query = select(Message, reply).join(reply, neighbors).where(
        Message.conversation_id == conversation_id, Message.speaker == user_speaker,
        reply.speaker == target_speaker,
    ).order_by(Message.sequence_number).execution_options(yield_per=100)
    for prompt, answer in session.execute(query):
        if usable(prompt) and usable(answer):
            yield prompt, answer


def analyze_pairs(pairs: Iterable[tuple[Message, Message]]) -> Preview:
    lengths, examples = [], []
    patterns = Patterns()
    questions = laughter = informal = formal = 0
    truncated = False
    for prompt, answer in pairs:
        if len(lengths) == SAMPLE_LIMIT:
            truncated = True
            break
        patterns.observe(prompt, answer)
        text = answer.text
        lengths.append(len(text.split()))
        questions += int("?" in text or "؟" in text)
        laughter += bool(LAUGHTER.search(text))
        informal += bool(INFORMAL.search(text))
        formal += bool(FORMAL.search(text))
        if len(examples) < 3:
            examples.append(example(prompt, answer))
    count = len(lengths)
    if not count:
        raise ValueError("No adjacent text replies found for these speakers. Try reversing the roles or another import.")
    typical = median(lengths)
    return Preview(
        reply_count=count, question_count=questions, laughter_count=laughter, median_words=typical,
        informal_count=informal, formal_count=formal, truncated=truncated, examples=examples,
        observations=patterns.observations(), candidates=patterns.candidates(),
        suggestions=ResponseHabits(
            **patterns.suggestions(),
            address="neutral" if informal == formal else "tum" if informal > formal else "aap",
            humor="playful" if laughter / count >= 0.2 else "subtle",
            questions="rare" if questions / count < 0.1 else "frequent" if questions / count >= 0.4 else "occasional",
            reply_length="brief" if typical <= 10 else "detailed" if typical >= 30 else "balanced",
        ),
    )
