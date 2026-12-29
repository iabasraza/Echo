"""Short-lived delivery cues for Echo, independent of the user and reviewed voice."""

from datetime import datetime, timedelta, timezone
from typing import Annotated

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StrictBool
from sqlalchemy.orm import Session

from app.database import SessionMood
from app.llm import TurnPlan


STEP = timedelta(minutes=30)
Level = Annotated[int, Field(strict=True, ge=-3, le=3)]


def now() -> datetime:
    return datetime.now(timezone.utc)


def toward_zero(value: int, steps: int) -> int:
    return max(0, value - steps) if value > 0 else min(0, value + steps)


class Mood(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    enabled: StrictBool = True
    energy: Level = 0
    playfulness: Level = 0
    updated_at: AwareDatetime | None = None

    def recovered(self) -> "Mood":
        if not self.enabled:
            return Mood(enabled=False)
        if not self.updated_at or not (self.energy or self.playfulness):
            return Mood()
        current = now()
        stamp = min(self.updated_at, current)
        steps = (current - stamp) // STEP
        energy = toward_zero(self.energy, steps)
        playfulness = toward_zero(self.playfulness, steps)
        if not (energy or playfulness):
            return Mood()
        # Keep the unspent portion of a recovery interval on repeated reads.
        return Mood(energy=energy, playfulness=playfulness, updated_at=stamp + steps * STEP)

    def respond(self, plan: TurnPlan) -> "Mood":
        if not self.enabled or plan.kind == "recall":
            return self
        # Shift the delivery of a response, never assign the user's emotion to Echo.
        energy, play = self.energy, self.playfulness
        if plan.intent == "switch":
            energy, play = toward_zero(energy, 1), toward_zero(play, 1)
        elif plan.intent in {"listen", "quiet"}:
            energy -= 1
            play -= 1
        elif plan.intent == "banter":
            energy += 1
            play += 1
        elif plan.intent == "celebrate":
            energy += 1
            play = toward_zero(play, 1)
        else:
            # A question about the mood must not itself change it.
            return self
        energy, play = max(-3, min(3, energy)), max(-3, min(3, play))
        if not (energy or play):
            return Mood()
        return Mood(energy=energy, playfulness=play, updated_at=now())

    def guidance(self) -> dict:
        pace = "quiet" if self.energy < 0 else "lively" if self.energy > 0 else "steady"
        humor = "gentle" if self.playfulness < 0 else "playful" if self.playfulness > 0 else "natural"
        return {"pace": pace, "humor": humor, "energy": self.energy, "playfulness": self.playfulness}


def read_mood(session: Session, session_id: str) -> Mood:
    row = session.get(SessionMood, session_id)
    if not row:
        return Mood()
    return Mood(enabled=row.enabled, energy=row.energy, playfulness=row.playfulness,
                updated_at=row.updated_at.replace(tzinfo=timezone.utc) if row.updated_at else None).recovered()


def save_mood(session: Session, session_id: str, mood: Mood) -> None:
    session.merge(SessionMood(
        session_id=session_id, enabled=mood.enabled, energy=mood.energy, playfulness=mood.playfulness,
        updated_at=mood.updated_at.astimezone(timezone.utc).replace(tzinfo=None) if mood.updated_at else None,
    ))
