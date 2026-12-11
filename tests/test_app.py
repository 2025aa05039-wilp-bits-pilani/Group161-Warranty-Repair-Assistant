"""Exercise the actual portal using Streamlit's supported app-test API."""

from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest
from streamlit.testing.v1 import AppTest

from repairdesk.services import ServiceError


APP = Path(__file__).resolve().parents[1] / "app.py"


@pytest.fixture(autouse=True)
def isolated_portal(tmp_path, monkeypatch):
    monkeypatch.setenv("WARRANTY_DB_PATH", str(tmp_path / "repairs.sqlite3"))
    monkeypatch.setattr("repairdesk.storage.current_date", lambda: date(2026, 12, 11))


def send(app, *messages):
    for message in messages:
        app.chat_input[0].set_value(message).run()
        assert not app.exception


def test_app_starts_and_completes_a_corrected_booking():
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert not app.exception
    assert len(app.chat_input) == 1
    send(app, "Book LAP1001 tomorrow", "first one", "make it Sunday instead", "second one", "yes")
    booking = app.session_state["assistant"].state["last_booking"]["booking"]
    assert booking["slot_id"] == "SLOT202612132"
    assert any(booking["reference"] in item.value for item in app.markdown)
    assert not any("Assignment demo:" in item.value for item in app.markdown)


def test_app_new_conversation_preserves_saved_pickup_and_capacity():
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    send(app, "Book LAP1001 tomorrow", "first one", "yes")
    record = app.session_state["assistant"].state["last_booking"]["booking"]
    app.button(key="reset_conversation").click().run()
    assert not app.exception
    assistant = app.session_state["assistant"]
    assert assistant.state["last_booking"] is None
    assert assistant.slots[0]["available"] == 1
    assert assistant.service.lookup_booking(record["reference"]) == record
    fresh = AppTest.from_file(str(APP), default_timeout=15).run()
    send(fresh, f"Track {record['reference']}")
    assert any(record["reference"] in item.value for item in fresh.markdown)


def test_app_tracking_form_reads_persistent_record():
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    send(app, "Book LAP1001 tomorrow", "second one", "yes")
    record = app.session_state["assistant"].state["last_booking"]["booking"]
    fresh = AppTest.from_file(str(APP), default_timeout=15).run()
    fresh.text_input[0].set_value(record["reference"].lower())
    next(button for button in fresh.button if button.label == "Find pickup").click().run()
    assert not fresh.exception
    assert any("Confirmed pickup" in item.value for item in fresh.success)
    assert any(record["reference"] in item.value for item in fresh.markdown)


def test_app_reports_data_startup_error_without_traceback():
    with patch("repairdesk.services.load_json", side_effect=ServiceError("Sample data missing")):
        app = AppTest.from_file(str(APP), default_timeout=15).run()
    assert not app.exception
    assert len(app.error) == 1
    assert "could not start" in app.error[0].value


def test_calendar_review_returns_to_chat_and_requires_confirmation():
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    send(app, "Check LAP1001")
    app.session_state["workspace"] = "Pickup calendar"
    app.run()
    app.selectbox(key="pickup_date").select("2026-12-13").run()
    app.radio(key="pickup_window").set_value("SLOT202612132").run()
    app.button(key="review_pickup").click().run()
    assert not app.exception
    assert app.session_state["workspace"] == "Repair assistant"
    assistant = app.session_state["assistant"]
    assert assistant.state["awaiting_confirmation"]
    assert assistant.state["last_booking"] is None
    app.button(key="confirm_pickup").click().run()
    assert not app.exception
    assert assistant.state["last_booking"]["booking"]["slot_id"] == "SLOT202612132"
    assert not assistant.state["awaiting_confirmation"]


def test_calendar_cannot_skip_product_validation():
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    app.button(key="review_pickup").click().run()
    assistant = app.session_state["assistant"]
    assert not app.exception
    assert assistant.state["serial"] is None
    assert not assistant.state["awaiting_confirmation"]
    assert assistant.state["last_booking"] is None
    send(app, "LAP9999", "yes")
    assert assistant.state["last_booking"] is None
    assert assistant.available_slots()[0]["available"] == 2


def test_decline_button_does_not_consume_capacity():
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    send(app, "Book LAP1001 tomorrow", "first one")
    app.button(key="decline_pickup").click().run()
    assistant = app.session_state["assistant"]
    assert not app.exception
    assert not assistant.state["awaiting_confirmation"]
    assert assistant.state["last_booking"] is None
    assert assistant.available_slots()[0]["available"] == 2


def test_tracking_result_survives_rerun_and_failed_lookup_clears_it():
    app = AppTest.from_file(str(APP), default_timeout=15).run()
    send(app, "Book LAP1001 tomorrow", "first one", "yes")
    record = app.session_state["assistant"].state["last_booking"]["booking"]
    app.text_input[0].set_value(record["reference"])
    next(button for button in app.button if button.label == "Find pickup").click().run()
    app.run()
    assert not app.exception
    assert app.session_state["tracking_result"]["record"] == record
    assert any(item.label == "Download pickup confirmation" for item in app.get("download_button"))
    app.text_input[0].set_value("REP-000000000000")
    next(button for button in app.button if button.label == "Find pickup").click().run()
    assert app.session_state["tracking_result"]["record"] is None
    assert not app.success
