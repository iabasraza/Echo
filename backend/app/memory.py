"""What the two of you have said in Echo since the chat was uploaded.

Every message is already saved with its chat. Before each reply, Echo reads the most
recent ones from all chats of the profile, plus older ones that share words with the
new message, so the person remembers what you talked about last time.
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import select

from app.database import ChatSession, ChatTurn
from app.lexical import terms
from app.voice import day


RECENT_TURNS = 16
RECENT_CHARS = 2500
RECALLED_EXCHANGES = 3
RECALLED_CHARS = 1500
SCANNED_TURNS = 3000
LINE_CHARS = 400


@dataclass(frozen=True)
class Said:
    session_id: str
    sequence: int
    role: str
    text: str
    at: datetime


def local(value: datetime) -> datetime:
    # SQLite returns the stored UTC time without its timezone.
    return (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone()


def load(session, profile_id: str) -> list[Said]:
    rows = session.execute(select(ChatTurn).join(ChatSession).where(ChatSession.profile_id == profile_id).order_by(
        ChatTurn.created_at.desc(), ChatTurn.sequence_number.desc(),
    ).limit(SCANNED_TURNS)).scalars()
    turns = [Said(row.session_id, row.sequence_number, row.role,
                  (row.content + ("\n" + row.follow_up_question if row.follow_up_question else "")).strip(),
                  local(row.created_at)) for row in rows]
    return sorted(turns, key=lambda turn: (turn.at, turn.session_id, turn.sequence))


def recall(turns: list[Said], message: str) -> list[Said]:
    """Older exchanges that share words with the new message, best match first."""
    wanted = terms(message)
    if not wanted:
        return []
    scored = []
    for index, turn in enumerate(turns):
        if turn.role != "user":
            continue
        pair = [turn]
        following = turns[index + 1] if index + 1 < len(turns) else None
        if following and following.role == "assistant" and (following.session_id, following.sequence) == (
                turn.session_id, turn.sequence + 1):
            pair.append(following)
        overlap = len(wanted & terms(" ".join(item.text for item in pair)))
        if overlap:
            scored.append((overlap, turn.at, pair))
    chosen, exchanges, used = [], 0, 0
    for _, _, pair in sorted(scored, key=lambda item: (item[0], item[1]), reverse=True):
        if exchanges == RECALLED_EXCHANGES:
            break
        size = sum(min(LINE_CHARS, len(item.text)) for item in pair)
        if used + size > RECALLED_CHARS:
            continue
        chosen.extend(pair)
        exchanges += 1
        used += size
    return chosen


def write(turns: list[Said], user: str, target: str) -> str:
    parts, previous = [], None
    for turn in turns:
        if previous is None or previous.at.date() != turn.at.date():
            parts.append(f"[{day(turn.at)}]")
        elif (previous.session_id, previous.sequence + 1) != (turn.session_id, turn.sequence):
            parts.append("...")
        parts.append(f"{user if turn.role == 'user' else target}: {turn.text[:LINE_CHARS]}")
        previous = turn
    return "\n".join(parts)


def echo_memory(session, profile_id: str, session_id: str, in_history: int, message: str,
                user: str, target: str, *, recent_limit: int | None = None) -> str:
    """Recent and related messages from Echo chats, leaving out the turns already sent as history."""
    limit = RECENT_TURNS if recent_limit is None else recent_limit
    turns = load(session, profile_id)
    current = sorted((turn for turn in turns if turn.session_id == session_id), key=lambda turn: turn.sequence)
    # The turns just before the new message are sent to the model as the conversation itself.
    shown = {(turn.session_id, turn.sequence) for turn in current[max(0, len(current) - in_history):]} if in_history else set()
    earlier = [turn for turn in turns if (turn.session_id, turn.sequence) not in shown]

    recent, used = [], 0
    for turn in reversed(earlier):
        used += min(LINE_CHARS, len(turn.text))
        if len(recent) == limit or used > RECENT_CHARS:
            break
        recent.append(turn)
    taken = {(turn.session_id, turn.sequence) for turn in recent}
    related = recall([turn for turn in earlier if (turn.session_id, turn.sequence) not in taken], message)
    chosen = sorted(recent + related, key=lambda turn: (turn.at, turn.session_id, turn.sequence))
    return write(chosen, user, target) or "(nothing yet)"
