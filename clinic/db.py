"""Mock clinic directory and booking logic (SQLite). Synthetic data only."""
import sqlite3
from datetime import date, timedelta

# name, specialty, fee (INR), working weekdays (0=Mon)
DOCTORS = [
    ("Dr. Asha Rao", "dermatology", 600, (0, 2, 4)),
    ("Dr. Vikram Shah", "cardiology", 900, (1, 3)),
    ("Dr. Meera Iyer", "pediatrics", 500, (0, 1, 2, 3, 4)),
    ("Dr. Sameer Khan", "orthopedics", 700, (2, 4, 5)),
    ("Dr. Neha Das", "general medicine", 400, (0, 1, 2, 3, 4, 5)),
]
TIMES = ("10:00", "11:00", "12:00", "16:00", "17:00")


class BookingError(Exception):
    """A booking request that cannot be carried out."""


class ClinicDB:
    def __init__(self, path=":memory:", today=None, days=14):
        self.today = today or date.today()
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.executescript("""
            CREATE TABLE IF NOT EXISTS slots(doctor TEXT, day TEXT, time TEXT,
                PRIMARY KEY(doctor, day, time));
            CREATE TABLE IF NOT EXISTS bookings(id INTEGER PRIMARY KEY, doctor TEXT,
                day TEXT, time TEXT, patient TEXT, status TEXT);
        """)
        for name, _, _, weekdays in DOCTORS:
            for offset in range(1, days + 1):
                d = self.today + timedelta(offset)
                if d.weekday() in weekdays:
                    self.conn.executemany("INSERT OR IGNORE INTO slots VALUES(?,?,?)",
                                          [(name, d.isoformat(), t) for t in TIMES])
        self.conn.commit()

    @staticmethod
    def doctor(specialty):
        for name, spec, fee, weekdays in DOCTORS:
            if spec == specialty:
                return {"name": name, "specialty": spec, "fee": fee, "weekdays": weekdays}
        raise BookingError(f"We have no {specialty} doctor.")

    def free_times(self, doctor, day):
        rows = self.conn.execute(
            """SELECT time FROM slots s WHERE doctor=? AND day=? AND NOT EXISTS
               (SELECT 1 FROM bookings b WHERE b.doctor=s.doctor AND b.day=s.day
                AND b.time=s.time AND b.status='confirmed') ORDER BY time""",
            (doctor, day))
        return [r[0] for r in rows]

    def next_days(self, doctor, after=None, limit=3):
        after = after or self.today.isoformat()
        days = [r[0] for r in self.conn.execute(
            "SELECT DISTINCT day FROM slots WHERE doctor=? AND day>? ORDER BY day", (doctor, after))]
        return [d for d in days if self.free_times(doctor, d)][:limit]

    def _check_free(self, doctor, day, time):
        if day <= self.today.isoformat():
            raise BookingError("Bookings must be for a future date.")
        if time not in self.free_times(doctor, day):
            raise BookingError("That slot is not available.")

    def book(self, doctor, day, time, patient):
        self._check_free(doctor, day, time)
        cur = self.conn.execute(
            "INSERT INTO bookings(doctor,day,time,patient,status) VALUES(?,?,?,?,'confirmed')",
            (doctor, day, time, patient))
        self.conn.commit()
        return f"A{100 + cur.lastrowid}"

    def get(self, booking_id):
        number = int(booking_id.upper().lstrip("A")) - 100
        row = self.conn.execute(
            "SELECT doctor,day,time,patient FROM bookings WHERE id=? AND status='confirmed'",
            (number,)).fetchone()
        if not row:
            raise BookingError(f"I found no active booking {booking_id.upper()}.")
        return dict(zip(("doctor", "day", "time", "patient"), row), id=number)

    def cancel(self, booking_id):
        b = self.get(booking_id)
        self.conn.execute("UPDATE bookings SET status='cancelled' WHERE id=?", (b["id"],))
        self.conn.commit()

    def reschedule(self, booking_id, day, time):
        b = self.get(booking_id)
        self._check_free(b["doctor"], day, time)
        self.conn.execute("UPDATE bookings SET day=?, time=? WHERE id=?", (day, time, b["id"]))
        self.conn.commit()

    def lookup(self, booking_id):
        """Any booking (confirmed or cancelled) with its doctor's specialty and fee."""
        try:
            number = int(booking_id.upper().lstrip("A")) - 100
        except ValueError:
            raise BookingError(f"{booking_id} is not a valid booking ID.") from None
        row = self.conn.execute(
            "SELECT doctor,day,time,patient,status FROM bookings WHERE id=?", (number,)).fetchone()
        if not row:
            raise BookingError(f"I found no booking {booking_id.upper()}.")
        return self._describe(number, row)

    def bookings_for(self, patient, status="confirmed"):
        """Bookings under this name or alias, soonest first. status: 'confirmed', 'cancelled' or
        None for all."""
        rows = self.conn.execute(
            """SELECT id,doctor,day,time,patient,status FROM bookings
               WHERE lower(patient)=lower(?) AND (? IS NULL OR status=?) ORDER BY day,time""",
            (patient, status, status))
        return [self._describe(r[0], r[1:]) for r in rows]

    @staticmethod
    def _describe(number, row):
        doctor, day, time, patient, status = row
        specialty, fee = next((d[1], d[2]) for d in DOCTORS if d[0] == doctor)
        return {"id": f"A{100 + number}", "doctor": doctor, "specialty": specialty, "fee": fee,
                "day": day, "time": time, "patient": patient, "status": status}
