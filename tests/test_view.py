
def book(bot, *turns):
    for t in turns:
        reply = bot.handle(t)
    return reply


def test_view_by_booking_id(bot):
    book(bot, "book dermatology on wednesday at 10 am", "my name is Ravi", "yes")
    reply = bot.handle("show details of booking A101")
    assert "A101: Dr. Asha Rao (dermatology), Wed 09 Dec 2026 at 10:00, patient Ravi" in reply
    assert "INR 600" in reply and "status: confirmed" in reply


def test_view_by_name_asks_then_lists(bot):
    book(bot, "book dermatology on wednesday at 10 am", "my name is Ravi", "yes")
    assert "booking ID" in bot.handle("show my appointments")
    reply = bot.handle("Ravi")
    assert "Active bookings" in reply and "A101" in reply


def test_view_cancelled_booking_shows_status(bot):
    book(bot, "book dermatology on wednesday at 10 am", "my name is Ravi", "yes")
    book(bot, "cancel booking A101", "yes")
    assert "status: cancelled" in bot.handle("show details of A101")


def test_view_unknown_id_and_unknown_name(bot):
    assert "no booking A999" in bot.handle("show details of A999")
    bot.handle("show my appointments")
    assert "no active bookings for Zed" in bot.handle("my name is Zed")


def test_view_does_not_break_a_booking_in_progress(bot):
    bot.handle("book dermatology on wednesday")
    bot.handle("show my appointments")
    assert bot.intent == "book" and bot.slots["day"] == "2026-12-09"


def test_cancel_and_book_wording_is_not_taken_as_view(bot):
    assert "booking ID" in bot.handle("I want to cancel my appointment")
    bot.reset()
    assert "Which specialty" in bot.handle("book an appointment")


def test_booking_confirmation_includes_details(bot):
    reply = book(bot, "book dermatology on wednesday at 10 am", "my name is Ravi", "yes")
    assert "Your booking ID is A101" in reply and "Dr. Asha Rao" in reply


def test_cancelled_bookings_can_be_listed_by_name(bot):
    book(bot, "book dermatology on wednesday at 10 am", "my name is Ravi", "yes")
    book(bot, "cancel booking A101", "yes")
    assert "no active bookings for Ravi" in book(bot, "show my appointments", "Ravi")
    reply = bot.handle("show all cancelled bookings under ravi")
    assert "Cancelled bookings for Ravi" in reply and "status: cancelled" in reply


def test_show_cancelled_is_a_view_not_a_cancel_task(bot):
    assert "booking ID" in bot.handle("show cancelled")
    assert bot.intent is None and bot.awaiting == "lookup"
    reply = bot.handle("pradeep")
    assert "no cancelled bookings for Pradeep" in reply


def test_hint_when_only_cancelled_exist(bot):
    book(bot, "book dermatology on wednesday at 10 am", "my name is Pradeep", "yes")
    book(bot, "cancel booking A101", "yes")
    bot.handle("show my appointments")
    reply = bot.handle("pradeep")
    assert "no active bookings for Pradeep" in reply and "show cancelled bookings under pradeep" in reply


def test_llm_cannot_turn_a_show_request_into_cancel(bot):
    from clinic.llm_nlu import OllamaNLU
    import json
    bot.llm = OllamaNLU(post=lambda *a: {"message": {"content": json.dumps(
        {"intent": "cancel", "slots": {}})}})
    bot.handle("show all cancelled bookings under pradeep")
    assert bot.intent is None


def _two_bookings(db):
    db.book("Dr. Asha Rao", "2026-12-09", "10:00", "Ravi")   # Wednesday
    db.book("Dr. Sameer Khan", "2026-12-12", "16:00", "Ravi")  # Saturday


def test_view_filters_by_weekend_and_day(bot, db):
    _two_bookings(db)
    reply = bot.handle("show only confirmed bookings this weekend in the name of ravi")
    assert "A102" in reply and "A101" not in reply and "this weekend" in reply
    reply = bot.handle("show bookings this saturday in the name of ravi")
    assert "A102" in reply and "A101" not in reply
    reply = bot.handle("show bookings on wednesday under ravi")
    assert "A101" in reply and "A102" not in reply


def test_view_filter_remembered_across_name_prompt(bot, db):
    _two_bookings(db)
    assert "booking ID" in bot.handle("show my bookings this weekend")
    reply = bot.handle("ravi")
    assert "A102" in reply and "A101" not in reply


def test_view_filter_by_specialty_and_empty_result(bot, db):
    _two_bookings(db)
    reply = bot.handle("show orthopedics bookings under ravi")
    assert "A102" in reply and "A101" not in reply
    assert "no active bookings for Ravi on Fri 11 Dec 2026" in bot.handle(
        "show bookings on friday under ravi")


def test_active_beats_all_but_all_alone_includes_cancelled(bot, db):
    _two_bookings(db)
    db.cancel("A101")
    reply = bot.handle("show all active bookings under the name ravi")
    assert "A102" in reply and "A101" not in reply and reply.startswith("Active")
    reply = bot.handle("show all bookings under ravi")
    assert "A101" in reply and "A102" in reply and reply.startswith("All")


def test_inactive_means_cancelled(bot, db):
    _two_bookings(db)
    db.cancel("A101")
    reply = bot.handle("show inactive bookings in the name of ravi")
    assert reply.startswith("Cancelled") and "A101" in reply and "A102" not in reply
