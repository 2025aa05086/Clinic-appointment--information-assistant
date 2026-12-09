
"""End-to-end integration tests for hybrid LLM and rule-based dialogue."""

import json

from clinic.dialogue import DialogueManager
from clinic.llm_nlu import OllamaNLU


def fake(content):
    """Mock Ollama transport without requiring a running server."""

    def post(url, payload, timeout):
        return {
            "message": {
                "content": (
                    content if isinstance(content, str)
                    else json.dumps(content)
                )
            }
        }

    return post


def test_llm_booking_completes_only_after_confirmation(db):
    """LLM extracts booking details; database changes only after yes."""

    response = {
        "intent": "book",
        "slots": {
            "specialty": "dermatology",
            "day": "2026-12-09",
            "time": "10:00",
            "patient": "Ravi"
        }
    }

    llm = OllamaNLU(post=fake(response))
    bot = DialogueManager(db, llm=llm)

    reply = bot.handle("Book a skin appointment for Ravi")

    # The assistant must request confirmation.
    assert reply.endswith("(yes/no)")
    assert bot.confirming is True
    assert bot.last_nlu == "hybrid (LLM used)"

    # No booking should exist before confirmation.
    count = db.conn.execute(
        "SELECT COUNT(*) FROM bookings"
    ).fetchone()[0]

    assert count == 0

    # User confirms.
    reply = bot.handle("yes")

    assert "Booked" in reply
    assert "A101" in reply

    # Database should now contain the confirmed booking.
    booking = db.lookup("A101")

    assert booking["doctor"] == "Dr. Asha Rao"
    assert booking["day"] == "2026-12-09"
    assert booking["time"] == "10:00"
    assert booking["patient"] == "Ravi"
    assert booking["status"] == "confirmed"


def test_rule_based_slots_override_conflicting_llm_values(db):
    """Rule-based extraction must win when LLM returns conflicting slots."""

    response = {
        "intent": "book",
        "slots": {
            "specialty": "cardiology",
            "day": "2026-12-11",
            "time": "11:00"
        }
    }

    llm = OllamaNLU(post=fake(response))
    bot = DialogueManager(db, llm=llm)

    bot.handle("Book a skin appointment on Wednesday")

    assert bot.slots["specialty"] == "dermatology"
    assert bot.slots["day"] == "2026-12-09"
    assert bot.slots["time"] == "11:00"


def test_invalid_llm_json_falls_back_to_rules(db):
    """Invalid LLM output must not interrupt rule-based conversation."""

    llm = OllamaNLU(post=fake("This is not valid JSON"))
    bot = DialogueManager(db, llm=llm)

    reply = bot.handle("Book a skin appointment on Wednesday")

    assert "Free times" in reply
    assert bot.slots["specialty"] == "dermatology"
    assert bot.slots["day"] == "2026-12-09"
    assert bot.last_nlu == "rules (LLM unavailable)"


def test_emergency_detection_prevents_llm_call(db):
    """Emergency screening must happen before invoking the LLM."""

    calls = []

    def post(url, payload, timeout):
        calls.append(payload)
        return {
            "message": {
                "content": json.dumps({
                    "intent": None,
                    "slots": {}
                })
            }
        }

    llm = OllamaNLU(post=post)
    bot = DialogueManager(db, llm=llm)

    reply = bot.handle("I am experiencing severe chest pain")

    assert "emergency" in reply.lower()
    assert "112" in reply
    assert len(calls) == 0
