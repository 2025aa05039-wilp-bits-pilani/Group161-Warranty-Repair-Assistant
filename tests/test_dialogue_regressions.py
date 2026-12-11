"""Regression coverage for dialogue state, validation and booking outcomes.

The frozen clock keeps fixture dates reproducible. Assertions inspect responses,
confirmation state and backend records rather than accepting a success message.
"""

from copy import deepcopy
from datetime import date
from functools import wraps
from unittest.mock import patch

from repairdesk.dialogue import WarrantyRepairAssistant


class FrozenDate(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 11)


def fixed_day(function):
    @wraps(function)
    def run():
        with patch("repairdesk.dialogue.date", FrozenDate):
            return function()
    return run


def booking_records(bot):
    return [record for slot in bot.slots for record in slot.get("bookings", [])]


def prepare_confirmation(bot, slot="SLOT1"):
    bot.handle("I want a repair")
    bot.handle("LAP1001")
    bot.handle(slot)


@fixed_day
def test_successful_booking_has_verifiable_record_after_confirmation():
    bot = WarrantyRepairAssistant()
    capacity = bot.slots[0]["available"]
    prepare_confirmation(bot)
    assert booking_records(bot) == [], "No write is allowed before confirmation."
    assert bot.slots[0]["available"] == capacity
    reply = bot.handle("yes")
    records = booking_records(bot)
    assert len(records) == 1
    assert records[0]["serial"] == "LAP1001"
    assert records[0]["slot_id"] == "SLOT1"
    assert records[0]["reference"] in reply
    assert bot.slots[0]["available"] == capacity - 1


@fixed_day
def test_declining_confirmation_preserves_capacity():
    bot = WarrantyRepairAssistant()
    capacity = bot.slots[0]["available"]
    prepare_confirmation(bot)
    bot.handle("no")
    assert booking_records(bot) == []
    assert bot.slots[0]["available"] == capacity
    assert bot.state["awaiting_confirmation"] is False


@fixed_day
def test_full_slot_does_not_enter_confirmation():
    bot = WarrantyRepairAssistant()
    bot.handle("LAP1001")
    bot.handle("SLOT3")
    assert bot.state["awaiting_confirmation"] is False
    assert booking_records(bot) == []


@fixed_day
def test_capacity_is_rechecked_at_confirmation():
    bot = WarrantyRepairAssistant()
    prepare_confirmation(bot)
    bot.slots[0]["available"] = 0  # Simulate the last place being taken.
    bot.handle("yes")
    assert booking_records(bot) == []
    assert bot.state["last_booking"] is None
    assert bot.slots[0]["available"] == 0


@fixed_day
def test_empty_message_does_not_change_state():
    bot = WarrantyRepairAssistant()
    before = deepcopy(bot.state)
    reply = bot.handle("   ")
    assert isinstance(reply, str) and reply
    assert bot.state == before


@fixed_day
def test_booking_without_product_is_blocked():
    bot = WarrantyRepairAssistant()
    bot.handle("SLOT1")
    bot.handle("yes")
    assert booking_records(bot) == [], "A booking was written with no product."


@fixed_day
def test_unknown_product_cannot_be_booked():
    bot = WarrantyRepairAssistant()
    for message in ["LAP9999", "repair pickup", "SLOT1", "yes"]:
        bot.handle(message)
    assert booking_records(bot) == [], "A failed lookup must not enable booking."


@fixed_day
def test_invalid_purchase_record_cannot_be_booked():
    bot = WarrantyRepairAssistant()
    bot.products["LAP1001"]["purchase_date"] = "2026-02-30"
    for message in ["LAP1001", "repair pickup", "SLOT1", "yes"]:
        bot.handle(message)
    assert booking_records(bot) == [], "An invalid purchase record enabled booking."


@fixed_day
def test_slot_correction_updates_pending_booking():
    bot = WarrantyRepairAssistant()
    prepare_confirmation(bot)
    bot.handle("SLOT2")
    assert bot.state["selected_slot"]["id"] == "SLOT2", "Correction was ignored."
    assert bot.state["awaiting_confirmation"] is True
    assert booking_records(bot) == [], "A correction still needs confirmation."
    bot.handle("yes")
    assert booking_records(bot)[0]["slot_id"] == "SLOT2"
    assert bot.slots[0]["available"] == 2, "The old slot must remain untouched."


@fixed_day
def test_product_correction_rechecks_warranty_before_booking():
    bot = WarrantyRepairAssistant()
    prepare_confirmation(bot)
    reply = bot.handle("Actually use MOB2001")
    assert bot.state["serial"] == "MOB2001", "Product correction was ignored."
    assert bot.state["warranty_active"] is True
    assert booking_records(bot) == []
    assert "MOB2001" in reply or "Sample Mobile A" in reply
    # Either re-confirm the revised summary or ask for a new slot.
    if not bot.state["awaiting_confirmation"]:
        bot.handle("SLOT1")
    bot.handle("yes")
    assert booking_records(bot)[0]["serial"] == "MOB2001"


@fixed_day
def test_multiple_details_are_extracted_from_one_message():
    bot = WarrantyRepairAssistant()
    bot.handle("Book a repair for LAP1001 on 2026-12-13")
    assert bot.state["serial"] == "LAP1001"
    assert bot.state["selected_slot"] is not None, "The supplied date was discarded."
    assert bot.state["selected_slot"]["id"] == "SLOT2"
    assert bot.state["awaiting_confirmation"] is True
    assert booking_records(bot) == []


@fixed_day
def test_iso_date_can_select_a_slot_after_offer():
    bot = WarrantyRepairAssistant()
    bot.handle("LAP1001")
    bot.handle("repair pickup")
    bot.handle("2026-12-13")
    assert bot.state["selected_slot"] is not None, "The displayed date was not routed."
    assert bot.state["selected_slot"]["id"] == "SLOT2"


@fixed_day
def test_weekday_correction_uses_conversation_context():
    bot = WarrantyRepairAssistant()
    prepare_confirmation(bot)
    bot.handle("make it Sunday instead")
    assert bot.state["selected_slot"]["id"] == "SLOT2", "Sunday correction was ignored."
    assert bot.state["awaiting_confirmation"] is True
    assert booking_records(bot) == []


@fixed_day
def test_booking_references_are_unique():
    bot = WarrantyRepairAssistant()
    bot.handle("LAP1001")
    for slot in ["SLOT1", "SLOT1", "SLOT2"]:
        bot.handle(slot)
        bot.handle("yes")
    records = booking_records(bot)
    assert len(records) == 3
    references = [record["reference"] for record in records]
    assert len(set(references)) == len(references), f"Duplicate references: {references}"


@fixed_day
def test_future_purchase_date_is_not_active_coverage():
    bot = WarrantyRepairAssistant()
    bot.products["LAP1001"]["purchase_date"] = "2027-01-01"
    result = bot.check_warranty("LAP1001", today=date(2026, 12, 11))
    assert result.get("active") is not True, "A future purchase was marked active."


@fixed_day
def test_past_pickup_dates_are_not_available():
    bot = WarrantyRepairAssistant()
    for slot in bot.slots:
        slot["date"] = "2020-01-01"
    assert bot.available_slots() == [], "Past pickup dates must not be offered."


@fixed_day
def test_ambiguous_products_require_clarification():
    bot = WarrantyRepairAssistant()
    bot.handle("Check LAP1001 or MOB2001")
    assert bot.state["serial"] is None, "The first of two ambiguous products was assumed."
    assert booking_records(bot) == []


@fixed_day
def test_missing_purchase_field_returns_error_without_crashing():
    bot = WarrantyRepairAssistant()
    del bot.products["LAP1001"]["purchase_date"]
    reply = bot.handle("LAP1001")
    assert isinstance(reply, str) and reply
    assert booking_records(bot) == []


@fixed_day
def test_mock_booking_service_failure_does_not_crash_or_claim_success():
    bot = WarrantyRepairAssistant()
    prepare_confirmation(bot)
    with patch.object(bot, "book_slot", side_effect=OSError("Mock service unavailable")):
        reply = bot.handle("yes")
    assert isinstance(reply, str) and reply
    assert "is booked" not in reply.lower()
    assert bot.state["last_booking"] is None
    assert booking_records(bot) == []
