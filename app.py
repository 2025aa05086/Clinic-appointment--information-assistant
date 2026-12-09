"""Streamlit chat interface. Run: streamlit run app.py"""
import streamlit as st

from clinic.db import ClinicDB
from clinic.dialogue import DialogueManager
from clinic.llm_nlu import OllamaNLU, from_env
from clinic.turnlog import log_turn

st.title("Clinic Appointment Assistant")
st.caption("Demo with synthetic data. Not medical advice. Emergencies: call 112.")

if "bot" not in st.session_state:
    st.session_state.bot = DialogueManager(ClinicDB("clinic.db"), llm=from_env())
    st.session_state.history = []

def new_chat():
    """Clear the conversation and any half-finished request. Saved bookings are kept."""
    st.session_state.history = []
    st.session_state.bot.reset()
    st.session_state.bot.last_nlu = "rules"


if text := st.chat_input("Type your message"):
    try:
        reply = st.session_state.bot.handle(text)
    except Exception:  # keep the chat alive; the traceback goes to the console
        import logging
        logging.exception("request failed")
        st.session_state.bot.reset()
        reply = "Something went wrong. Please start your request again."
    log_turn(text, reply, st.session_state.bot.intent, st.session_state.bot.slots)
    st.session_state.history += [("user", text), ("assistant", reply)]

for role, message in st.session_state.history:
    st.chat_message(role).text(message)

with st.sidebar:
    st.button("New chat", on_click=new_chat, icon=":material/add_comment:", use_container_width=True)
    st.subheader("Language understanding")
    use_llm = st.toggle("Hybrid: add Ollama LLM (needs Ollama running)", value=st.session_state.bot.llm is not None)
    if use_llm and st.session_state.bot.llm is None:
        st.session_state.bot.llm = OllamaNLU()
    elif not use_llm:
        st.session_state.bot.llm = None
    if st.session_state.bot.llm:
        st.caption(st.session_state.bot.llm.status()[1])
    st.caption(f"Last turn used: {st.session_state.bot.last_nlu}")
    st.subheader("Dialogue state")
    bot = st.session_state.bot
    st.json({"intent": bot.intent, "slots": bot.slots, "confirming": bot.confirming})
