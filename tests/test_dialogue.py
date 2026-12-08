def test_asks_for_missing_details(bot):
    assert "Which specialty" in bot.handle("I need an appointment")
    assert "Which date" in bot.handle("skin")


def test_correction_keeps_other_slots(bot):
    bot.handle("book dermatology on wednesday at 10 am")
    bot.handle("my name is Ravi")
    reply = bot.handle("actually, make it friday")
    assert "Fri 11 Dec 2026 at 10:00 for Ravi" in reply


def test_greeting_is_not_taken_as_a_name(bot):
    bot.handle("book dermatology on wednesday at 10 am")
    assert "name or alias" in bot.handle("hello")


def test_no_at_confirmation_changes_nothing(bot, db):
    bot.handle("book dermatology on wednesday at 10 am")
    bot.handle("my name is Ravi")
    assert "Nothing has been changed" in bot.handle("no")
    assert db.free_times("Dr. Asha Rao", "2026-12-09").count("10:00") == 1


def test_stop_clears_request(bot):
    bot.handle("book dermatology on wednesday")
    assert "cleared" in bot.handle("stop")
    assert bot.intent is None and bot.slots == {}


def test_empty_and_whitespace_input(bot):
    assert "Please type" in bot.handle("   ")


def test_very_long_input_is_truncated_not_crashing(bot):
    assert bot.handle("book " + "x" * 5000)


def test_double_booking_through_chat(bot):
    for _ in range(2):
        bot.reset()
        for t in ("book dermatology on wednesday at 10 am", "my name is Ravi", "yes"):
            reply = bot.handle(t)
    assert "not available" in reply or "Free times" in reply


def test_info_question_mid_booking_keeps_state(bot):
    bot.handle("book dermatology on wednesday")
    reply = bot.handle("what is the fee?")
    assert "INR 600" in reply and "Free times" in reply
    assert bot.slots["day"] == "2026-12-09"


def test_clinic_directory_topics(bot):
    assert "Garden Road" in bot.handle("where is the clinic?")
    assert "09:00-18:00" in bot.handle("what are your opening hours")
    assert "HealthFirst" in bot.handle("do you accept insurance")
    assert "wheelchair" in bot.handle("is there wheelchair access")


def test_cancel_unknown_then_valid_id_recovers(bot):
    bot.handle("cancel booking A999")
    assert "Cancel A999" not in bot.handle("hmm")


def test_reschedule_to_taken_slot(bot, db):
    db.book("Dr. Meera Iyer", "2026-12-08", "10:00", "Tara")
    bid = db.book("Dr. Meera Iyer", "2026-12-09", "10:00", "Ravi")
    bot.handle(f"reschedule {bid}")
    bot.handle("tomorrow")
    assert "not available" in bot.handle("10 am")


def test_after_time_is_a_range_not_an_exact_slot(bot):
    reply = bot.handle("bone doctor appointment wednesday after 2pm")
    assert "after 14:00" in reply and "16:00, 17:00" in reply and "10:00" not in reply
    assert "time" not in bot.slots
    assert "name or alias" in bot.handle("4 pm")


def test_bare_hour_after_means_afternoon_and_before_works(bot):
    assert "after 14:00" in bot.handle("book skin on wednesday after 2")
    assert "before 12:00" in bot.handle("actually before 12")


def test_range_with_no_free_slot_lists_all(bot):
    assert "No free times after 17:00" in bot.handle("book skin on wednesday after 5 pm")


def test_fee_question_without_specialty_lists_all_fees(bot):
    for q in ("fees", "what is the fees", "how much does it cost"):
        reply = bot.handle(q)
        assert "Dr. Asha Rao (dermatology) INR 600" in reply and "general medicine) INR 400" in reply


def test_fee_after_specialty_still_gives_one_fee(bot):
    bot.handle("when is the skin doctor available?")
    assert "INR 600" in bot.handle("and the fee?") and "INR 900" not in bot.handle("and the fee?")


def test_each_or_all_overrides_remembered_specialty(bot):
    assert "INR 700" in bot.handle("fees for ortho consultation")
    for q in ("fees for consultation of each department", "fees of all doctors", "list every fee"):
        reply = bot.handle(q)
        assert "Consultation fees:" in reply and "INR 400" in reply and "INR 900" in reply


def test_explicit_specialty_still_beats_remembered_one(bot):
    bot.handle("fees for ortho consultation")
    assert "INR 900" in bot.handle("fee for the heart doctor")
