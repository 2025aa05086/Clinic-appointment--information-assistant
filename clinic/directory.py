"""Mock clinic directory: clinic-level facts and doctor details. Synthetic data only."""
import re

CLINIC_NAME = "Lakeview Family Clinic (fictional)"

# topic -> (pattern that triggers it, answer)
TOPICS = {
    "address": (r"address|where (is|are)|located|location|directions?|how to reach",
                "We are at 12 Garden Road, Lakeview (fictional address). Landmark: opposite "
                "the public library."),
    "hours": (r"opening|open|close|closing|hours|clinic timings?|working hours",
              "The clinic is open Mon-Sat, 09:00-18:00. It is closed on Sundays and public holidays."),
    "phone": (r"phone|call|contact|number|email|reach you",
              "Reception: 0000-000-000 (mock number), reception@lakeview-clinic.example, "
              "Mon-Sat 09:00-18:00."),
    "insurance": (r"insurance|cashless|mediclaim|cover(ed|age)?|tpa",
                  "We accept the sample plans HealthFirst and CarePlus for cashless visits. "
                  "Bring your insurance card and a photo ID."),
    "parking": (r"parking|park\b|wheelchair|accessib\w*|lift|elevator",
                "Free parking is behind the building. The clinic is on the ground floor with "
                "a ramp and wheelchair access."),
    "payment": (r"pay(ment)?|card|upi|cash",
                "You can pay by cash, card or UPI at the reception after the consultation."),
    "services": (r"services?|facilit\w*|lab|test|vaccin\w*|x-?ray",
                 "Services: general consultations, skin, heart, child and bone care, basic "
                 "lab tests, and routine vaccinations (sample list)."),
    "policy": (r"policy|cancellation|no.?show|late|bring|documents?|prepare",
               "Please arrive 10 minutes early. Cancel or reschedule at least 4 hours before "
               "your slot. Bring a photo ID and any earlier reports."),
}


def match_topic(text):
    """Return the first clinic topic mentioned in already-lowercased text, or None."""
    for name, (pattern, _) in TOPICS.items():
        if re.search(rf"\b({pattern})\b", text):
            return name
    return None


def answer(topic):
    return TOPICS[topic][1]
