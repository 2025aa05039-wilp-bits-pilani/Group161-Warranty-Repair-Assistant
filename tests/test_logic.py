from datetime import date
from logic import WarrantyRepairAssistant

def test_known_product_active_warranty():
    bot = WarrantyRepairAssistant()
    result = bot.check_warranty("LAP1001", today=date(2026, 12, 8))
    assert result["found"] is True
    assert result["active"] is True

def test_unknown_serial():
    bot = WarrantyRepairAssistant()
    result = bot.check_warranty("BAD9999", today=date(2026, 12, 8))
    assert result["found"] is False

def test_expired_warranty():
    bot = WarrantyRepairAssistant()
    result = bot.check_warranty("LAP1002", today=date(2026, 12, 8))
    assert result["found"] is True
    assert result["active"] is False

def test_booking_requires_confirmation():
    bot = WarrantyRepairAssistant()
    bot.handle("I want a repair")
    bot.handle("LAP1001")
    reply = bot.handle("repair pickup")
    assert "SLOT1" in reply
    bot.handle("SLOT1")
    assert bot.state["awaiting_confirmation"] is True
    assert bot.state["last_booking"] is None

def test_declined_booking_does_not_book():
    bot = WarrantyRepairAssistant()
    bot.handle("I want a repair")
    bot.handle("LAP1001")
    bot.handle("repair pickup")
    bot.handle("SLOT1")
    reply = bot.handle("no")
    assert "No booking was created" in reply
    assert bot.state["last_booking"] is None
