"""LLM integration tests use a fake transport, so they are deterministic and need no Ollama."""
import json

from clinic.db import ClinicDB
from clinic.dialogue import DialogueManager
from clinic.llm_nlu import OllamaNLU, validate
from conftest import TODAY


def fake(content):
    """Transport returning `content` (dict -> JSON, str -> raw) as Ollama would."""
    def post(url, payload, timeout):
        assert payload["options"]["temperature"] == 0 and payload["format"] == "json"
        return {"message": {"content": content if isinstance(content, str) else json.dumps(content)}}
    return post


def failing(url, payload, timeout):
    raise ConnectionRefusedError("no server")


def test_valid_reply_is_parsed():
    llm = OllamaNLU(post=fake({"intent": "book", "slots": {"specialty": "cardiology",
                                                            "day": "2026-12-11", "time": "16:00"}}))
    got = llm.understand("heart doctor friday 4pm", TODAY)
    assert got == {"intent": "book", "slots": {"specialty": "cardiology", "day": "2026-12-11",
                                               "time": "16:00"}}


def test_garbage_json_returns_none():
    assert OllamaNLU(post=fake("not json at all")).understand("hi", TODAY) is None


def test_invalid_values_are_dropped():
    raw = {"intent": "dance", "slots": {"specialty": "astrology", "day": "2026-02-31",
                                         "time": "25:99", "booking_id": "A999", "patient": "Zed"}}
    assert validate(raw, "hello there", TODAY) == {"intent": None, "slots": {}}


def test_name_not_in_message_is_rejected_as_hallucinated():
    assert validate({"intent": None, "slots": {"patient": "Ravi"}}, "hello", TODAY)["slots"] == {}
    assert validate({"intent": None, "slots": {"patient": "ravi"}}, "ravi", TODAY)["slots"] == \
        {"patient": "Ravi"}


def test_server_down_falls_back_and_backs_off():
    calls = []

    def counting(*a):
        calls.append(1)
        return failing(*a)
    llm = OllamaNLU(post=counting)
    assert llm.understand("hi", TODAY) is None
    assert llm.understand("hi", TODAY) is None  # skipped during the cooldown
    assert len(calls) == 1 and "ConnectionRefusedError" in llm.last_error


def test_llm_fixes_a_phrase_the_rules_get_wrong():
    text = "scratch my appointment please"
    rules_bot = DialogueManager(ClinicDB(today=TODAY))
    assert "Which specialty" in rules_bot.handle(text)  # rules read it as "book"
    llm = OllamaNLU(post=fake({"intent": "cancel", "slots": {}}))
    bot = DialogueManager(ClinicDB(today=TODAY), llm=llm)
    assert "booking ID" in bot.handle(text) and bot.last_nlu == "hybrid (LLM used)"


def test_llm_fills_slot_rules_cannot_parse():
    llm = OllamaNLU(post=fake({"intent": "book", "slots": {"specialty": "dermatology",
                                                            "day": "2026-12-14"}}))
    bot = DialogueManager(ClinicDB(today=TODAY), llm=llm)
    reply = bot.handle("skin appointment next monday")
    assert "Free times on Mon 14 Dec 2026" in reply


def test_rules_win_on_conflict():
    llm = OllamaNLU(post=fake({"intent": "book", "slots": {"day": "2026-12-14"}}))
    bot = DialogueManager(ClinicDB(today=TODAY), llm=llm)
    bot.handle("book dermatology on wednesday")
    assert bot.slots["day"] == "2026-12-09"


def test_llm_outage_behaves_exactly_like_rules():
    bot = DialogueManager(ClinicDB(today=TODAY), llm=OllamaNLU(post=failing))
    plain = DialogueManager(ClinicDB(today=TODAY))
    for turn in ("When is the skin doctor available?", "And the fee?"):
        assert bot.handle(turn) == plain.handle(turn)
    assert bot.last_nlu == "rules (LLM unavailable)"


def test_llm_cannot_skip_confirmation():
    llm = OllamaNLU(post=fake({"intent": "book", "slots": {"specialty": "dermatology",
                                                            "day": "2026-12-09", "time": "10:00",
                                                            "patient": "ravi"}}))
    db = ClinicDB(today=TODAY)
    bot = DialogueManager(db, llm=llm)
    reply = bot.handle("book skin wednesday 10 am for ravi")
    assert reply.endswith("(yes/no)") and "10:00" in db.free_times("Dr. Asha Rao", "2026-12-09")


def test_llm_cannot_turn_after_into_exact_time():
    llm = OllamaNLU(post=fake({"intent": "book", "slots": {"specialty": "orthopedics",
                                                            "day": "2026-12-09", "time": "14:00"}}))
    bot = DialogueManager(ClinicDB(today=TODAY), llm=llm)
    reply = bot.handle("bone doctor wednesday after 2pm")
    assert "after 14:00" in reply and "time" not in bot.slots
