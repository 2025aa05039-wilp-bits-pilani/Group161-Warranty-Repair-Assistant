"""RepairDesk service portal. All pickup actions use a local sandbox backend."""

import json
import re
from datetime import date

import streamlit as st

from .dialogue import WarrantyRepairAssistant
from .paths import ASSETS_DIR
from .services import ServiceError
from .storage import LocalRepairService, current_date


CHAT = "Repair assistant"
GREETING = (
    "Welcome to RepairDesk. Share your product serial number to check coverage, "
    "or tell me when you would like a repair pickup. I’ll show the details for "
    "your approval before saving a request."
)


def queue_message(text):
    """Route every UI action through the same validated dialogue boundary."""
    st.session_state.pending_message = text
    st.session_state.workspace = CHAT


def new_conversation():
    for key in ("assistant", "reference_date", "messages", "pending_message"):
        st.session_state.pop(key, None)
    st.session_state.workspace = CHAT


def get_assistant(today):
    if "assistant" not in st.session_state or st.session_state.get("reference_date") != today:
        service = LocalRepairService(today=today)
        st.session_state.assistant = WarrantyRepairAssistant(today=today, service=service)
        st.session_state.reference_date = today
        st.session_state.messages = [{"role": "assistant", "content": GREETING}]
    return st.session_state.assistant


def submit_message(assistant, text):
    st.session_state.messages.append({"role": "user", "content": text})
    st.session_state.messages.append({"role": "assistant", "content": assistant.handle(text)})


def render_sidebar(assistant, today):
    with st.sidebar:
        st.markdown('<div class="brand">Repair<span>Desk</span></div>', unsafe_allow_html=True)
        st.caption("WARRANTY & REPAIR")
        st.divider()
        st.markdown("**Your service, in one place**")
        st.markdown(
            '<div class="steps">01 &nbsp; Check your warranty<br>'
            '02 &nbsp; Choose a pickup window<br>03 &nbsp; Review and confirm</div>',
            unsafe_allow_html=True,
        )
        st.divider()
        st.button("＋ New conversation", key="reset_conversation", on_click=new_conversation, width="stretch")
        st.caption("Your saved pickups stay available by reference.")
        with st.expander("Product catalogue"):
            for serial, product in assistant.products.items():
                warranty = assistant.check_warranty(serial)
                st.write(f"**{serial}** — {product.get('product', 'Product')}")
                st.caption(warranty.get("coverage", "Coverage unavailable"))
            st.caption("Synthetic product records for this sandbox service.")
        st.caption(f"{today:%A, %d %B %Y} · IST")
        booking = assistant.state["last_booking"]
        if booking:
            record = booking["booking"]
            st.divider()
            st.markdown("**Latest confirmed pickup**")
            st.code(record["reference"], language=None)
            st.write(f"{record['date']} · {record['time']}")
            st.caption(record["product"])
        st.download_button(
            "Download conversation", key="download_conversation",
            data=json.dumps({
                "reference_date": today.isoformat(), "timezone": "Asia/Kolkata",
                "messages": st.session_state.messages,
                "last_booking": booking["booking"] if booking else None,
            }, indent=2),
            file_name="repairdesk-conversation.json", mime="application/json", width="stretch",
        )


def render_chat(assistant):
    st.caption("Share a serial number and preferred day. Review every pickup before confirming.")
    if len(st.session_state.messages) == 1:
        left, right = st.columns(2)
        left.button("Check LAP1001 warranty", key="quick_warranty", width="stretch",
                    on_click=queue_message, args=("Check the warranty for LAP1001",))
        right.button("Arrange a repair pickup", key="quick_repair", width="stretch",
                     on_click=queue_message, args=("I need a repair pickup",))
    for message in st.session_state.messages:
        with st.chat_message(message["role"]):
            st.write(message["content"])
    if assistant.state["awaiting_confirmation"]:
        confirm, decline = st.columns(2)
        confirm.button("Confirm pickup", key="confirm_pickup", type="primary", width="stretch",
                       on_click=queue_message, args=("yes",))
        decline.button("Decline this pickup", key="decline_pickup", width="stretch",
                       on_click=queue_message, args=("no",))
    return st.chat_input("e.g. Book a pickup for LAP1001 tomorrow")


def render_calendar(assistant, slots):
    st.subheader("Find a time that works")
    st.caption("Choose from the next seven days. Places are checked again when you confirm.")
    if not slots:
        st.info("All pickup windows are currently full. Please check again later.")
        return
    dates = sorted({slot["date"] for slot in slots})
    selected_date = st.selectbox(
        "Pickup date", dates, key="pickup_date",
        format_func=lambda value: date.fromisoformat(value).strftime("%A, %d %B"),
    )
    matching = {slot["id"]: slot for slot in slots if slot["date"] == selected_date}
    selected_id = st.radio(
        "Pickup window", list(matching), key="pickup_window", horizontal=True,
        format_func=lambda value: f"{matching[value]['time']} · {matching[value]['available']} {'place' if matching[value]['available'] == 1 else 'places'} left",
    )
    serial = assistant.state["serial"]
    request = f"Book repair for {serial or ''} {selected_id}".strip()
    st.button("Review this pickup", key="review_pickup", type="primary",
              on_click=queue_message, args=(request,))
    st.caption("This opens the assistant to check your product and review the request. Choosing a time does not reserve a place.")
    with st.expander("View all available windows"):
        st.dataframe([
            {"Date": slot["date"], "Pickup window": slot["time"], "Places left": slot["available"]}
            for slot in slots
        ], hide_index=True, width="stretch")


def render_tracking(assistant):
    st.subheader("Your pickup, at a glance")
    st.caption("Use the reference from your confirmation to view a saved pickup.")
    with st.form("track_booking"):
        reference = st.text_input("Booking reference", placeholder="REP-XXXXXXXXXXXX")
        find = st.form_submit_button("Find pickup", type="primary")
    if find:
        reference = reference.strip().upper()
        st.session_state.tracking_result = None
        if not re.fullmatch(r"REP-[0-9A-F]{12}", reference):
            st.warning("Use the full reference from your confirmation, starting with REP-.")
        else:
            try:
                st.session_state.tracking_result = {
                    "reference": reference, "record": assistant.service.lookup_booking(reference),
                }
            except ServiceError as exc:
                st.error(str(exc))
    result = st.session_state.get("tracking_result")
    if not result:
        return
    record = result["record"]
    if record is None:
        st.warning("No pickup found. Check the complete reference and try again.")
        return
    with st.container(border=True):
        st.success("Confirmed pickup · sandbox service")
        st.write(f"**{record['reference']}**")
        st.write(f"{record['product']} ({record['serial']})")
        st.write(f"**{record['date']}** · {record['time']}")
        st.write(record["coverage"])
        st.download_button(
            "Download pickup confirmation", data=json.dumps(record, indent=2),
            file_name=f"{record['reference']}.json", mime="application/json", key="download_pickup",
        )


def main():
    st.set_page_config(
        page_title="RepairDesk | Warranty & Repair", page_icon="🛠",
        layout="wide", initial_sidebar_state="expanded",
    )
    st.markdown(f"<style>{(ASSETS_DIR / 'portal.css').read_text(encoding='utf-8')}</style>", unsafe_allow_html=True)
    today = current_date()
    try:
        assistant = get_assistant(today)
        pending_message = st.session_state.pop("pending_message", None)
        if pending_message:
            submit_message(assistant, pending_message)
        slots = assistant.available_slots()
    except ServiceError as exc:
        st.error(f"The service could not start: {exc}")
        st.stop()
    render_sidebar(assistant, today)
    st.markdown(
        '<div class="eyebrow">RepairDesk service portal</div>'
        '<h1 class="hero-title">Warranty checks. Repair pickups.</h1>'
        '<p class="hero-copy">Check coverage, choose a pickup window, '
        'and keep track of your repair request.</p>', unsafe_allow_html=True,
    )
    first, second, third = st.columns(3)
    first.metric("Pickup windows", str(len(slots)))
    second.metric("Next pickup", f"{date.fromisoformat(slots[0]['date']):%d %b}" if slots else "Fully booked")
    third.metric("Request tracking", "By reference")
    chat, calendar, tracking = st.tabs(
        [CHAT, "Pickup calendar", "Track a pickup"], key="workspace", on_change="rerun",
    )
    with chat:
        user_text = render_chat(assistant)
    with calendar:
        render_calendar(assistant, slots)
    with tracking:
        render_tracking(assistant)
    if user_text:
        submit_message(assistant, user_text)
        st.rerun()
    st.markdown(
        '<div class="service-note">Sandbox environment. Product records are synthetic '
        'and pickups are simulated. No courier is dispatched and no payment is collected.</div>',
        unsafe_allow_html=True,
    )


if __name__ == "__main__":
    main()
