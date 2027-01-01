"""Read a chat transcript without asking the user how it is formatted.

WhatsApp exports are recognised by their date headers, and the date order is worked
out from the dates themselves. Anything else is read as "Name: message" text.
"""

import re
from collections import Counter

from app.parser.whatsapp import HEADER, MessageRecord, ParseError, parse_whatsapp

LABEL = re.compile(r"^\s*([^:\n]{1,40}?)\s*:\s*(.*)$")
MARKS = "\ufeff\u200e\u200f"


def clean(line: str) -> str:
    return line.lstrip(MARKS).replace("\u202f", " ").replace("\u00a0", " ")


def is_whatsapp(text: str) -> bool:
    for line in text.splitlines():
        if line.strip(MARKS + " \t"):
            return bool(HEADER.match(clean(line)))
    return False


def backward_jumps(records: list[MessageRecord]) -> int:
    stamps = [record.timestamp for record in records if record.timestamp]
    return sum(later < earlier for earlier, later in zip(stamps, stamps[1:]))


def read_whatsapp(text: str) -> tuple[list[MessageRecord], str]:
    """Try both date orders and keep the one whose messages run forwards in time."""
    results, errors = [], []
    for order in ("day-first", "month-first"):
        try:
            results.append((parse_whatsapp(text, date_order=order), order))
        except ParseError as error:
            errors.append(error)
    if not results:
        raise errors[0]
    return min(results, key=lambda item: backward_jumps(item[0]))


def find_speakers(text: str) -> list[str]:
    counts = Counter()
    for line in text.splitlines():
        match = LABEL.match(clean(line))
        if match and not re.search(r"https?$|\d$", match[1]):
            counts[match[1]] += 1
    if not counts:
        return []
    # Real participants label many lines; a colon inside a sentence happens once or twice.
    busiest = counts.most_common(1)[0][1]
    return [name for name, count in counts.most_common(20) if count >= 2 or count == busiest]


def read_labelled(text: str) -> list[MessageRecord]:
    speakers = set(find_speakers(text))
    if len(speakers) < 2:
        raise ParseError("Echo couldn't find who said what. Upload a WhatsApp export, "
                         "or a text file with lines like \u201cSara: hello\u201d.")
    records: list[MessageRecord] = []
    for number, raw in enumerate(text.splitlines(), 1):
        match = LABEL.match(clean(raw))
        if match and match[1] in speakers:
            records.append(MessageRecord(
                sequence_number=len(records) + 1, speaker=match[1], text=match[2], timestamp=None,
                raw_timestamp=None, message_type="message", source_type="speaker_labelled",
                source_line_start=number, source_line_end=number, raw_record=raw,
            ))
        elif records:
            last = records[-1]
            last.text = f"{last.text}\n{raw}" if last.text else raw
            last.raw_record += "\n" + raw
            last.source_line_end = number
        # Lines before the first speaker (a title, an export note) are left out.
    for record in records:
        record.text = record.text.strip("\n")
    return records


def read_transcript(text: str) -> tuple[list[MessageRecord], str, str | None]:
    """Return the messages, the format and, for WhatsApp, the date order."""
    if is_whatsapp(text):
        records, order = read_whatsapp(text)
        return records, "whatsapp", order
    return read_labelled(text), "speaker-labelled", None
