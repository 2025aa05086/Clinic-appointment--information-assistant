from clinic import nlu
from conftest import TODAY


def test_entities():
    found = nlu.extract("skin doctor on friday at 4 pm", TODAY)
    assert found == {"specialty": "dermatology", "day": "2026-12-11", "time": "16:00"}


def test_invalid_date():
    assert nlu.extract("31 feb", TODAY) == {"bad_date": True}


def test_emergency():
    assert nlu.is_emergency("i have chest pain")


def test_times_and_relative_dates():
    assert nlu.parse_time("at 4 pm") == "16:00"
    assert nlu.parse_time("12 am") == "00:00"
    assert nlu.parse_date("day after tomorrow", TODAY).isoformat() == "2026-12-09"


def test_preprocess_normalises():
    assert nlu.preprocess("  Hello   WORLD ") == "hello world"


def test_intent_keywords():
    assert nlu.classify("please cancel booking a101") == "cancel"
    assert nlu.classify("reschedule a101") == "reschedule"


def test_time_bounds():
    assert nlu.extract("after 2pm", TODAY) == {"time_after": "14:00"}
    assert nlu.extract("before 11:30", TODAY) == {"time_before": "11:30"}
    assert nlu.extract("at 2pm", TODAY) == {"time": "14:00"}
