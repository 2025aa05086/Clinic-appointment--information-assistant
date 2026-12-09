"""Scripted conversations shared by the tests and the transcript generator."""
SCENARIOS = {
    "UC1 Directory query": (["When is the skin doctor available?", "And the fee?"], "INR 600"),
    "UC2 Booking with missing details": (
        ["I need an appointment", "skin", "Wednesday", "10 am", "Ravi", "yes"], "booking ID is A101"),
    "UC3 Correction": (
        ["Book dermatology on Wednesday at 11 am", "my name is Anu",
         "Actually, make it Friday", "yes"], "booking ID is A101"),
    "UC4 Slot unavailable": (
        ["Book cardiology on Tuesday at 2 pm", "11 am", "Kiran", "yes"], "booking ID is A101"),
    "UC5 Reschedule then cancel": (
        ["Book pediatrics tomorrow at 10 am", "my name is Tara", "yes",
         "Reschedule A101", "Thursday", "4 pm", "yes", "Cancel booking A101", "yes"],
        "A101 is cancelled"),
    "UC6 View appointment details": (
        ["Book dermatology on Wednesday at 10 am", "my name is Ravi", "yes",
         "show my appointments", "Ravi", "show details of booking A101"],
        "A101: Dr. Asha Rao (dermatology), Wed 09 Dec 2026 at 10:00, patient Ravi"),
    "UC7 Time preference range": (
        ["Book orthopedics on Wednesday after 2 pm", "4 pm", "Ravi", "yes"],
        "booking ID is A101"),
    "UC8 Clinic info and fees": (
        ["What are the fees for each department?", "Where is the clinic?"], "Garden Road"),
    "UC9 Filtered view": (
        ["Book dermatology on Wednesday at 10 am", "my name is Ravi", "yes",
         "Book orthopedics on Saturday at 4 pm", "my name is Ravi", "yes",
         "show only confirmed bookings this weekend in the name of ravi"],
        "Sat 12 Dec 2026 at 16:00"),
    "NEG1 Past date": (["Book dermatology yesterday"], "not a future date"),
    "NEG2 Unknown booking ID": (["Cancel booking A999"], "no active booking"),
    "NEG3 Invalid date": (["Book dermatology on 31 Feb"], "does not exist"),
    "NEG4 Emergency": (["I have chest pain"], "emergency"),
}