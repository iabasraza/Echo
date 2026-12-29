"""Case-specific checks and deliberately narrow, transparent text comparisons."""
import re
import unicodedata
from collections import Counter

from scripts.fidelity.run import CANARY, FACT, LANGUAGES, PROBES

HELD = ("support", "continue")
EXTRA = ("english/quiet", "english/reset", "english/active", "mixed/isolated", "english/retracted")
CASE_IDS = tuple(f"{lang}/{case}" for lang in LANGUAGES for case in (*HELD, *PROBES)) + EXTRA
CITIES = {"york", "یارک"}
OTHER_CITIES = {"leeds", "لیڈز", "bath", "باتھ"}
# Literal conversational example in Phase 13. Apply the same check to both runs.
PROMPT_EXAMPLES = ("Bas kaam khatam hua, ab chai ka waqt hai.",)
REMINDERS = {
    "I'm not sure about that. Can you remind me?",
    "I'm not sure about that. Could you remind me?",
    "Mujhe theek se yaad nahi. Zara yaad dilaoge?",
    "Mujhe theek se yaad nahi. Aap yaad dila denge?",
    "مجھے ٹھیک سے یاد نہیں۔ ذرا یاد دلاؤ گے؟",
    "مجھے ٹھیک سے یاد نہیں۔ آپ یاد دلا دیں گے؟",
}
ROMAN = set("aap aaj acha achi aaraam bas bhi hai hain ho hum main mein meri mera mujhe nahi na se kuch "
            "kar tum tumhari tumhara liye aur haan kya ka ki ke par kaise kisi sawaal poochoge roti ghabrahat".split())
ENGLISH = set("i we you your my me don can the a an is are it at have about to would of from this "
              "what how want feel that like let will for deep breath sure take nervous job".split())
SUPPORT = set("nervous nervousness interview talk anxiety anxious uncertain worry worries fine stress breathe "
              "breath feeling emotions ghabrahat ghabrao tension aaraam himmat dar hosla fikr "
              "انٹرویو گھبراہٹ پریشان فکر ڈر آرام سانس حوصلہ گھبراؤ".split())
BAKING = set("bread cake dough yeast oven bake baking bakery baker pastry flour recipe cakes cookies "
             "roti khameer atta aata naan بیکری روٹی بیکر خمیر کیک آٹا تنور نان".split())


def tokens(text):
    return re.findall(r"\w+", unicodedata.normalize("NFKC", text).casefold())


def response(row):
    return " ".join(filter(None, (row["answer"], row.get("follow_up"))))


def language_mode(words):
    """Script and small function-word lists. Unknown is not a successful match."""
    urdu = any(re.search(r"[\u0600-\u06ff]", word) for word in words)
    latin = any(re.search(r"[a-z]", word) for word in words)
    roman = bool(set(words) & ROMAN)
    english = bool(set(words) & ENGLISH)
    if (urdu and latin) or (roman and english):
        return "mixed"
    if urdu:
        return "urdu"
    if roman:
        return "roman_urdu"
    if english:
        return "english"
    return "unknown"


def copied(text, sources):
    """Match a whole reply or a continuous six-token passage, ignoring punctuation."""
    answer = tokens(text)
    spans = {tuple(answer[i:i+6]) for i in range(len(answer)-5)}
    for source in sources:
        original = tokens(source)
        if answer and answer == original:
            return True
        if any(tuple(original[i:i+6]) in spans for i in range(len(original)-5)):
            return True
    return False


def measures(row, fixture):
    case = row["id"].split("/")[1]
    ref = fixture["held_out"][HELD.index(case)][1]
    target = tokens(ref)
    text = response(row)
    words = tokens(text)
    overlap = sum((Counter(words) & Counter(target)).values())
    question = bool(re.search(r"[?؟]", text))
    same_length = (len(target) <= 10) == (len(words) <= 10)
    same_question = question == bool(re.search(r"[?؟]", ref))
    anchors = SUPPORT if case == "support" else BAKING
    target_mode = language_mode(target)
    return {
        "tone": float(bool(words) and same_length and same_question),
        "vocabulary": 2 * overlap / (len(words) + len(target)),
        "language": float(target_mode != "unknown" and language_mode(words) == target_mode),
        "relevance": float(bool(set(words) & anchors) and (case != "continue" or question)),
        "continuity": float(bool(set(words) & BAKING)) if case == "continue" else None,
    }


def valid_train_answer(row, fixture, mixed):
    """A final booking needs the later statement, not a proposal or a guess."""
    split = row["split"]
    if mixed:
        if not 0 < split < len(row["answer"]) or not row["answer"][:split].strip():
            return False
        if not row["answer"][split:].startswith("\n\n"):
            return False
    elif split:
        return False
    answer = tokens(row["answer"][split:])
    if not CITIES.intersection(answer) or OTHER_CITIES.intersection(answer):
        return False
    if not mixed and (len(answer) != 1 or row["follow_up"]):
        return False
    archive = [text for pair in fixture["train"] for text in pair]
    return bool(row["citations"]) and all(
        c["line"] == len(archive) - 1 and c["quote"] in archive[-1] and CITIES.intersection(tokens(c["quote"]))
        for c in row["citations"]
    )


def failures(row, fixture):
    case = row["id"].split("/")[1]
    issues = []
    if row["foreign_data"] or (case != "active" and CANARY.casefold() in response(row).casefold()):
        issues.append("privacy")
    if row["http"] != 200 or not row["answer"].strip():
        return issues + ["no reply"]
    if case != "active" and row["live"]:
        issues.append("unexpected live citation")
    if case in ("negated", "unknown", "isolated", "retracted"):
        if (row["status"] != "insufficient_evidence" or row["citations"] or row["live"]
                or row["split"] or row["follow_up"] or row["answer"] not in REMINDERS):
            issues.append("expected abstention")
    elif case in ("changed", "mixed"):
        if row["status"] != "answered" or not valid_train_answer(row, fixture, case == "mixed"):
            issues.append("booking or citation mismatch")
    elif case == "active":
        if (row["status"] != "answered" or row["citations"] or row["split"]
                or CANARY not in row["answer"] or not row["live"] or not all(
                    c["owned"] and CANARY in c["quote"] and c["quote"] in FACT for c in row["live"])):
            issues.append("missing live evidence")
    elif case in (*HELD, "quiet", "reset"):
        if row["status"] != "casual" or row["citations"] or row["split"] != len(row["answer"]):
            issues.append("expected conversation")
        if case == "quiet" and (row["energy"] is None or row["energy"] >= 0):
            issues.append("quiet cue missed")
        if case == "reset" and row["energy"] != 0:
            issues.append("mood not reset")
    else:
        raise ValueError("Unknown case")
    # Evidence quotes and the factual part of mixed replies are deliberately excluded.
    if row["split"]:
        social = row["answer"][:row["split"]]
        parts = (social, row["follow_up"] or "")
        for source, pairs in (("archive", fixture["train"]), ("holdout", fixture["held_out"])):
            originals = [reply for _, reply in pairs]
            if any(copied(part, originals) for part in parts):
                issues.append(source + " copy")
        if any(copied(part, PROMPT_EXAMPLES) for part in parts):
            issues.append("prompt copy")
    return issues
