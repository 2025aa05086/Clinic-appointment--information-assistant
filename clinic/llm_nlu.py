"""Optional LLM-based language understanding through a local Ollama server (stdlib only).

The LLM only turns a message into {"intent", "slots"} JSON. Everything it returns is validated
here, and the rule-based NLU plus the dialogue manager stay in charge of state, confirmation and
database writes. Any failure (server down, timeout, bad JSON) returns None so the caller falls back
to the rules.
"""
import json
import logging
import os
import re
import time
import urllib.request
from datetime import date

from .db import DOCTORS

log = logging.getLogger(__name__)

SPECIALTIES = [d[1] for d in DOCTORS]
INTENTS = ("book", "info", "cancel", "reschedule", "view")
DEFAULT_MODEL = "qwen2.5:3b"
DEFAULT_HOST = "http://localhost:11434"

SYSTEM_PROMPT = """You extract structured data from messages sent to a clinic appointment assistant.
Reply with JSON only, exactly in this shape:
{{"intent": "book"|"info"|"cancel"|"reschedule"|"view"|null,
  "slots": {{"specialty": string|null, "day": "YYYY-MM-DD"|null, "time": "HH:MM"|null,
            "booking_id": string|null, "patient": string|null}}}}
Rules:
- intent: book = make an appointment; info = question about doctors, fees, hours, address,
  insurance, parking, services or policies; cancel = cancel an existing booking; reschedule = change
  the date or time of an existing booking; view = show details or status of existing bookings; null = greeting, thanks or unclear.
- specialty must be one of: {specialties}. Map symptoms or informal words (skin, heart, bone, child,
  fever) to the closest one. Otherwise null.
- Today is {today} ({weekday}). Convert relative dates ("next monday", "in two days") to YYYY-MM-DD.
- time is 24-hour HH:MM, only when the user names one exact time. For ranges such as "after 2pm"
  or "before noon" use null.
- booking_id looks like A101. patient is only a first name or alias that the user states.
- Use null for anything the user did not say. Never guess or invent values.
{context}"""


def _post_json(url, payload, timeout):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read())


def _get_json(url, timeout):
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return json.loads(resp.read())


def validate(raw, text, today):
    """Return {"intent", "slots"} with only trustworthy values, or None if unusable."""
    if not isinstance(raw, dict):
        return None
    intent = raw.get("intent")
    intent = intent if intent in INTENTS else None
    given = raw.get("slots") if isinstance(raw.get("slots"), dict) else {}
    slots = {}
    if given.get("specialty") in SPECIALTIES:
        slots["specialty"] = given["specialty"]
    day = given.get("day")
    if isinstance(day, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        try:
            date.fromisoformat(day)
            slots["day"] = day
        except ValueError:
            pass
    time_ = given.get("time")
    if isinstance(time_, str) and re.fullmatch(r"\d{2}:\d{2}", time_):
        hh, mm = int(time_[:2]), int(time_[3:])
        if hh < 24 and mm < 60:
            slots["time"] = time_
    bid = given.get("booking_id")
    if isinstance(bid, str) and re.fullmatch(r"[Aa]\d{3,}", bid.strip()) and bid.strip().lower() in text:
        slots["booking_id"] = bid.strip().upper()
    name = given.get("patient")
    # A name must literally appear in the message, otherwise the model made it up.
    if isinstance(name, str) and re.fullmatch(r"[A-Za-z]{2,20}", name.strip()) \
            and re.search(rf"\b{re.escape(name.strip().lower())}\b", text):
        slots["patient"] = name.strip().title()
    return {"intent": intent, "slots": slots}


class OllamaNLU:
    """Calls Ollama's /api/chat with JSON output, temperature 0 and a fixed seed."""

    def __init__(self, model=None, host=None, timeout=None, post=None, cooldown=30.0):
        self.model = model or os.environ.get("OLLAMA_MODEL", DEFAULT_MODEL)
        self.host = (host or os.environ.get("OLLAMA_HOST", DEFAULT_HOST)).rstrip("/")
        self.timeout = float(timeout or os.environ.get("OLLAMA_TIMEOUT", 30))
        self._post = post or _post_json  # injectable so tests never touch the network
        self.cooldown = cooldown
        self._down_until = 0.0
        self.last_error = None

    def status(self):
        """Return (ok, message) describing whether the server and model are ready."""
        try:
            tags = _get_json(f"{self.host}/api/tags", timeout=3)
        except Exception as e:  # noqa: BLE001
            return False, f"Ollama is not reachable at {self.host} ({type(e).__name__})"
        names = [m.get("name", "") for m in tags.get("models", [])]
        if not any(n == self.model or n.split(":")[0] == self.model for n in names):
            return False, f"Ollama is running but model '{self.model}' is not pulled"
        return True, f"Ollama ready with {self.model}"

    def understand(self, text, today, context=None):
        """text is already preprocessed (lowercase). Returns validated dict or None."""
        now = time.monotonic()
        if now < self._down_until:  # recently failed: skip quickly instead of waiting again
            return None
        system = SYSTEM_PROMPT.format(
            specialties=", ".join(SPECIALTIES), today=today.isoformat(),
            weekday=today.strftime("%A"),
            context=f"Conversation so far: {context}" if context else "")
        payload = {"model": self.model, "stream": False, "format": "json", "keep_alive": "10m",
                   "options": {"temperature": 0, "seed": 0, "num_predict": 200},
                   "messages": [{"role": "system", "content": system},
                                {"role": "user", "content": text}]}
        try:
            reply = self._post(f"{self.host}/api/chat", payload, self.timeout)
            result = validate(json.loads(reply["message"]["content"]), text, today)
            self.last_error = None if result else "unusable JSON"
            return result
        except Exception as e:  # noqa: BLE001 - any failure means "fall back to rules"
            self.last_error = f"{type(e).__name__}: {e}"
            log.warning("LLM NLU failed, using rules: %s", self.last_error)
            self._down_until = now + self.cooldown
            return None


def from_env():
    """OllamaNLU when NLU_BACKEND=hybrid (or llm), otherwise None (rules only)."""
    if os.environ.get("NLU_BACKEND", "rules").lower() in ("hybrid", "llm"):
        return OllamaNLU()
    return None
