"""Unicode lexical matching for the same bounded chunks used by vector search."""

import math
import re
import unicodedata

from sqlalchemy import case, func, select

from app.database import ChunkTerm


STOP = set("""a an the and or to of in is it i did do does was were what where when which
how who we our me my us for at on about are going will was kia kya hai hain tha thi
ka ki ke ko ne mein se kis kab kahan کیا ہے ہیں کا کی کے کو نے میں سے کب کہاں""".split())

# Common conversational terms with English, Urdu and Roman Urdu spellings.
GROUPS = (
    "train rail ٹرین ریل", "ticket tickets ٹکٹ", "airport ہوائی_اڈہ",
    "flight flights پرواز parwaz parwaaz", "textbook kitab kitaab کتاب",
    "birthday salgirah سالگرہ", "food khana khaana کھانا",
    "hospital aspatal ہسپتال اسپتال", "school سکول اسکول",
    "price qeemat keemat قیمت", "exam exams imtihan imtehan امتحان",
)
ALIASES = {alias: group.split()[0] for group in GROUPS for alias in group.split()}


def terms(text: str) -> set[str]:
    text = unicodedata.normalize("NFKC", text).casefold().translate(str.maketrans("يك", "یک"))
    text = re.sub(r"[\u064b-\u0652\u0670]", "", text)
    text = re.sub(r"ہوائی\s+اڈہ", "ہوائی_اڈہ", text)
    return {ALIASES.get(word, word) for word in re.findall(r"\w+", text)
            if word not in STOP}


def lexical_candidates(session, profile_id, query, chunk_count, limit):
    words = terms(query)
    if not words:
        return {}
    scope = (ChunkTerm.profile_id == profile_id, ChunkTerm.term.in_(words))
    counts = dict(session.execute(select(ChunkTerm.term, func.count()).where(*scope)
                                  .group_by(ChunkTerm.term)).all())
    if not counts:
        return {}
    weights = {word: math.log1p(chunk_count / count) for word, count in counts.items()}
    # Unseen words reduce coverage without overwhelming exact names or identifiers.
    total = sum(weights.values()) + len(words - counts.keys())
    coverage = func.sum(case(weights, value=ChunkTerm.term, else_=0)) / total
    rows = session.execute(select(ChunkTerm.chunk_id, coverage).where(*scope)
                           .group_by(ChunkTerm.chunk_id).order_by(coverage.desc(), ChunkTerm.chunk_id)
                           .limit(limit))
    return dict(rows.all())
