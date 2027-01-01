"""Learn how one person writes, directly from their imported messages."""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cached_property
from statistics import median

from sqlalchemy import select

from app.database import Message
from app.lexical import STOP
from app.retrieval import NEW_TOPIC_AFTER, usable


WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)?")
EMOJI = re.compile("[\U0001f300-\U0001faff\u2600-\u27bf]")
URDU = re.compile(r"[\u0600-\u06ff]")
LATIN = re.compile(r"[A-Za-z]")
# Common words that belong to only one of the two languages people type in English letters.
ENGLISH = set("""you your the and what what's when where who why how this that with have has had was were will would can could
should don't didn't can't i'm i've i'll it's my we our they he she his her not just about from there here they're""".split())
ROMAN_URDU = set("""hai hain ho hun hoon tha thi thay kya kyun kyu kaise kaisa kaisi kab kahan kaun ka ki ke ko ne se mein mai mujhe mujh
tum tumhe tumhari tumhara tumhare aap ap mera meri mere nahi nahin nai haan han acha achha yaar yar aur bhi phir abhi kal aaj bohat bohot bahut
raha rahi rahe gaya gayi gaye karo kar karna wo woh ye yeh koi kuch""".split())
# A message sent much later doesn't answer the last one.
REPLY_GAP = timedelta(hours=12)
MAX_TEXTS = 5


@dataclass(frozen=True)
class Line:
    id: str
    speaker: str
    text: str
    timestamp: datetime | None


@dataclass(frozen=True)
class Exchange:
    """Everything said to the person, then every text they sent back."""
    prompt: tuple[Line, ...]
    reply: tuple[Line, ...]


class Transcript:
    def __init__(self, lines: list[Line], target: str):
        self.lines = lines
        self.target = target
        self.position = {line.id: index for index, line in enumerate(lines)}

    @classmethod
    def load(cls, session, conversation_id: str, target: str):
        rows = session.scalars(select(Message).where(
            Message.conversation_id == conversation_id,
        ).order_by(Message.sequence_number))
        return cls([Line(row.id, row.speaker or "Unknown", row.text.strip(), row.timestamp)
                    for row in rows if usable(row)], target)

    @cached_property
    def exchanges(self) -> list[Exchange]:
        runs: list[list[Line]] = []
        for line in self.lines:
            if runs and (runs[-1][0].speaker == self.target) == (line.speaker == self.target) and not late(runs[-1][-1], line):
                runs[-1].append(line)
            else:
                runs.append([line])
        return [Exchange(tuple(before[-MAX_TEXTS:]), tuple(after[:MAX_TEXTS]))
                for before, after in zip(runs, runs[1:])
                if before[0].speaker != self.target and after[0].speaker == self.target and not late(before[-1], after[0])]

    @cached_property
    def exchange_by_line(self) -> dict[str, Exchange]:
        return {line.id: item for item in self.exchanges for line in item.prompt + item.reply}

    def examples(self, related: list[str], count: int = 15) -> list[Exchange]:
        """Replies to similar messages first, then a spread across the whole chat."""
        similar = [self.exchange_by_line[key] for key in related if key in self.exchange_by_line]
        step = max(1, len(self.exchanges) // count)
        chosen = {id(item): item for item in similar[:10] + self.exchanges[::-step]}
        return list(chosen.values())[:count]

    def around(self, ids: list[str], before: int = 2, after: int = 3) -> range:
        positions = [self.position[key] for key in ids if key in self.position]
        if not positions:
            return range(0)
        start, end = min(positions), max(positions)
        for _ in range(before):
            if start and not new_topic(self.lines[start - 1], self.lines[start]):
                start -= 1
        for _ in range(after):
            if end + 1 < len(self.lines) and not new_topic(self.lines[end], self.lines[end + 1]):
                end += 1
        return range(start, end + 1)

    @cached_property
    def span(self) -> str:
        dates = [line.timestamp for line in self.lines if line.timestamp]
        if not dates:
            return "The dates of the chat history are unknown."
        return f"The chat history runs from {day(min(dates))} to {day(max(dates))}."

    @cached_property
    def style(self) -> str:
        """Plain statements about habits, computed without a model."""
        texts = [line.text for line in self.lines if line.speaker == self.target]
        others = [line.text for line in self.lines if line.speaker != self.target]
        lengths = sorted(len(text.split()) for text in texts)
        notes = [f"- Usual message: about {round(median(lengths))} words. Long ones reach {lengths[int(len(lengths) * 0.9)]}."]
        if self.exchanges:
            several = sum(len(item.reply) > 1 for item in self.exchanges) / len(self.exchanges)
            notes.append(f"- Sends several short texts in a row in {several:.0%} of replies.")
            questions = sum(
                any("?" in line.text or "؟" in line.text for line in item.reply)
                for item in self.exchanges
            ) / len(self.exchanges)
            notes.append(f"- Asks a question or counter-question back in {questions:.0%} of replies.")

        urdu = sum(bool(URDU.search(text)) for text in texts) / len(texts)
        latin = [text for text in texts if LATIN.search(text)]
        if urdu >= 0.05:
            notes.append(f"- Writes in Urdu script in {urdu:.0%} of messages.")
        if latin:
            if sum(text[0].islower() for text in latin) / len(latin) >= 0.5:
                notes.append("- Usually starts messages in lowercase.")
        if sum(text.endswith((".", "۔")) for text in texts) / len(texts) < 0.1:
            notes.append("- Almost never ends a message with a full stop.")

        emojis = Counter(mark for text in texts for mark in EMOJI.findall(text))
        share = sum(bool(EMOJI.search(text)) for text in texts) / len(texts)
        notes.append(f"- Uses emojis in {share:.0%} of messages, mostly {' '.join(mark for mark, _ in emojis.most_common(6))}"
                     if share >= 0.02 else "- Almost never uses emojis.")
        if words := favourite_words(texts, others):
            notes.append("- Words they use more than others: " + ", ".join(words))
        if phrases := favourite_phrases(texts):
            notes.append("- Phrases they repeat: " + ", ".join(f'"{phrase}"' for phrase in phrases))
        return "\n".join(notes)

    @cached_property
    def dominant_language(self) -> str:
        """How this person usually texts when they start a conversation."""
        texts = [line.text for line in self.lines if line.speaker == self.target]
        if not texts:
            return "English"
        urdu_lines = sum(bool(URDU.search(t)) for t in texts)
        if urdu_lines / len(texts) >= 0.4:
            return "Urdu script"
        words = [w for t in texts for w in words_in(t)]
        eng = sum(w in ENGLISH for w in words)
        rom = sum(w in ROMAN_URDU for w in words)
        if rom > 0 and eng > 0 and min(eng, rom) / max(eng, rom) >= 0.35:
            return "natural mixed Roman Urdu and English"
        if rom > eng:
            return "Roman Urdu (Urdu in English letters)"
        return "English"

    def openers(self, count: int = 8) -> list[str]:
        """Real messages where this person initiated a conversation after a silence gap."""
        starters: list[str] = []
        index = 0
        while index < len(self.lines):
            line = self.lines[index]
            is_fresh_start = index == 0 or new_topic(self.lines[index - 1], line)
            if is_fresh_start and line.speaker == self.target:
                burst = [line.text]
                cursor = index + 1
                while (cursor < len(self.lines) and len(burst) < 3
                       and self.lines[cursor].speaker == self.target
                       and not late(self.lines[cursor - 1], self.lines[cursor])):
                    burst.append(self.lines[cursor].text)
                    cursor += 1
                snippet = "\n".join(t[:240] for t in burst if t.strip())
                if snippet and snippet not in starters:
                    starters.append(snippet)
                index = cursor
            else:
                index += 1
        if not starters:
            # Fall back to short lively replies from this person so voice stays authentic.
            for item in self.exchanges[:count]:
                snippet = "\n".join(line.text[:240] for line in item.reply[:2])
                if snippet and snippet not in starters:
                    starters.append(snippet)
        return starters[:count]


def late(before: Line, after: Line, gap: timedelta = REPLY_GAP) -> bool:
    return bool(before.timestamp and after.timestamp and after.timestamp - before.timestamp > gap)


def new_topic(before: Line, after: Line) -> bool:
    return late(before, after, NEW_TOPIC_AFTER)


def day(value: datetime) -> str:
    return f"{value.day} {value:%B %Y}"


def language(text: str) -> str | None:
    """Name the language of a message, or None when it is too short to tell."""
    if URDU.search(text):
        return "Urdu script"
    words = words_in(text)
    english, roman = sum(word in ENGLISH for word in words), sum(word in ROMAN_URDU for word in words)
    if english == roman:
        return None
    return "English" if english > roman else "Roman Urdu (Urdu in English letters)"


def words_in(text: str) -> list[str]:
    return WORD.findall(text.casefold())


def favourite_words(texts: list[str], others: list[str], limit: int = 25) -> list[str]:
    mine = Counter(word for text in texts for word in words_in(text))
    theirs = Counter(word for text in others for word in words_in(text))
    total, other_total = sum(mine.values()) or 1, sum(theirs.values()) or 1

    def weight(word):
        ratio = (mine[word] / total) / ((theirs[word] + 1) / (other_total + 1))
        return mine[word] * min(ratio, 5)

    candidates = [word for word, count in mine.items() if count >= 3 and word not in STOP and len(word) > 1]
    return sorted(candidates, key=weight, reverse=True)[:limit]


def favourite_phrases(texts: list[str], limit: int = 15) -> list[str]:
    counts: Counter[str] = Counter()
    for text in texts:
        words = words_in(text)
        for size in (2, 3, 4):
            # Count once per message, so one long repetition can't dominate.
            counts.update({" ".join(words[i:i + size]) for i in range(len(words) - size + 1)
                           if not all(word in STOP for word in words[i:i + size])})
    ranked = sorted((item for item in counts.items() if item[1] >= 3),
                    key=lambda item: (-item[1] * len(item[0].split()), item[0]))
    chosen: list[str] = []
    for phrase, _ in ranked:
        if not any(phrase in other or other in phrase for other in chosen):
            chosen.append(phrase)
            if len(chosen) == limit:
                break
    return chosen
