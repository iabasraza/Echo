"""Conservative checks for short factual values, in addition to semantic review."""

import re
import unicodedata
from dataclasses import dataclass

from app.context import Evidence
from app.lexical import terms
from app.llm import ModelAnswer


CITY = re.compile(
    r"\b(?:(?:which|what|kis|kaun se|kons[ae]) (?:city|town|sheh[ae]r|shah[ae]r)|"
    r"city name|sheh[ae]r ka naam|کس شہر|شہر کا نام)\b", re.I)
PRICE = re.compile(
    r"\b(?:price|fare|how much (?:did .* (?:pay|spend)|.*cost|was|were)|cost of|"
    r"qeemat|keemat|kitn[aeiy] (?:paise|paisay|pese|rupay|rupees|kiraya)|"
    r"قیمت|کرایہ|کتنے (?:پیسے|روپے))\b", re.I)
AMOUNT = re.compile(
    r"[$€£₹₨]|\b(?:price|fare|paid|cost|free|rupees?|dollars?|pounds?|usd|pkr|rs|"
    r"rup[aiye]+|paise|paisay|qeemat|keemat|muft|قیمت|روپے|پیسے|مفت|کرایہ)\b", re.I)
FREE = re.compile(r"\b(?:free|muft|مفت)\b", re.I)
NEGATIVE = re.compile(r"\b(?:no|not|never|\w+n['’]t|nahi+n?|nhi|naheen|نہیں|نہ)\b", re.I)
TENTATIVE = re.compile(
    r"\b(?:maybe|might|perhaps|possibly|if|let['’]s|should|would|could|shayad|lete hain|شاید|اگر|لیتے ہیں)\b", re.I)
CANCEL = re.compile(r"\b(?:cancel(?:l?ed)?|منسوخ)\b", re.I)
# Generic request and action words cannot connect an unrelated confirmation to a denial.
GENERIC = set("""actually finally only answer name city town shehar sheher shahar waqai ho ہو
aakhir naam batao sirf kar kiya ki liya li book booked booking confirmed confirmation
شہر نام صرف واقعی آخر بتاؤ بک کیا کی لیا لی تھا تھی اگر تصدیق ہوئی""".split())


def statements(text: str):
    """Keep negation in scope. A question or a cancelled option cannot prove a value."""
    for sentence in re.findall(r"[^?!؟۔\n]+[?!؟۔]?", text):
        if sentence.endswith(("?", "؟")):
            continue
        for clause in re.split(r"\.\s+|\b(?:but|lekin|لیکن)\b", sentence, flags=re.I):
            clause = re.split(r"\binstead of\b", clause, flags=re.I)[0]
            if NEGATIVE.search(clause) or TENTATIVE.search(clause):
                continue
            if match := CANCEL.search(clause):
                # Only consider an explicit replacement after the cancellation.
                parts = re.split(r"\b(?:and|then|karke|kar ke|کر کے|اور)\b", clause[match.end():],
                                 maxsplit=1, flags=re.I)
                if len(parts) == 1:
                    continue
                clause = parts[1]
            if clause.strip():
                yield clause


def contains(text: str, value: str) -> bool:
    """Preserve punctuation, currency and word boundaries. Never accept part of a number."""
    text = unicodedata.normalize("NFKC", text).casefold()
    value = unicodedata.normalize("NFKC", value).casefold().rstrip(".۔!")
    return bool(value and re.search(r"(?<!\w)(?<!\d[.,])" + re.escape(value) + r"(?!\w|[.,]\d)", text))


def contradicts_sources(sources: Evidence, draft: ModelAnswer) -> bool:
    """Catch added numbers and clipped denials even if the semantic reviewer agrees."""
    cited = [c.quote for c in draft.citations + draft.live_citations]
    reply = draft.answer + " " + (draft.follow_up_question or "")
    for number in re.findall(r"\b\d+(?:[.,]\d+)*\b", reply):
        if not any(contains(quote, number) for quote in cited):
            return True
    if NEGATIVE.search(draft.answer):
        return False  # The semantic check still needs to evaluate the scope of the denial.
    live = {m.id: m.content for m in sources.memories}
    pairs = [(c.quote, sources.allowed[c.message_id]) for c in draft.citations]
    pairs.extend((c.quote, [live[c.memory_id]]) for c in draft.live_citations)
    for quote, texts in pairs:
        clauses = [part for text in texts
                   for part in re.split(r"[.?!؟۔\n]|\b(?:but|lekin|لیکن)\b", text, flags=re.I)
                   if quote.rstrip(".؟۔!") in part]
        if clauses and all(NEGATIVE.search(part) for part in clauses):
            return True
    return False


@dataclass(frozen=True)
class ValueCheck:
    kind: str
    topics: frozenset[str]

    @classmethod
    def for_question(cls, message: str, sources: Evidence):
        if CITY.search(message):
            kind = "place"
        elif PRICE.search(message):
            kind = "amount"
        else:
            return None
        texts = [item["text"] for item in sources.excerpts] + [m.content for m in sources.memories]
        speakers = {word for item in sources.excerpts for word in terms(item["speaker"])}
        shared = terms(message) & set().union(*(terms(text) for text in texts))
        topics = {word for word in shared - speakers - GENERIC if len(word) > 1}
        if kind == "amount":
            topics = {word for word in topics if not AMOUNT.fullmatch(word)}
        return cls(kind, frozenset(topics))

    def candidates(self, text: str):
        for statement in statements(text):
            if self.topics and not self.topics.intersection(terms(statement)):
                continue
            if self.kind == "amount" and not (FREE.search(statement) or
                                               (AMOUNT.search(statement) and re.search(r"\d", statement))):
                continue
            yield statement

    def possible(self, sources: Evidence) -> bool:
        return any(any(self.candidates(item["text"])) for item in sources.excerpts) or any(
            any(self.candidates(memory.content)) for memory in sources.memories)

    def supports(self, sources: Evidence, draft: ModelAnswer) -> bool:
        # Check full source sentences even if a verbatim quote cropped the negation.
        if self.kind == "amount" and not (FREE.fullmatch(draft.answer) or re.search(r"\d", draft.answer)):
            return False
        live = {m.id: m.content for m in sources.memories}
        pairs = [(text, citation.quote) for citation in draft.citations
                 for text in sources.allowed.get(citation.message_id, []) if citation.quote in text]
        pairs.extend((live[c.memory_id], c.quote) for c in draft.live_citations
                     if c.memory_id in live and c.quote in live[c.memory_id])
        return bool(pairs) and all(
            contains(quote, draft.answer) and any(contains(s, draft.answer) for s in self.candidates(text))
            for text, quote in pairs
        )
