import streamlit as st
from logic import WarrantyRepairAssistant

st.set_page_config(page_title="Warranty & Repair Assistant", page_icon="🛠️")
st.title("🛠️ Warranty and Repair Assistant")
st.caption("Group 161 | Demo uses synthetic data and simulated bookings only.")

if "assistant" not in st.session_state:
    st.session_state.assistant = WarrantyRepairAssistant()
if "messages" not in st.session_state:
    st.session_state.messages = [
        {"role": "assistant", "content": "Hi! I can check a product's warranty and help arrange a simulated repair pickup. Try serial number LAP1001."}
    ]

for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.write(message["content"])

user_text = st.chat_input("Tell me what you need...")
if user_text:
    st.session_state.messages.append({"role": "user", "content": user_text})
    reply = st.session_state.assistant.handle(user_text)
    st.session_state.messages.append({"role": "assistant", "content": reply})
    st.rerun()

with st.sidebar:
    st.subheader("Demo data")
    st.write("Known serial numbers: LAP1001, LAP1002, MOB2001")
    st.write("Try: “Check LAP1001”, “I want a repair”, “December 12”, “yes”")
    if st.button("Start new conversation"):
        st.session_state.assistant = WarrantyRepairAssistant()
        st.session_state.messages = [
            {"role": "assistant", "content": "New conversation started. What can I help you with?"}
        ]
        st.rerun()
