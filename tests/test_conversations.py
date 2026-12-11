"""Policy boundaries, natural-language inputs and state-dependent behavior."""

from copy import deepcopy
from datetime import date
from unittest.mock import patch

import pytest

from repairdesk.dialogue import WarrantyRepairAssistant
from repairdesk.nlu import parse_message
from repairdesk.services import ServiceError


TODAY = date(2026, 12, 11)


@pytest.fixture
def bot():
    return WarrantyRepairAssistant(today=TODAY)


@pytest.mark.parametrize("message", ["2026-12-13", "December 13", "13 December", "Dec 13, 2026", "Sunday", "next Sunday"])
def test_supported_date_forms_select_the_same_day(bot, message):
    bot.handle("I want repair for LAP1001")
    bot.handle(message)
    assert bot.state["selected_slot"]["id"] == "SLOT2"
    assert bot.state["last_booking"] is None


def test_date_text_does_not_create_an_extra_serial():
    parsed = parse_message("Book repair for LAP1001 on 2026-12-13", TODAY)
    assert parsed.serials == ["LAP1001"]
    assert parsed.pickup_date == date(2026, 12, 13)


def test_purchase_and_pickup_dates_are_extracted_separately(bot):
    bot.handle("Book repair for LAP1001 purchased on April 10, 2026, pickup December 13")
    assert bot.state["purchase_date"] == "2026-04-10"
    assert bot.state["selected_slot"]["id"] == "SLOT2"
    assert bot.state["awaiting_confirmation"]


def test_warranty_expiry_is_inclusive(bot):
    assert bot.check_warranty("LAP1001", today=date(2027, 4, 10))["active"] is True
    assert bot.check_warranty("LAP1001", today=date(2027, 4, 11))["active"] is False


def test_leap_day_anniversary_clamps_to_month_end(bot):
    bot.products["LAP1001"]["purchase_date"] = "2024-02-29"
    result = bot.check_warranty("LAP1001", today=date(2025, 2, 28))
    assert result["warranty_end"] == "2025-02-28"
    assert result["active"] is True


@pytest.mark.parametrize("duration", [0, -1, "12", None, True, 121])
def test_invalid_warranty_duration_blocks_booking(bot, duration):
    bot.products["LAP1001"]["warranty_months"] = duration
    for message in ["LAP1001", "SLOT1", "yes"]:
        bot.handle(message)
    assert bot.state["last_booking"] is None
    assert bot.slots[0]["available"] == 2


def test_expired_warranty_paid_assessment_is_explicit(bot):
    reply = bot.handle("Book repair for LAP1002 on December 12")
    assert "paid assessment" in reply.lower()
    assert "no payment" in reply.lower()
    assert bot.state["last_booking"] is None
    reply = bot.handle("yes")
    assert "paid assessment" in reply.lower()
    assert bot.state["last_booking"]["booking"]["serial"] == "LAP1002"


def test_policy_can_disable_out_of_warranty_pickup(bot):
    bot.policy["allow_out_of_warranty_pickup"] = False
    for message in ["LAP1002", "SLOT1", "yes"]:
        bot.handle(message)
    assert bot.state["last_booking"] is None


def test_invalid_purchase_correction_clears_old_confirmation(bot):
    bot.handle("Book repair for LAP1001 on December 12")
    bot.handle("Actually I bought it on 2026-02-30")
    bot.handle("yes")
    assert bot.state["last_booking"] is None
    assert not bot.state["warranty_checked"]
    bot.handle("I bought it on 2026-04-10")
    assert bot.state["warranty_checked"]
    assert bot.state["last_booking"] is None


def test_purchase_mismatch_does_not_rewrite_sample_database(bot):
    bot.handle("LAP1001")
    reply = bot.handle("Actually purchased on 2026-04-11")
    assert "does not match" in reply
    assert bot.products["LAP1001"]["purchase_date"] == "2026-04-10"
    bot.handle("SLOT1")
    bot.handle("yes")
    assert bot.state["last_booking"] is None


def test_invalid_pickup_correction_cannot_confirm_the_old_slot(bot):
    bot.handle("Book repair for LAP1001 on December 12")
    bot.handle("Make it December 99 instead")
    bot.handle("yes")
    assert bot.state["last_booking"] is None
    assert bot.slots[0]["available"] == 2


def test_product_change_rechecks_coverage_and_requires_confirmation(bot):
    bot.handle("Book repair for LAP1001 on December 12")
    reply = bot.handle("Actually use LAP1002")
    assert "paid assessment" in reply.lower()
    assert bot.state["last_booking"] is None
    bot.handle("yes")
    assert bot.state["last_booking"]["booking"]["serial"] == "LAP1002"


def test_ambiguous_products_can_be_resolved_with_second_one(bot):
    bot.handle("Check LAP1001 or MOB2001")
    reply = bot.handle("second one")
    assert bot.state["serial"] == "MOB2001"
    assert "MOB2001" in reply


def test_multiple_slots_on_one_date_require_a_choice(bot):
    bot.slots.append({"id": "SLOT4", "date": "2026-12-13", "time": "10:00 AM-12:00 PM", "available": 1})
    reply = bot.handle("Book repair for LAP1001 on December 13")
    assert "More than one" in reply
    assert not bot.state["awaiting_confirmation"]
    bot.handle("second one")
    assert bot.state["selected_slot"]["id"] == "SLOT4"


def test_multiple_pickup_dates_are_not_silently_resolved(bot):
    reply = bot.handle("Book LAP1001 on December 12 or December 13")
    assert "more than one pickup date" in reply
    assert not bot.state["awaiting_confirmation"]


def test_slot_id_and_date_must_agree(bot):
    bot.handle("Book LAP1001 SLOT1 on December 13")
    assert not bot.state["awaiting_confirmation"]
    assert bot.state["last_booking"] is None


def test_later_confirmation_does_not_reuse_a_completed_booking(bot):
    bot.handle("Book LAP1001 on December 12")
    bot.handle("yes")
    reference = bot.state["last_booking"]["reference"]
    bot.handle("yes")
    assert bot.state["last_booking"]["reference"] == reference
    assert bot.slots[0]["available"] == 1


def test_direct_booking_method_requires_pending_confirmation(bot):
    bot.handle("LAP1001")
    assert bot.book_slot("SLOT1")["success"] is False
    assert bot.slots[0]["available"] == 2


def test_underlying_mock_service_requires_explicit_confirmation(bot):
    result = bot.service.create_booking("LAP1001", "SLOT1", TODAY)
    assert result["success"] is False
    assert bot.slots[0]["available"] == 2


def test_changed_backend_details_require_another_confirmation(bot):
    bot.handle("Book LAP1001 on December 12")
    bot.slots[0]["time"] = "03:00 PM-04:00 PM"
    reply = bot.handle("yes")
    assert "changed" in reply
    assert bot.state["last_booking"] is None


def test_booking_reference_is_lookupable_and_records_are_snapshots(bot):
    bot.handle("Book LAP1001 on December 12")
    bot.handle("yes")
    booking = deepcopy(bot.state["last_booking"]["booking"])
    bot.slots[0]["time"] = "Changed schedule"
    record = bot.service.lookup_booking(booking["reference"])
    assert record == booking
    assert booking["reference"] in bot.handle("show my last booking")


def test_unknown_booking_reference_is_not_invented(bot):
    reply = bot.handle("REP-000000000000")
    assert "couldn't find" in reply
    assert bot.state["last_booking"] is None


def test_lookup_service_failure_has_a_retry_response(bot):
    with patch.object(bot.service, "check_warranty", side_effect=ServiceError("Unavailable")):
        reply = bot.handle("LAP1001")
    assert "unavailable" in reply
    assert bot.state["last_booking"] is None


def test_missing_data_file_has_a_controlled_startup_error(tmp_path):
    with pytest.raises(ServiceError, match="Cannot load products.json"):
        WarrantyRepairAssistant(today=TODAY, data_dir=tmp_path)


def test_out_of_scope_request_creates_no_booking(bot):
    assert "outside" in bot.handle("Book a hotel")
    assert bot.state["last_booking"] is None


def test_confirmed_booking_is_not_claimed_cancelled_by_no(bot):
    bot.handle("Book LAP1001 on December 12")
    bot.handle("yes")
    reply = bot.handle("cancel booking")
    assert "unchanged" in reply
    assert bot.state["last_booking"] is not None


def test_invalid_date_keeps_valid_serial_from_the_same_turn(bot):
    bot.handle("Book repair for LAP1001 on 2026-02-30")
    assert bot.state["serial"] == "LAP1001"
    bot.handle("December 13")
    assert bot.state["selected_slot"]["id"] == "SLOT2"


def test_ambiguity_cannot_reactivate_an_old_confirmation(bot):
    bot.handle("Book LAP1001 on December 12")
    bot.handle("Actually LAP1001 or MOB2001")
    for _ in range(3):
        bot.handle("yes")
    assert bot.state["last_booking"] is None
    assert not bot.state["awaiting_confirmation"]
    bot.handle("MOB2001")
    assert bot.state["awaiting_confirmation"]
    bot.handle("yes")
    assert bot.state["last_booking"]["booking"]["serial"] == "MOB2001"


def test_fault_description_prompts_for_required_serial(bot):
    reply = bot.handle("My laptop stopped working")
    assert "serial number" in reply
    assert bot.state["intent"] == "repair"


def test_bare_date_answers_the_purchase_date_clarification(bot):
    bot.handle("Book LAP1001 on December 12")
    bot.handle("Actually I purchased it on 2026-04-11")
    assert bot.state["awaiting_purchase_date"]
    bot.handle("2026-04-10")
    assert bot.state["purchase_date"] == "2026-04-10"
    assert bot.state["selected_slot"]["id"] == "SLOT1"
    assert bot.state["last_booking"] is None
    bot.handle("yes")
    assert bot.state["last_booking"]["booking"]["purchase_date"] == "2026-04-10"
