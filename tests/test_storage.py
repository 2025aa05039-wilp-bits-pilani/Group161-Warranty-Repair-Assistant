"""Durability, rolling dates and shared-capacity invariants for the local store."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta

import pytest

from repairdesk.dialogue import WarrantyRepairAssistant
from repairdesk.services import ServiceError
from repairdesk.storage import LocalRepairService


TODAY = date(2026, 12, 11)


def test_booking_survives_new_service_and_keeps_capacity(tmp_path):
    path = tmp_path / "bookings.sqlite3"
    original = LocalRepairService(path, TODAY)
    result = original.create_booking("LAP1001", "SLOT202612121", TODAY, confirmed=True)
    restarted = LocalRepairService(path, TODAY)
    assert restarted.lookup_booking(result["reference"]) == result["booking"]
    assert restarted.available_slots(TODAY)[0]["available"] == 1
    assert restarted.lookup_booking("REP-NOTFOUND") is None


def test_calendar_rolls_across_year_without_restoring_used_capacity(tmp_path):
    day = date(2026, 12, 30)
    service = LocalRepairService(tmp_path / "bookings.sqlite3", day)
    result = service.create_booking("LAP1001", "SLOT202701011", day, confirmed=True)
    slots = service.available_slots(day + timedelta(days=1))
    assert len(slots) == 14
    assert slots[0]["date"] == "2027-01-01"
    assert slots[0]["available"] == 1
    assert slots[-1]["date"] == "2027-01-07"
    assert service.lookup_booking(result["reference"])["date"] == "2027-01-01"


@pytest.mark.parametrize("serial,confirmed", [("LAP1001", False), ("XYZ9999", True)])
def test_invalid_or_unconfirmed_action_cannot_write(tmp_path, serial, confirmed):
    service = LocalRepairService(tmp_path / "bookings.sqlite3", TODAY)
    result = service.create_booking(serial, "SLOT202612122", TODAY, confirmed=confirmed)
    assert not result["success"]
    assert service.available_slots(TODAY)[1]["available"] == 1


def test_two_concurrent_sessions_cannot_overbook_last_place(tmp_path):
    path = tmp_path / "bookings.sqlite3"
    services = [LocalRepairService(path, TODAY), LocalRepairService(path, TODAY)]
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda service: service.create_booking("LAP1001", "SLOT202612122", TODAY, confirmed=True), services))
    assert sum(result["success"] for result in results) == 1
    assert "SLOT202612122" not in [slot["id"] for slot in services[0].available_slots(TODAY)]
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 1


def test_pending_summary_cannot_confirm_a_slot_filled_by_another_session(tmp_path):
    path = tmp_path / "bookings.sqlite3"
    first = LocalRepairService(path, TODAY)
    assistant = WarrantyRepairAssistant(today=TODAY, service=first)
    assistant.handle("Book LAP1001 SLOT202612122")
    second = LocalRepairService(path, TODAY)
    second.create_booking("MOB2001", "SLOT202612122", TODAY, confirmed=True)
    reply = assistant.handle("yes")
    assert "no longer available" in reply
    assert assistant.state["last_booking"] is None
    assert not assistant.state["awaiting_confirmation"]


def test_failed_insert_rolls_back_without_consuming_capacity(tmp_path):
    path = tmp_path / "bookings.sqlite3"
    service = LocalRepairService(path, TODAY)
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TRIGGER write_failure BEFORE INSERT ON bookings BEGIN SELECT RAISE(ABORT, 'injected failure'); END")
    with pytest.raises(ServiceError):
        service.create_booking("LAP1001", "SLOT202612122", TODAY, confirmed=True)
    assert service.available_slots(TODAY)[1]["available"] == 1
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0] == 0


def test_unwritable_store_produces_controlled_startup_error(tmp_path):
    path = tmp_path / "not-a-folder"
    path.write_text("file")
    with pytest.raises(ServiceError, match="Cannot open"):
        LocalRepairService(path / "bookings.sqlite3", TODAY)
