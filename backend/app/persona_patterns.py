"""Observable cues in adjacent text. These rules do not identify real relationships."""

import re
from collections import Counter
from collections.abc import Iterator
from typing import Literal

from pydantic import BaseModel

from app.database import Message


class Example(BaseModel):
    prompt_id: str
    reply_id: str
    prompt: str
    reply: str


def example(prompt: Message, reply: Message, offset: int = 0) -> Example:
    start = max(0, offset - 80)
    return Example(prompt_id=prompt.id, reply_id=reply.id, prompt=prompt.text[:240],
                   reply=reply.text[start:start + 240])


class Observation(BaseModel):
    habit: Literal["greeting", "comfort", "disagreement", "language_switching", "topic_initiation"]
    value: str
    count: int
    example: Example


class Candidate(BaseModel):
    kind: Literal["nickname", "familiarity"]
    value: str
    count: int
    example: Example


# Resolve competing interpretations of one reply in order, giving the more
# specific expression priority. Count each value at most once per reply.
OPENERS = {
    "greeting": {
        "salaam": r"^\s*(?:sala+m|assalam(?:u|o)? ?(?:o )?alaikum|wa[ -]?alaikum(?: assalam)?|سلام|السلام علیکم|وعلیکم السلام)\b",
        "time_of_day": r"^\s*(?:good (?:morning|afternoon|evening)|subah bakhair|صبح بخیر)\b",
        "casual": r"^\s*(?:hi+|he+y+|hello+|hiya|yo)\b",
    },
    "comfort": {
        "offer_support": r"\b(?:i['’]m here for you|i am here for you|want to talk|i['’]m listening|main hoon na|mein hoon na|میں ہوں نا|بات کرنا چاہو)\b",
        "empathize": r"\b(?:that sounds (?:hard|tough|rough|painful)|sorry to hear|i understand|samajh (?:sakta|sakti) hoon|افسوس ہوا|سمجھ سکتا ہوں|سمجھ سکتی ہوں)\b",
        "reassure": (
            r"\b(?:don['’]t worry|it['’]s (?:okay|alright)|you['’]ve got this|tension (?:mat|na) lo|"
            r"fik(?:a)?r (?:mat|na) karo|sab theek ho ja[ey]+ga|him+aa?t (?:karo|rakho)|"
            r"tum kar\s*lo\s*g(?:e|ay|y)|تم کر لو گے|فکر نہ کرو|سب ٹھیک ہو جائے گا)\b"
        ),
    },
    "disagreement": {
        "softened": r"\b(?:i don['’]t think so|i see your point but|i['’]m not sure i agree|maybe not|mujhe nahi lagta|shayad nahi|مجھے نہیں لگتا|شاید نہیں)\b",
        "direct": r"\b(?:i disagree|i don['’]t agree|that['’]s wrong|bilkul nahi|yeh ghalat hai|بالکل نہیں|یہ غلط ہے)\b",
    },
    "topic_initiation": {
        "change_subject": r"^\s*(?:by the way|btw|guess what|on another note|speaking of|waise|wesay|suno|ویسے|سنو)\b",
        "suggest_activity": r"^\s*(?:let['’]s|how about|shall we|want to|chalo|چلو|آؤ)\b",
    },
}
MARKERS = {habit: {value: re.compile(pattern, re.IGNORECASE) for value, pattern in options.items()}
           for habit, options in OPENERS.items()}
FAMILIARITY = {
    "friendly": re.compile(r"\b(?:yaar|bro|buddy|bestie|dost|یار|دوست)\b", re.I),
    "affectionate": re.compile(r"\b(?:jaan|jaanu|darling|sweetheart|جان|جانو)\b", re.I),
    "respectful": re.compile(r"\b(?:ji|sir|madam|جی|جناب)\b", re.I),
}
# Single-word vocatives only. Keep full sentences, links and arbitrary model
# instructions out of the address field even if a caller edits the request.
VOCATIVE = re.compile(
    r"^\s*(?:(?:hi+|hey+|hello+|sala+m|سلام)\s+([a-z\u0621-\u063a\u0641-\u064a\u0679-\u06d3]{2,24})(?=\s*$|[,،!.؟?])"
    r"|([^\W\d_]{2,24})\s*[,،])", re.I,
)
SKIP = set("""hi hey hello salam salaam heyya thanks thank welcome yes no nah nope okay ok well sorry actually
    please wait sure so now today look listen there everyone all good haha lol btw waise suno chalo acha achha
    haan han nahi bilkul tum aap main i we you it but and oh hmm great nice پہلے ہاں سلام نہیں اچھا سنو چلو""".split())
LATIN = re.compile("[A-Za-z]")
URDU_SCRIPT = re.compile(r"[\u0621-\u063a\u0641-\u064a\u0679-\u06d3]")
ROMAN = re.compile(r"\b(?:yaar|kya|kaise|aap|tum|mujhe|bohat|hai|hain|hoon|nahi|haan|chalo|acha|theek|waise|kal|aaj)\b", re.I)
ENGLISH = re.compile(r"\b(?:you|your|the|let['’]s|thanks|please|today|really|sorry|what|this|that|good|busy|fine|great|okay|but|work|meeting|tomorrow|right|now)\b", re.I)


def language_marker(prompt: str, reply: str) -> tuple[str, int] | None:
    latin, urdu = LATIN.search(reply), URDU_SCRIPT.search(reply)
    if latin and urdu:
        return "mix_scripts", max(latin.start(), urdu.start())
    roman, english = ROMAN.search(reply), ENGLISH.search(reply)
    if roman and english:
        return "mix_english_roman_urdu", max(roman.start(), english.start())
    if urdu and LATIN.search(prompt) and not URDU_SCRIPT.search(prompt):
        return "switch_to_urdu_script", urdu.start()
    if latin and URDU_SCRIPT.search(prompt) and not LATIN.search(prompt):
        return "switch_to_latin_script", latin.start()
    return None


def markers(prompt: Message, reply: Message) -> Iterator[tuple[str, str, int]]:
    for habit, choices in MARKERS.items():
        for value, pattern in choices.items():
            if match := pattern.search(reply.text):
                yield habit, value, match.start()
                break
    if switch := language_marker(prompt.text, reply.text):
        yield "language_switching", *switch
    for value, pattern in FAMILIARITY.items():
        if match := pattern.search(reply.text):
            yield "familiarity", value, match.start()
    if match := VOCATIVE.match(reply.text):
        word = match.group(1) or match.group(2)
        if (word.isalpha() and word.casefold() not in SKIP
                and word.casefold() not in {prompt.speaker.casefold(), reply.speaker.casefold()}
                and not any(p.fullmatch(word) for p in FAMILIARITY.values())):
            yield "nickname", word, match.start()


class Patterns:
    def __init__(self):
        self.counts: dict[str, Counter[str]] = {}
        self.samples: dict[tuple[str, str], Example] = {}

    def observe(self, prompt: Message, reply: Message) -> None:
        for habit, value, offset in markers(prompt, reply):
            self.counts.setdefault(habit, Counter())[value] += 1
            if (habit, value) not in self.samples:
                self.samples[habit, value] = example(prompt, reply, offset)

    def observations(self) -> list[Observation]:
        return [Observation(habit=habit, value=value, count=count, example=self.samples[habit, value])
                for habit, counts in self.counts.items() if habit not in {"nickname", "familiarity"}
                for value, count in counts.most_common()]

    def candidates(self) -> list[Candidate]:
        return [Candidate(kind=kind, value=value, count=count, example=self.samples[kind, value])
                for kind in ("nickname", "familiarity")
                for value, count in self.counts.get(kind, Counter()).most_common(5)]

    def suggestions(self) -> dict[str, str]:
        # Sparse or tied observations stay visible for review without a default.
        result = {}
        for habit in (*MARKERS, "language_switching"):
            if habit in self.counts:
                top = self.counts[habit].most_common(2)
                value, count = top[0]
                if count >= 2 and (len(top) == 1 or count > top[1][1]):
                    result[habit] = value
        return result
