"""Turn-level conversational pragmatics: reciprocity, counter-questions, and initiative."""

import re
from datetime import datetime

from app.voice import words_in

QUESTION_WORDS = {
    # English
    "what", "what's", "whats", "why", "how", "how's", "hows", "when", "where",
    "who", "which", "whose", "did", "do", "does", "are", "is", "can", "could",
    "would", "will", "shall", "should",
    # Roman Urdu
    "kya", "kia", "kyun", "kyu", "kaise", "kaisa", "kaisi", "kab", "kahan",
    "kidhar", "kaun", "konsa", "konsi", "kitna", "kitne", "kitni",
    # Urdu script
    "کیا", "کیوں", "کیسے", "کیسا", "کیسی", "کب", "کہاں", "کون", "کتنا", "کتنے",
}

BRIEF_ACKS = {
    "ok", "okay", "k", "kk", "hmm", "hm", "haan", "han", "yes", "yeah", "yep",
    "nah", "no", "nahi", "nai", "acha", "achha", "sahi", "theek", "thik", "nice",
    "cool", "lol", "lmao", "haha", "hahaha", "true", "same", "idk", "nothing",
    "nm", "bas", "jee", "ji",
}


def has_question(text: str) -> bool:
    if "?" in text or "؟" in text:
        return True
    for line in text.splitlines():
        tokens = words_in(line)
        if tokens and (tokens[0] in QUESTION_WORDS or any(w in QUESTION_WORDS for w in tokens[:3])):
            return True
    return False


def extract_question(text: str) -> str | None:
    """Pull out the question sentence or line from an assistant turn, if any."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    for line in reversed(lines):
        if "?" in line or "؟" in line:
            parts = re.split(r"(?<=[.!?؟])\s+", line)
            for part in reversed(parts):
                if "?" in part or "؟" in part:
                    return part.strip()[:160]
            return line[:160]
    for line in reversed(lines):
        if has_question(line):
            return line[:160]
    return None


def assistant_question_streak(history: list[dict]) -> int:
    streak = 0
    for turn in reversed(history):
        if turn["role"] != "assistant":
            continue
        if has_question(turn["content"]):
            streak += 1
        else:
            break
    return streak


def is_brief_reply(text: str) -> bool:
    tokens = words_in(text)
    if not tokens:
        return True
    if len(tokens) <= 2 and not has_question(text):
        return True
    if len(tokens) <= 4 and all(token in BRIEF_ACKS for token in tokens):
        return True
    return False


def turn_cue(history: list[dict], message: str, user: str, target: str) -> str:
    """Situational coaching placed beside the latest message so small models engage actively."""
    last_assistant = next((t["content"] for t in reversed(history) if t["role"] == "assistant"), None)
    asked_before = extract_question(last_assistant) if last_assistant else None
    user_asked = has_question(message)
    streak = assistant_question_streak(history)

    freshness = " Don't repeat wording or openings from your previous message in this chat." if last_assistant else ""

    if asked_before and not user_asked:
        follow = (
            "Skip ending with another question mark this turn — share a fresh reaction, tease, or detail instead."
            if streak >= 2
            else f"Then keep the momentum going with a natural follow-up or counter-question for {user}."
        )
        return (
            f'You just asked {user} "{asked_before}" and they answered. '
            f"React directly to their answer first with {target}'s real attitude or humour (don't brush past it). "
            f"{follow}{freshness}"
        )

    if user_asked and asked_before:
        return (
            f'{user} answered/responded after your question ("{asked_before}") and asked you a counter-question back. '
            f"Acknowledge their point AND answer their question with a fresh detail as {target}, then toss a playful hook or question back.{freshness}"
        )

    if user_asked:
        return (
            f"Don't just give a flat one-line answer and stop. Answer {user}'s question genuinely in {target}'s voice, "
            f"add a small detail or opinion from your side, and flip a natural counter-question back to {user}.{freshness}"
        )

    if is_brief_reply(message):
        return (
            f"{user}'s text is short — don't let the chat stall with a dry reply. "
            f"Carry the conversation like a close friend: bring up an open thread from RECENT CHATS or MEMORIES, "
            f"share something new from your day, or ask {user} an engaging question.{freshness}"
        )

    if streak >= 2:
        return (
            f"React specifically to what {user} shared with {target}'s personality and share a related thought, tease, "
            f"or mini-story from your side — don't end with another question mark since you already asked twice in a row.{freshness}"
        )

    return (
        f"React to the specific detail {user} shared like a real friend (not a passive listener), "
        f"share your own quick take, and ask ONE curious, specific follow-up question to keep the chat flowing.{freshness}"
    )


def time_of_day_phrase(now: datetime) -> str:
    hour = now.hour
    if 5 <= hour < 12:
        return f"morning ({now:%I:%M %p})"
    if 12 <= hour < 17:
        return f"afternoon ({now:%I:%M %p})"
    if 17 <= hour < 22:
        return f"evening ({now:%I:%M %p})"
    return f"late at night ({now:%I:%M %p})"
