"""Stateful dialogue management and guarded pickup confirmations."""

from copy import deepcopy
from datetime import date

from .nlu import parse_message
from .paths import DATA_DIR
from .services import MockRepairService, ServiceError


class WarrantyRepairAssistant:
    def __init__(self, today=None, data_dir=DATA_DIR, service=None):
        self.service = service if service is not None else MockRepairService(data_dir)
        # Aliases keep the mock data inspectable in tests and demonstrations.
        self.products = self.service.products
        self.policy = self.service.policy
        self.slots = self.service.slots
        self._reference_date = today
        self._pending_signature = None
        self.state = {
            "intent": None, "serial": None, "purchase_date": None,
            "warranty_checked": False, "warranty_active": None, "warranty_result": None,
            "selected_slot": None, "awaiting_confirmation": False, "last_booking": None,
            "requested_date": None, "requested_slot": None,
            "ambiguous_serials": [], "ambiguous_slots": [],
            "awaiting_purchase_date": False,
        }

    @property
    def today(self):
        return self._reference_date if self._reference_date is not None else date.today()

    def check_warranty(self, serial, today=None, purchase_date=None):
        return self.service.check_warranty(serial, today or self.today, purchase_date)

    def available_slots(self):
        return self.service.available_slots(self.today)

    def _clear_confirmation(self):
        self.state["selected_slot"] = None
        self.state["awaiting_confirmation"] = False
        self._pending_signature = None

    def _refresh_warranty(self):
        result = self.check_warranty(self.state["serial"], purchase_date=self.state["purchase_date"])
        self.state["warranty_result"] = result
        self.state["warranty_checked"] = bool(result.get("found") and result.get("valid_date"))
        self.state["warranty_active"] = result.get("active")
        self.state["awaiting_purchase_date"] = self.state["purchase_date"] is not None and not result.get("valid_date", False)
        return result

    def _signature(self, slot, warranty):
        return (
            self.state["serial"], self.state["purchase_date"], warranty.get("product"),
            warranty.get("purchase_date"), warranty.get("warranty_end"), warranty.get("coverage"),
            warranty.get("bookable"), slot["id"], slot["date"], slot["time"],
        )

    def book_slot(self, slot_id):
        """Enforce a pending, matching confirmation for direct method calls too."""
        selected = self.state["selected_slot"]
        if not self.state["awaiting_confirmation"] or not selected or selected["id"] != slot_id:
            return {"success": False, "message": "Please select a valid pickup and review its summary before confirming."}
        warranty = self._refresh_warranty()
        if not warranty.get("bookable"):
            return {"success": False, "message": warranty["message"]}
        self.available_slots()  # Refresh shared capacity before comparing the summary.
        current_slot = next((slot for slot in self.slots if slot["id"] == slot_id), None)
        if current_slot is None or self._pending_signature != self._signature(current_slot, warranty):
            return {"success": False, "message": "The product, coverage or pickup details changed. Select the slot again and confirm the updated summary."}
        return self.service.create_booking(
            self.state["serial"], slot_id, self.today,
            purchase_date=self.state["purchase_date"], confirmed=True,
        )

    def handle(self, text):
        msg = (text or "").strip()
        if not msg:
            return "Please type a message so I can help."
        try:
            return self._handle(msg)
        except (ServiceError, OSError):
            self._clear_confirmation()
            return "The mock service is unavailable, so I could not confirm the request. Please retry by selecting a pickup slot; check your booking reference before retrying an uncertain outcome."

    def _handle(self, msg):
        parsed = parse_message(msg, self.today)
        if (self.state["awaiting_purchase_date"] and not parsed.serials
                and not parsed.slot_ids and parsed.intent != "repair"
                and parsed.pickup_date and not parsed.purchase_mentioned):
            # A bare date answers the most recent invoice-date question.
            parsed.purchase_date = parsed.pickup_date
            parsed.pickup_date = None
            parsed.purchase_mentioned = True
            parsed.pickup_mentioned = False
        answer = msg.lower().strip(" .!?")
        ordinals = {"first": 0, "first one": 0, "second": 1, "second one": 1}
        if answer in ordinals:
            index = ordinals[answer]
            if len(self.state["ambiguous_serials"]) > index:
                parsed.serials = [self.state["ambiguous_serials"][index]]
            elif len(self.state["ambiguous_slots"]) > index:
                parsed.slot_ids = [self.state["ambiguous_slots"][index]]
                parsed.pickup_mentioned = True

        if parsed.out_of_scope:
            return "I can check sample product warranties and arrange mock repair pickups. That request is outside this assistant's scope."
        if parsed.help_requested:
            return "I can check a sample warranty and book a simulated repair pickup. Try 'Book repair for LAP1001 tomorrow'. You can correct the serial or date before confirming, say no to decline, or ask for your last booking."
        if parsed.booking_status:
            reference = parsed.reference
            if not reference and self.state["last_booking"]:
                reference = self.state["last_booking"]["reference"]
            record = self.service.lookup_booking(reference) if reference else None
            if record is None:
                return "I couldn't find that booking in the current booking store. Provide the exact REP reference from your confirmation."
            return self._booking_summary(record)

        if len(parsed.serials) > 1 or len(parsed.slot_ids) > 1:
            self._clear_confirmation()
            self.state["ambiguous_serials"] = parsed.serials if len(parsed.serials) > 1 else []
            self.state["ambiguous_slots"] = parsed.slot_ids if len(parsed.slot_ids) > 1 else []
            candidates = self.state["ambiguous_serials"] or self.state["ambiguous_slots"]
            return "I found multiple options: " + ", ".join(candidates) + ". Which one do you mean? Type one ID or say first/second. No booking has been confirmed from these options."

        if parsed.confirmation is False:
            was_pending = self.state["awaiting_confirmation"]
            self._clear_confirmation()
            self.state["requested_date"] = self.state["requested_slot"] = None
            self.state["intent"] = None
            self.state["ambiguous_serials"] = []
            self.state["ambiguous_slots"] = []
            if not was_pending and self.state["last_booking"]:
                return "There is no pending booking to decline. Your previously confirmed pickup is unchanged; cancelling confirmed bookings is outside this demo's scope."
            return "No booking was created. Let me know if you'd like to choose another slot."

        has_details = bool(parsed.serials or parsed.slot_ids or parsed.pickup_date or parsed.purchase_mentioned)
        if parsed.date_error:
            self._clear_confirmation()
            self.state["requested_date"] = self.state["requested_slot"] = None
            # Retain valid details when another detail in the same turn is bad.
            if parsed.serials:
                if parsed.serials[0] != self.state["serial"]:
                    self.state["purchase_date"] = None
                    self.state["awaiting_purchase_date"] = False
                self.state["serial"] = parsed.serials[0]
                self.state["ambiguous_serials"] = []
            if parsed.intent:
                self.state["intent"] = parsed.intent
            if parsed.purchase_mentioned:
                self.state["purchase_date"] = "invalid"
                self.state["warranty_checked"] = False
                self.state["warranty_active"] = None
                self.state["warranty_result"] = None
                self.state["awaiting_purchase_date"] = True
            return parsed.date_error

        if self.state["ambiguous_serials"] and not parsed.serials:
            return "Please choose one product first: " + ", ".join(self.state["ambiguous_serials"]) + ". No pickup can be confirmed until this is resolved."
        if self.state["ambiguous_slots"] and not parsed.slot_ids and not parsed.pickup_date:
            return "Please choose one pickup slot first: " + ", ".join(self.state["ambiguous_slots"]) + "."

        if parsed.confirmation is True and not has_details:
            if self.state["awaiting_confirmation"]:
                return self._confirm_booking()
            if not self.state["serial"]:
                return self._ask_serial()
            self.state["intent"] = "repair"
            if self.state["requested_date"] or self.state["requested_slot"]:
                return self._select_requested_slot()
            return self._show_slots()

        if has_details:
            self._clear_confirmation()
        elif parsed.change_requested:
            self._clear_confirmation()
            self.state["requested_date"] = self.state["requested_slot"] = None
            return "What would you like to change? Give the serial number, a slot ID or a pickup date such as Sunday or YYYY-MM-DD. Please confirm the revised summary afterward."

        if parsed.intent:
            self.state["intent"] = parsed.intent
        if parsed.pickup_mentioned:
            self.state["intent"] = "repair"
        if parsed.serials:
            serial = parsed.serials[0]
            if serial != self.state["serial"]:
                self.state["purchase_date"] = None
                self.state["awaiting_purchase_date"] = False
            self.state["serial"] = serial
            self.state["ambiguous_serials"] = []
        if parsed.purchase_mentioned:
            self.state["purchase_date"] = parsed.purchase_date.isoformat() if parsed.purchase_date else "invalid"
        if parsed.slot_ids or parsed.pickup_date:
            self.state["requested_slot"] = parsed.slot_ids[0] if parsed.slot_ids else None
            self.state["requested_date"] = parsed.pickup_date.isoformat() if parsed.pickup_date else None
            self.state["ambiguous_slots"] = []

        if has_details or parsed.intent:
            if not self.state["serial"]:
                return self._ask_serial()
            warranty = self._refresh_warranty()
            if not warranty.get("bookable"):
                self._clear_confirmation()
                return warranty["message"]
            if self.state["requested_date"] or self.state["requested_slot"]:
                return warranty["message"] + "\n\n" + self._select_requested_slot()
            if self.state["intent"] == "repair":
                return warranty["message"] + "\n\n" + self._show_slots()
            return warranty["message"] + " Would you like to arrange a repair pickup?"

        if self.state["awaiting_confirmation"]:
            return "Please reply yes to confirm, no to decline, or give a different serial, slot ID or pickup date."
        return "I can check warranty coverage or arrange a simulated repair pickup. Provide a serial number (e.g., LAP1001), or ask for help."

    def _ask_serial(self):
        return "Please provide your product serial number (for example, LAP1001). A valid sample product and purchase record are required before any pickup can be booked."

    def _show_slots(self):
        if not self.state["serial"]:
            return self._ask_serial()
        warranty = self._refresh_warranty()
        if not warranty.get("bookable"):
            return warranty["message"]
        slots = self.available_slots()
        if not slots:
            return "Sorry, there are no pickup slots available on or after the reference date in the sample schedule."
        lines = ["These sample pickup slots are available:"]
        lines.extend(f"- {slot['id']}: {slot['date']} at {slot['time']}" for slot in slots)
        lines.append("Tell me a slot ID or date (YYYY-MM-DD, tomorrow, or Sunday). I'll show a summary for confirmation.")
        return "\n".join(lines)

    def _choose_slot(self, msg):
        """Compatibility helper; normal dialogue uses handle() for all input."""
        return self.handle(msg)

    def _select_requested_slot(self):
        self._clear_confirmation()
        if not self.state["serial"]:
            return self._ask_serial()
        warranty = self._refresh_warranty()
        if not warranty.get("bookable"):
            return warranty["message"]
        slot_id, requested_date = self.state["requested_slot"], self.state["requested_date"]
        candidates = self.available_slots()
        if slot_id:
            candidates = [slot for slot in candidates if slot["id"] == slot_id]
        if requested_date:
            candidates = [slot for slot in candidates if slot["date"] == requested_date]
        if not candidates:
            self.state["requested_slot"] = self.state["requested_date"] = None
            return "That pickup is unavailable, full, in the past, or does not match the supplied date/ID.\n\n" + self._show_slots()
        if len(candidates) > 1:
            self.state["ambiguous_slots"] = [slot["id"] for slot in candidates]
            choices = "\n".join(f"- {slot['id']}: {slot['date']} at {slot['time']}" for slot in candidates)
            return "More than one pickup matches. Which slot ID do you want? You can also say first one or second one.\n" + choices
        chosen = candidates[0]
        self.state["selected_slot"] = deepcopy(chosen)
        self.state["awaiting_confirmation"] = True
        self._pending_signature = self._signature(chosen, warranty)
        return (
            f"Please confirm this simulated pickup:\n"
            f"- Product: {warranty['product']} ({self.state['serial']})\n"
            f"- Purchase date: {warranty['purchase_date']}\n"
            f"- Coverage: {warranty['coverage']}; warranty end {warranty['warranty_end']}\n"
            f"- Pickup: {chosen['id']}, {chosen['date']} at {chosen['time']}\n"
            "\nReply yes to book or no to decline, or correct a detail. No booking has been created yet."
        )

    def _confirm_booking(self):
        result = self.book_slot(self.state["selected_slot"]["id"])
        self._clear_confirmation()
        self.state["requested_date"] = self.state["requested_slot"] = None
        if not result["success"]:
            return result["message"]
        self.state["last_booking"] = deepcopy(result)
        self.state["intent"] = None
        return self._booking_summary(result["booking"])

    @staticmethod
    def _booking_summary(record):
        return (
            f"Your simulated pickup is booked. Reference: {record['reference']}.\n"
            f"- Product: {record['product']} ({record['serial']})\n"
            f"- Purchase date: {record['purchase_date']}\n"
            f"- Coverage: {record['coverage']}; warranty end {record['warranty_end']}\n"
            f"- Pickup: {record['slot_id']}, {record['date']} at {record['time']}\n"
            "\nKeep this reference and have the sample product and invoice ready. "
            "Ask for your last booking to verify the stored record. This is a mock booking; no courier was contacted and no payment was taken."
        )
