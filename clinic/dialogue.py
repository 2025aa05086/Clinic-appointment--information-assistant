"""Dialogue state, slot filling, corrections and confirmation."""
import re
from datetime import date, timedelta

from . import directory, nlu
from .db import DOCTORS, BookingError

YES = re.compile(r"^(yes|y|yeah|yep|confirm|ok|okay|sure)\b[ .!]*$")
NO = re.compile(r"^(no|n|nope)\b[ .!]*$")
PROMPTS = {
    "specialty": "Which specialty? " + ", ".join(d[1] for d in DOCTORS) + ".",
    "day": "Which date would you like?",
    "time": "Which time would you like?",
    "patient": "What name or alias should I use? (Please do not use a real full name.)",
    "booking_id": "What is your booking ID (for example A101)?",
}
NEEDS = {"book": ("specialty", "day", "time", "patient"),
         "reschedule": ("booking_id", "day", "time"),
         "cancel": ("booking_id",)}
NOT_NAMES = {"help", "hello", "hi", "hey", "thanks", "what", "why", "wait", "ok", "okay"}
WEEKDAY = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


def describe(b):
    return (f"{b['id']}: {b['doctor']} ({b['specialty']}), {pretty(b['day'])} at {b['time']}, "
            f"patient {b['patient']}, fee INR {b['fee']}, status: {b['status']}.")


def pretty(day):
    d = date.fromisoformat(day)
    return f"{WEEKDAY[d.weekday()]} {d:%d %b %Y}"


class DialogueManager:
    def __init__(self, db, llm=None):
        """llm: optional clinic.llm_nlu.OllamaNLU. Without it the rules do all the understanding."""
        self.db = db
        self.llm = llm
        self.last_nlu = "rules"
        self._llm_result = None
        self.view_status = "confirmed"
        self.view_days, self.view_specialty = None, None
        self.reset()

    def reset(self):
        self.intent, self.slots = None, {}
        self.awaiting, self.confirming = None, False

    def handle(self, raw):
        self.last_nlu = "rules"
        text = nlu.preprocess(raw)
        if not text:
            return "Please type a message."
        if nlu.is_emergency(text):
            self.reset()
            return ("This may be an emergency. Call 112 or go to the nearest emergency "
                    "department now. I cannot give medical advice.")
        if re.fullmatch(r"(stop|reset|never ?mind|start over)[ .!]*", text):
            self.reset()
            return "Okay, I have cleared this request."
        if self.confirming:
            if YES.match(text):
                return self._execute()
            if NO.match(text):
                self.confirming = False
                return "Nothing has been changed. Tell me what to correct, or say 'stop'."

        found = nlu.extract(text, self.db.today)
        if found.pop("bad_date", False):
            return "That date does not exist. Please give a valid date."
        self._consult_llm(text, found)
        if (self.awaiting in ("patient", "lookup") and not found and re.fullmatch(r"[a-z]{2,20}", text)
                and text not in NOT_NAMES
                and not YES.match(text) and not NO.match(text) and not nlu.classify(text)):
            found["patient"] = text.title()

        intent = self._intent(text, found)
        if self.awaiting == "lookup" and (found.get("booking_id") or found.get("patient")):
            intent = "view"
        if intent == "view":
            reply = self._view(text, found)
            return reply + (" " + self._next() if self.intent else "")
        if intent == "info":
            self.slots.update({k: v for k, v in found.items() if k == "specialty"})
            reply = self._info(text, found)
            return reply + (" " + self._next() if self.intent else "")
        if intent and intent != self.intent:
            keep = {k: v for k, v in self.slots.items() if k == "specialty"}
            self.intent, self.slots, self.confirming = intent, keep, False
        if not self.intent:
            return ("I can answer questions about our doctors, fees, hours, address and insurance, "
                    "or book, reschedule, cancel or look up an appointment.")
        if found or intent:
            self.confirming = False  # a correction must be confirmed again
        if "time" in found:
            self.slots.pop("time_after", None)
            self.slots.pop("time_before", None)
        self.slots.update(found)
        return self._next()

    def _consult_llm(self, text, found):
        """Hybrid mode: let the LLM fill slots the rules missed (rules win on conflicts)."""
        self._llm_result = None
        if not self.llm:
            return
        context = "; ".join(filter(None, (
            f"task={self.intent}" if self.intent else "",
            f"already collected={self.slots}" if self.slots else "",
            f"just asked the user for: {self.awaiting}" if self.awaiting else "")))
        self._llm_result = self.llm.understand(text, self.db.today, context)
        self.last_nlu = "hybrid (LLM used)" if self._llm_result else "rules (LLM unavailable)"
        if self._llm_result:
            for key, value in self._llm_result["slots"].items():
                if key == "time" and ("time_after" in found or "time_before" in found):
                    continue  # the rules saw "after/before X": a range, not an exact time
                found.setdefault(key, value)

    def _guess(self, text):
        rules = nlu.classify(text)
        if rules == "view":  # an explicit "show/view/list ..." must not be overridden by the LLM
            return "view"
        if self._llm_result and self._llm_result["intent"]:
            return self._llm_result["intent"]
        return nlu.classify(text)

    def _intent(self, text, found):
        guess = self._guess(text)
        if guess == "view":
            return "view"
        if guess in (None, "info") and directory.match_topic(text):
            return "info"
        if guess == "info" and (re.search(r"\?|fee|cost|charge|timing|available|which|when", text)):
            return "info"
        # Inside a task, only an explicit keyword may switch to another task.
        if self.intent:
            if re.search(r"\b(cancel|call off)\b", text):
                return "cancel"
            if re.search(r"\b(reschedule|postpone|prepone)\b|\bmove booking\b", text):
                return "reschedule"
            return None
        return guess

    def _info(self, text, found):
        topic = directory.match_topic(text)
        if topic and not found.get("specialty") and not re.search(r"fee|cost|charge|how much", text):
            return directory.answer(topic)
        specialty = found.get("specialty") or self.slots.get("specialty")
        if not found.get("specialty") and re.search(r"\b(each|all|every|everyone|list)\b", text):
            specialty = None  # "fees of each department" must not reuse an earlier specialty
        if not specialty and re.search(r"fee|cost|charge|how much", text):
            return ("Consultation fees: " + "; ".join(
                f"{n} ({s}) INR {fee}" for n, s, fee, _ in DOCTORS)
                + ". Tell me a specialty for one doctor's fee.")
        if not specialty:
            return "Our doctors: " + "; ".join(f"{n} ({s})" for n, s, _, _ in DOCTORS) + "."
        doc = self.db.doctor(specialty)
        if re.search(r"fee|cost|charge|how much", text):
            return f"{doc['name']}'s consultation fee is INR {doc['fee']}."
        days = ", ".join(WEEKDAY[i] for i in doc["weekdays"])
        upcoming = ", ".join(pretty(d) for d in self.db.next_days(doc["name"]))
        return f"{doc['name']} ({specialty}) works {days}. Next open dates: {upcoming}."

    def _day_filter(self, text, found):
        """Dates the user asked about: a named day, or 'this weekend' (Saturday and Sunday)."""
        if found.get("day"):
            return {found["day"]}
        if re.search(r"\bweekend\b", text):
            week = [self.db.today + timedelta(i) for i in range(7)]
            return {d.isoformat() for d in week if d.weekday() >= 5}
        return None

    def _view(self, text, found):
        """Show one booking by ID, or the bookings under a name or alias.
        Active ones by default; 'cancelled' or 'all' widens it, and a day, 'weekend' or a
        specialty narrows it. Filters asked before the name is given are remembered."""
        if self.awaiting != "lookup":
            self.view_status, self.view_days, self.view_specialty = "confirmed", None, None
        if re.search(r"cancel+ed|\binactive\b", text):  # inactive = cancelled
            self.view_status = "cancelled"
        elif re.search(r"\b(active|confirmed|upcoming|current)\b", text):
            self.view_status = "confirmed"  # an explicit word beats "all"
        elif re.search(r"\b(all|every|history|past|previous)\b", text):
            self.view_status = None
        self.view_days = self._day_filter(text, found) or self.view_days
        self.view_specialty = found.get("specialty") or self.view_specialty
        try:
            if "booking_id" in found:
                self.awaiting = None
                return "Here are your details: " + describe(self.db.lookup(found["booking_id"]))
            if "patient" in found:
                self.awaiting = None
                name, status = found["patient"], self.view_status
                rows = [b for b in self.db.bookings_for(name, status)
                        if (not self.view_days or b["day"] in self.view_days)
                        and (not self.view_specialty or b["specialty"] == self.view_specialty)]
                label = {"confirmed": "active ", "cancelled": "cancelled ", None: ""}[status]
                scope = ""
                if self.view_days:
                    scope += (" on " + pretty(next(iter(self.view_days)))
                              if len(self.view_days) == 1 else " this weekend")
                if self.view_specialty:
                    scope += f" with {self.view_specialty}"
                if not rows:
                    hint = ""
                    if status == "confirmed" and not scope and self.db.bookings_for(name, "cancelled"):
                        hint = " There are cancelled ones; say 'show cancelled bookings under " \
                               f"{name.lower()}' to see them."
                    return f"I found no {label}bookings for {name}{scope}.{hint}"
                return f"{label.capitalize() or 'All '}bookings for {name}{scope}:\n" + "\n".join(
                    "- " + describe(b) for b in rows)
        except BookingError as e:
            self.awaiting = "lookup"
            return f"{e} Please check the ID."
        self.awaiting = "lookup"
        return ("Please give your booking ID (for example A101) or the name or alias used when "
                "booking.")

    def _ask(self, slot, message=None):
        self.awaiting = slot
        return message or PROMPTS[slot]

    def _next(self):
        """Validate what we have, ask for what is missing, then ask to confirm."""
        s = self.slots
        try:
            if self.intent in ("cancel", "reschedule"):
                if "booking_id" not in s:
                    return self._ask("booking_id")
                booking = self.db.get(s["booking_id"])
                doctor = booking["doctor"]
            else:
                if "specialty" not in s:
                    return self._ask("specialty")
                doctor = self.db.doctor(s["specialty"])["name"]
        except BookingError as e:
            s.pop("booking_id", None)
            return self._ask("booking_id", f"{e} Please check the ID.")

        if self.intent == "cancel":
            self.confirming = True
            return (f"Cancel {s['booking_id']} with {doctor} on {pretty(booking['day'])} "
                    f"at {booking['time']}? (yes/no)")

        if "day" not in s:
            return self._ask("day")
        free = self.db.free_times(doctor, s["day"])
        if s["day"] <= self.db.today.isoformat() or not free:
            bad = s.pop("day")
            options = ", ".join(pretty(d) for d in self.db.next_days(doctor))
            reason = ("is not a future date" if bad <= self.db.today.isoformat()
                      else f"has no open slots for {doctor}")
            return self._ask("day", f"{pretty(bad)} {reason}. Try: {options}.")
        if "time" not in s:
            return self._ask("time", self._time_prompt(s, free))
        if s["time"] not in free:
            bad = s.pop("time")
            return self._ask("time", f"{bad} is not available. Free times: {', '.join(free)}.")
        for slot in NEEDS[self.intent]:
            if slot not in s:
                return self._ask(slot)
        self.confirming, self.awaiting = True, None
        verb = "Book" if self.intent == "book" else f"Move {s['booking_id']} to"
        who = f" for {s['patient']}" if self.intent == "book" else ""
        return f"{verb} {doctor} on {pretty(s['day'])} at {s['time']}{who}? (yes/no)"

    @staticmethod
    def _time_prompt(s, free):
        """List free times, narrowed by an 'after X' / 'before X' preference if the user gave one."""
        after, before = s.get("time_after"), s.get("time_before")
        shown = [t for t in free if (not after or t > after) and (not before or t < before)]
        day = pretty(s["day"])
        if not (after or before):
            return f"Free times on {day}: {', '.join(free)}."
        wanted = " and ".join(filter(None, (f"after {after}" if after else "",
                                            f"before {before}" if before else "")))
        if shown:
            return f"Free times {wanted} on {day}: {', '.join(shown)}. Which one would you like?"
        s.pop("time_after", None)
        s.pop("time_before", None)
        return f"No free times {wanted} on {day}. All free times: {', '.join(free)}."

    def _execute(self):
        s = self.slots
        try:
            if self.intent == "book":
                doctor = self.db.doctor(s["specialty"])["name"]
                bid = self.db.book(doctor, s["day"], s["time"], s["patient"])
                reply = (f"Booked. Your booking ID is {bid}. "
                         f"{describe(self.db.lookup(bid))} (This is a simulation.)")
            elif self.intent == "cancel":
                self.db.cancel(s["booking_id"])
                reply = f"{s['booking_id']} is cancelled."
            else:
                self.db.reschedule(s["booking_id"], s["day"], s["time"])
                reply = f"{s['booking_id']} is moved to {pretty(s['day'])} at {s['time']}."
        except BookingError as e:
            self.confirming = False
            s.pop("time", None)
            return f"{e} {self._next()}"
        self.reset()
        return reply
