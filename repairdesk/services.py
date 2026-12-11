"""Synthetic warranty lookup and session-local mock booking services."""

import calendar
import json
from copy import deepcopy
from datetime import date
from pathlib import Path
from uuid import uuid4

from .paths import DATA_DIR


class ServiceError(RuntimeError):
    """Expected failure of a local mock service or its data source."""


def load_json(filename, data_dir=DATA_DIR):
    try:
        with open(Path(data_dir) / filename, encoding="utf-8") as source:
            return json.load(source)
    except (OSError, json.JSONDecodeError) as exc:
        raise ServiceError(f"Cannot load {filename}. Check that the sample JSON file exists and is valid.") from exc


class MockRepairService:
    """Capacity and booking records last only for this service instance/session."""

    def __init__(self, data_dir=DATA_DIR):
        products = load_json("products.json", data_dir)
        self.policy = load_json("warranty_policy.json", data_dir)
        self.slots = load_json("pickup_slots.json", data_dir)
        if not isinstance(products, list) or not isinstance(self.policy, dict) or not isinstance(self.slots, list):
            raise ServiceError("Sample products/slots must be lists and the warranty policy must be an object.")
        try:
            self.products = {product["serial"].upper(): product for product in products}
            slot_ids = [slot["id"] for slot in self.slots]
            if len(self.products) != len(products) or len(set(slot_ids)) != len(slot_ids):
                raise ValueError("Duplicate identifiers")
            for slot in self.slots:
                date.fromisoformat(slot["date"])
                if not isinstance(slot["time"], str) or not slot["time"].strip():
                    raise ValueError("Missing slot time")
                if type(slot["available"]) is not int or slot["available"] < 0:
                    raise ValueError("Invalid capacity")
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ServiceError("Sample products or pickup slots contain missing, invalid or duplicate fields.") from exc

    def check_warranty(self, serial, today, purchase_date=None):
        serial = (serial or "").strip().upper()
        product = self.products.get(serial)
        if product is None:
            return {"found": False, "bookable": False, "message": f"I couldn't find serial number {serial or '(blank)'} in the sample database. Please check it and try again."}
        invalid = {"found": True, "valid_date": False, "bookable": False}
        try:
            purchase = date.fromisoformat(product["purchase_date"])
            name = product["product"]
            if not isinstance(name, str) or not name:
                raise ValueError("Missing product name")
            months = product.get("warranty_months", self.policy.get("default_warranty_months"))
            if type(months) is not int or not 1 <= months <= 120:
                raise ValueError("Invalid warranty duration")
            if purchase > today:
                return {**invalid, "message": "The sample purchase date is in the future. Correct the sample record before arranging pickup."}
            if purchase_date is not None:
                supplied = date.fromisoformat(purchase_date)
                if supplied != purchase:
                    return {**invalid, "message": f"That purchase date does not match the sample record ({purchase.isoformat()}). Please re-enter the recorded purchase date; no booking can be confirmed yet."}
            year = purchase.year + (purchase.month - 1 + months) // 12
            month = (purchase.month - 1 + months) % 12 + 1
            end = date(year, month, min(purchase.day, calendar.monthrange(year, month)[1]))
        except (KeyError, TypeError, ValueError, OverflowError):
            return {**invalid, "message": "The purchase date or warranty fields in the sample record/input are invalid. Check the date (YYYY-MM-DD) and correct the record before booking."}
        active = purchase <= today <= end
        bookable = active or self.policy.get("allow_out_of_warranty_pickup") is True
        coverage = "Within the sample warranty period" if active else "Expired warranty; paid assessment only"
        message = (
            f"{name} ({serial}) was purchased on {purchase.isoformat()}. "
            f"The sample warranty ends on {end.isoformat()} (inclusive). {coverage}. "
            + self.policy.get("coverage_description", "Time eligibility only; final repair coverage requires inspection.")
        )
        if not active:
            message += " " + self.policy.get("out_of_warranty_description", "Pickup is not available under this sample policy.")
        return {
            "found": True, "valid_date": True, "active": active, "bookable": bookable,
            "product": name, "serial": serial, "purchase_date": purchase.isoformat(),
            "warranty_end": end.isoformat(), "coverage": coverage,
            "policy_id": self.policy.get("policy_id", "SAMPLE-WARRANTY"), "message": message,
        }

    def available_slots(self, today):
        result = []
        for slot in self.slots:
            try:
                if type(slot["available"]) is int and slot["available"] > 0 and date.fromisoformat(slot["date"]) >= today:
                    result.append(slot)
            except (KeyError, TypeError, ValueError):
                continue
        return result

    def create_booking(self, serial, slot_id, today, purchase_date=None, confirmed=False):
        if not confirmed:
            return {"success": False, "message": "Explicit confirmation is required before booking."}
        warranty = self.check_warranty(serial, today, purchase_date)
        if not warranty.get("bookable"):
            return {"success": False, "message": warranty["message"]}
        slot = next((item for item in self.available_slots(today) if item["id"] == slot_id), None)
        if slot is None:
            return {"success": False, "message": "That slot is no longer available. Please choose another available slot."}
        record = {
            "reference": "REP-" + uuid4().hex[:12].upper(), "serial": serial,
            "product": warranty["product"], "purchase_date": warranty["purchase_date"],
            "warranty_end": warranty["warranty_end"], "coverage": warranty["coverage"],
            "policy_id": warranty["policy_id"], "slot_id": slot["id"],
            "date": slot["date"], "time": slot["time"],
            "created_on": today.isoformat(), "status": "confirmed", "simulated": True,
        }
        # Construct the full result before committing the two in-memory changes.
        result = {"success": True, "reference": record["reference"], "booking": deepcopy(record),
                  "slot": {key: slot[key] for key in ("id", "date", "time")}}
        slot.setdefault("bookings", []).append(record)
        slot["available"] -= 1
        return result

    def lookup_booking(self, reference):
        for slot in self.slots:
            for record in slot.get("bookings", []):
                if record["reference"] == reference:
                    return deepcopy(record)
        return None
