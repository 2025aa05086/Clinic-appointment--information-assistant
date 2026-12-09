import pytest

from clinic.db import BookingError

DOC = "Dr. Asha Rao"


def test_double_booking_rejected(db):
    db.book(DOC, "2026-12-09", "10:00", "Ravi")
    with pytest.raises(BookingError):
        db.book(DOC, "2026-12-09", "10:00", "Anu")


def test_cancel_frees_slot(db):
    bid = db.book(DOC, "2026-12-09", "10:00", "Ravi")
    db.cancel(bid)
    assert "10:00" in db.free_times(DOC, "2026-12-09")


def test_past_date_rejected(db):
    with pytest.raises(BookingError):
        db.book(DOC, "2026-12-06", "10:00", "Ravi")


def test_unknown_booking_id(db):
    with pytest.raises(BookingError):
        db.get("A999")


def test_reschedule_moves_booking_and_frees_old_slot(db):
    bid = db.book(DOC, "2026-12-09", "10:00", "Ravi")
    db.reschedule(bid, "2026-12-11", "11:00")
    assert "10:00" in db.free_times(DOC, "2026-12-09")
    assert "11:00" not in db.free_times(DOC, "2026-12-11")
