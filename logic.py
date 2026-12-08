import json
import re
from datetime import date, datetime
from pathlib import Path

DATA_DIR = Path(__file__).parent / "data"

def load_json(filename):
    with open(DATA_DIR / filename, "r", encoding="utf-8") as f:
        return json.load(f)

class WarrantyRepairAssistant:
    """Small rule-based assistant using synthetic data and a mock booking service."""

    def __init__(self):
        self.products = {p["serial"].upper(): p for p in load_json("products.json")}
        self.policy = load_json("warranty_policy.json")
        self.slots = load_json("pickup_slots.json")
        self.state = {
            "intent": None,
            "serial": None,
            "warranty_checked": False,
            "warranty_active": None,
            "selected_slot": None,
            "awaiting_confirmation": False,
            "last_booking": None,
        }

    def check_warranty(self, serial, today=None):
        serial = (serial or "").strip().upper()
        product = self.products.get(serial)
        if not product:
            return {"found": False, "message": f"I couldn't find serial number {serial or '(blank)'} in the sample database. Please check it and try again."}

        try:
            purchase = date.fromisoformat(product["purchase_date"])
        except (ValueError, TypeError):
            return {"found": True, "valid_date": False, "message": "The purchase date in the sample record is invalid. Please ask for the record to be corrected."}

        today = today or date.today()
        months = int(product.get("warranty_months", self.policy["default_warranty_months"]))
        # Approximate month addition without third-party libraries.
        end_year = purchase.year + (purchase.month - 1 + months) // 12
        end_month = (purchase.month - 1 + months) % 12 + 1
        import calendar
        end_day = min(purchase.day, calendar.monthrange(end_year, end_month)[1])
        warranty_end = date(end_year, end_month, end_day)
        active = today <= warranty_end
        return {
            "found": True,
            "valid_date": True,
            "active": active,
            "product": product["product"],
            "purchase_date": purchase.isoformat(),
            "warranty_end": warranty_end.isoformat(),
            "message": (
                f"{product['product']} ({serial}) was purchased on {purchase.isoformat()}. "
                f"The sample warranty ends on {warranty_end.isoformat()}. "
                + ("It is within the sample warranty period." if active else "The sample warranty period has expired.")
            )
        }

    def available_slots(self):
        return [s for s in self.slots if s["available"] > 0]

    def book_slot(self, slot_id):
        for slot in self.slots:
            if slot["id"] == slot_id and slot["available"] > 0:
                slot["available"] -= 1
                booking_id = f"REP{1000 + sum(1 for s in self.slots if 'bookings' in s) + slot['available']}"
                # Store a record in the assistant's in-memory mock booking log.
                if "bookings" not in slot:
                    slot["bookings"] = []
                slot["bookings"].append({"reference": booking_id, "serial": self.state["serial"], "slot_id": slot_id})
                return {"success": True, "reference": booking_id, "slot": slot}
        return {"success": False, "message": "That slot is no longer available. Please choose another available slot."}

    def handle(self, text):
        msg = (text or "").strip()
        low = msg.lower()
        if not msg:
            return "Please type a message so I can help."

        if self.state["awaiting_confirmation"]:
            if low in {"yes", "yes please", "confirm", "confirm booking", "book it", "okay", "ok"}:
                result = self.book_slot(self.state["selected_slot"]["id"])
                self.state["awaiting_confirmation"] = False
                if result["success"]:
                    self.state["last_booking"] = result
                    return f"Your simulated pickup is booked for {result['slot']['date']} ({result['slot']['time']}). Reference: {result['reference']}."
                return result["message"]
            if low in {"no", "no thanks", "cancel", "don't book", "do not book"}:
                self.state["awaiting_confirmation"] = False
                self.state["selected_slot"] = None
                return "No booking was created. Let me know if you'd like to choose another slot."
            if "december" in low or re.search(r"\b20\d{2}-\d{2}-\d{2}\b", low):
                self.state["awaiting_confirmation"] = False
                self.state["selected_slot"] = None
                return self._choose_slot(msg)
            return "Please reply yes to confirm, no to cancel, or tell me a different pickup date."

        serial_match = re.search(r"\b(?:LAP|MOB)\d{4}\b", msg.upper())
        if serial_match:
            serial = serial_match.group(0)
            self.state["serial"] = serial
            result = self.check_warranty(serial)
            self.state["warranty_checked"] = True
            self.state["warranty_active"] = result.get("active")
            if not result.get("found"):
                return result["message"]
            if result.get("valid_date") is False:
                return result["message"]
            return result["message"] + " Would you like to arrange a repair pickup?"

        if any(word in low for word in ["warranty", "covered", "serial", "check"]):
            return "Please provide your product serial number (for example, LAP1001) so I can check the sample warranty record."

        if any(word in low for word in ["repair", "pickup", "book", "appointment"]):
            if not self.state["serial"]:
                self.state["intent"] = "repair"
                return "I can help arrange a simulated repair pickup. First, please provide your product serial number (for example, LAP1001)."
            if not self.state["warranty_checked"]:
                result = self.check_warranty(self.state["serial"])
                self.state["warranty_checked"] = result.get("found", False)
                self.state["warranty_active"] = result.get("active")
            return self._show_slots()

        if low in {"yes", "yes please", "sure", "okay", "ok"}:
            if not self.state["serial"]:
                return "Please provide the product serial number first."
            return self._show_slots()

        if re.search(r"\bSLOT\d+\b", msg.upper()) or "change" in low or "instead" in low or "different date" in low or "december" in low:
            return self._choose_slot(msg)

        return "I can check warranty coverage or arrange a simulated repair pickup. Please provide a serial number (e.g., LAP1001), or ask to check warranty or book a repair."

    def _show_slots(self):
        slots = self.available_slots()
        if not slots:
            return "Sorry, there are no pickup slots available in the sample schedule."
        lines = ["These sample pickup slots are available:"]
        for s in slots:
            lines.append(f"- {s['id']}: {s['date']} at {s['time']}")
        lines.append("Tell me a slot ID (for example, SLOT1) or a date, and I'll ask you to confirm.")
        return "\n".join(lines)

    
    def _choose_slot(self, msg):
        requested = re.search(r"\bSLOT\d+\b", msg.upper())

        # Check whether the requested slot exists at all.
        if requested:
            slot_id = requested.group(0)
            slot = next(
                (s for s in self.slots if s["id"] == slot_id),
                None
            )

            if slot is None:
                return (
                    f"{slot_id} is not a valid slot ID.\n\n"
                    + self._show_slots()
                )

            if slot["available"] <= 0:
                return (
                    f"{slot_id} is currently full. "
                    "Please choose another available slot.\n\n"
                    + self._show_slots()
                )

            chosen = slot

        else:
            # Allow users to enter a date instead of a slot ID.
            date_match = re.search(r"\b20\d{2}-\d{2}-\d{2}\b", msg)

            if date_match:
                requested_date = date_match.group(0)
            else:
                month_day = re.search(
                    r"\bdecember\s+(\d{1,2})\b",
                    msg.lower()
                )
                requested_date = None

                if month_day:
                    day = int(month_day.group(1))
                    requested_date = f"2026-12-{day:02d}"

            if requested_date:
                matching = next(
                    (s for s in self.slots
                     if s["date"] == requested_date),
                    None
                )

                if matching is None:
                    return (
                        "I couldn't find a pickup slot for that date.\n\n"
                        + self._show_slots()
                    )

                if matching["available"] <= 0:
                    return (
                        f"The slot on {requested_date} is full.\n\n"
                        + self._show_slots()
                    )

                chosen = matching
            else:
                return (
                    "Please enter a valid slot ID or pickup date.\n\n"
                    + self._show_slots()
                )

        self.state["selected_slot"] = chosen
        self.state["awaiting_confirmation"] = True

        return (
            f"Please confirm: book pickup for {chosen['date']} "
            f"at {chosen['time']}? Reply yes to book or no to cancel."
        )
