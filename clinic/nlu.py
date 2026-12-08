"""Preprocessing, safety screening, intent classification and entity extraction."""
import json
import re
from datetime import date, timedelta
from pathlib import Path

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline

DATA = Path(__file__).resolve().parent.parent / "data" / "intents.json"
EMERGENCY = re.compile(r"chest pain|can'?t breathe|cannot breathe|difficulty breathing|"
                       r"unconscious|severe bleeding|stroke|heart attack|suicid")
SPECIALTIES = {
    "dermatology": r"derma\w*|skin", "cardiology": r"cardi\w*|heart",
    "pediatrics": r"pa?ediatric\w*|child\w*", "orthopedics": r"ortho\w*|bones?|joints?|knee",
    "general medicine": r"general|physician|fever|cold|cough",
}
WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
MONTHS = ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec")


def preprocess(text):
    return re.sub(r"\s+", " ", text.replace("’", "'")).strip().lower()[:300]


def is_emergency(text):
    return bool(EMERGENCY.search(text))


def train(path=DATA):
    examples = json.loads(Path(path).read_text())
    texts = [t.lower() for group in examples.values() for t in group]
    labels = [name for name, group in examples.items() for _ in group]
    model = make_pipeline(TfidfVectorizer(ngram_range=(1, 2)),
                          LogisticRegression(C=10, max_iter=1000))
    return model.fit(texts, labels)


_MODEL = train()


def classify(text, threshold=0.40):
    """Keyword rules first (high precision), then the TF-IDF classifier."""
    for intent, pattern in (("reschedule", r"\b(reschedule|rebook|re-book|postpone|prepone|move|shift)\b|"
                                            r"\b(different|another|new) (day|time|date|slot)\b.*\b(booking|appointment|visit)\b"),
                            ("cancel", r"\b(cancel|call off)\b|"
                                       r"\b(don'?t|do not|no longer) (want|need)\b.*\b(appointment|booking|visit|consultation)\b"),
                            ("view", r"\b(show|view|details?|status|upcoming|lookup|list)\b.*"
                                     r"\b(appointments?|bookings?|visits?|a\d{3,})\b|"
                                     r"\b(show|view|list)\b.*\b(cancel+ed|inactive)\b|\bcancel+ed (appointments?|bookings?)\b|"
                                     r"\bmy (appointments|bookings)\b|\bwhat time is my\b|"
                                     r"\bwhat('s| is| are) my\b.*\b(appointments?|bookings?)\b|"
                                     r"\b(appointments?|bookings?) (details?|status)\b|"
                                     r"\bdetails? (of|for) a\d{3,}"),
                            ("info", r"\b(fees?|cost|charges?|timings?|available|which doctors)\b"),
                            ("book", r"\b(book|appointment|set up|arrange|check-?up)\b")):
        if re.search(pattern, text):
            return intent
    probs = _MODEL.predict_proba([text])[0]
    best = probs.argmax()
    return _MODEL.classes_[best] if probs[best] >= threshold else None


def parse_date(text, today):
    """Return a date, None if no date is mentioned, or raise ValueError if invalid."""
    if "day after tomorrow" in text:
        return today + timedelta(2)
    if "tomorrow" in text:
        return today + timedelta(1)
    if "yesterday" in text:
        return today - timedelta(1)
    if re.search(r"\btoday\b", text):
        return today
    if m := re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", text):
        return date(*map(int, m.groups()))
    if m := re.search(r"\b(\d{1,2})(?:st|nd|rd|th)? (" + "|".join(MONTHS) + r")[a-z]*\b", text):
        day, month = int(m[1]), MONTHS.index(m[2]) + 1
        found = date(today.year, month, day)
        # A month far behind us means next year; a recent one is treated as past.
        return found.replace(year=today.year + 1) if (today - found).days > 180 else found
    for i, name in enumerate(WEEKDAYS):
        if re.search(rf"\b{name}\b", text):
            return today + timedelta((i - today.weekday()) % 7 or 7)
    return None


def parse_time(text):
    m = (re.search(r"\b(\d{1,2}):(\d{2})\s*(am|pm)?", text)
         or re.search(r"\b(\d{1,2})()\s*(am|pm)\b", text))
    if not m:
        return None
    hour, minute, half = int(m[1]), int(m[2] or 0), m[3]
    if half == "pm" and hour < 12:
        hour += 12
    if half == "am" and hour == 12:
        hour = 0
    return f"{hour:02d}:{minute:02d}"


BOUND = re.compile(r"\b(after|later than|post|before|earlier than|by)\s+(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b")


def parse_time_bound(text):
    """'after 2pm' -> ('time_after', '14:00'). A bare hour below 8 is read as afternoon
    (the clinic opens at 09:00), so 'after 2' means 14:00. Returns None if there is no bound."""
    m = BOUND.search(text)
    if not m:
        return None
    hour, minute, half = int(m[2]), int(m[3] or 0), m[4]
    if hour > 23 or minute > 59:
        return None
    if half == "pm" and hour < 12:
        hour += 12
    elif half == "am" and hour == 12:
        hour = 0
    elif not half and hour < 8:
        hour += 12
    key = "time_after" if m[1] in ("after", "later than", "post") else "time_before"
    return key, f"{hour:02d}:{minute:02d}"


def extract(text, today):
    entities = {}
    for specialty, pattern in SPECIALTIES.items():
        if re.search(rf"\b({pattern})\b", text):
            entities["specialty"] = specialty
            break
    try:
        if d := parse_date(text, today):
            entities["day"] = d.isoformat()
    except ValueError:
        entities["bad_date"] = True
    if bound := parse_time_bound(text):
        entities[bound[0]] = bound[1]  # a range, not an exact slot
    elif t := parse_time(text):
        entities["time"] = t
    if m := re.search(r"\ba\d{3,}\b", text):
        entities["booking_id"] = m[0].upper()
    if m := re.search(r"\b(?:my name is|name is|i am called|patient is|under(?: the)?(?: name)?(?: of)?|in (?:the )?name of) ([a-z]+)", text):
        entities["patient"] = m[1].title()
    return entities
