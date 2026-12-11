"""Durable local mock service with rolling slots and transactional capacity.

The portal uses SQLite; deterministic conversation tests keep the JSON-backed
MockRepairService. Neither backend contacts a courier or manufacturer.
"""

import json
import os
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from .paths import DATA_DIR, DEFAULT_DATABASE
from .services import MockRepairService, ServiceError


def current_date():
    """The portal displays and interprets dates in Indian Standard Time."""
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def database_path():
    return Path(os.environ.get("WARRANTY_DB_PATH", DEFAULT_DATABASE))


class LocalRepairService(MockRepairService):
    """Shared mock capacity and references survive browser/server restarts."""

    def __init__(self, db_path=None, today=None, data_dir=DATA_DIR):
        super().__init__(data_dir)
        self.db_path = Path(db_path) if db_path is not None else database_path()
        self.slots.clear()
        try:
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            with closing(self._connect()) as connection, connection:
                connection.executescript("""
                    CREATE TABLE IF NOT EXISTS slots (
                        id TEXT PRIMARY KEY, date TEXT NOT NULL,
                        time TEXT NOT NULL, capacity INTEGER NOT NULL CHECK(capacity >= 0)
                    );
                    CREATE TABLE IF NOT EXISTS bookings (
                        reference TEXT PRIMARY KEY,
                        slot_id TEXT NOT NULL REFERENCES slots(id),
                        record TEXT NOT NULL
                    );
                    CREATE INDEX IF NOT EXISTS bookings_slot ON bookings(slot_id);
                """)
            self.available_slots(today or current_date())
        except (OSError, sqlite3.Error) as exc:
            raise ServiceError("Cannot open the local booking store. Check its folder permissions and retry.") from exc

    def _connect(self):
        connection = sqlite3.connect(self.db_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @staticmethod
    def _ensure_schedule(connection, today):
        # Stable IDs retain their date/window meaning as the seven-day view rolls.
        rows = []
        for offset in range(1, 8):
            day = today + timedelta(days=offset)
            for window, time, capacity in [(1, "10:00 AM–12:00 PM", 2), (2, "02:00 PM–04:00 PM", 1)]:
                rows.append((f"SLOT{day:%Y%m%d}{window}", day.isoformat(), time, capacity))
        connection.executemany("INSERT OR IGNORE INTO slots(id, date, time, capacity) VALUES (?, ?, ?, ?)", rows)

    def available_slots(self, today):
        try:
            with closing(self._connect()) as connection, connection:
                self._ensure_schedule(connection, today)
                rows = connection.execute("""
                    SELECT s.id, s.date, s.time, s.capacity - COUNT(b.reference) AS available
                    FROM slots s LEFT JOIN bookings b ON b.slot_id = s.id
                    WHERE s.date > ? AND s.date <= ?
                    GROUP BY s.id ORDER BY s.date, s.id
                """, (today.isoformat(), (today + timedelta(days=7)).isoformat())).fetchall()
            # Preserve the list alias used by the dialogue manager.
            self.slots[:] = [dict(row) for row in rows]
            return [slot for slot in self.slots if slot["available"] > 0]
        except sqlite3.Error as exc:
            raise ServiceError("Pickup availability could not be loaded. Please retry shortly.") from exc

    def create_booking(self, serial, slot_id, today, purchase_date=None, confirmed=False):
        if not confirmed:
            return {"success": False, "message": "Explicit confirmation is required before booking."}
        warranty = self.check_warranty(serial, today, purchase_date)
        if not warranty.get("bookable"):
            return {"success": False, "message": warranty["message"]}
        try:
            with closing(self._connect()) as connection, connection:
                # Reserve the write lock before checking capacity. Two sessions
                # cannot both consume the last place in a pickup window.
                connection.execute("BEGIN IMMEDIATE")
                row = connection.execute("""
                    SELECT s.*, s.capacity - COUNT(b.reference) AS available
                    FROM slots s LEFT JOIN bookings b ON b.slot_id = s.id
                    WHERE s.id = ? AND s.date > ? AND s.date <= ? GROUP BY s.id
                """, (slot_id, today.isoformat(), (today + timedelta(days=7)).isoformat())).fetchone()
                if row is None or row["available"] <= 0:
                    return {"success": False, "message": "That slot is no longer available. Please choose another available slot."}
                record = {
                    "reference": "REP-" + uuid4().hex[:12].upper(),
                    "serial": warranty["serial"], "product": warranty["product"],
                    "purchase_date": warranty["purchase_date"], "warranty_end": warranty["warranty_end"],
                    "coverage": warranty["coverage"], "policy_id": warranty["policy_id"],
                    "slot_id": row["id"], "date": row["date"], "time": row["time"],
                    "created_on": today.isoformat(), "status": "confirmed", "simulated": True,
                }
                connection.execute("INSERT INTO bookings(reference, slot_id, record) VALUES (?, ?, ?)",
                                   (record["reference"], slot_id, json.dumps(record)))
            return {"success": True, "reference": record["reference"], "booking": record,
                    "slot": {key: row[key] for key in ("id", "date", "time")}}
        except sqlite3.Error as exc:
            raise ServiceError("The local booking could not be saved. Look up your reference before retrying.") from exc

    def lookup_booking(self, reference):
        if not reference:
            return None
        try:
            with closing(self._connect()) as connection:
                row = connection.execute("SELECT record FROM bookings WHERE reference = ?", (reference.upper(),)).fetchone()
            return json.loads(row["record"]) if row else None
        except (sqlite3.Error, json.JSONDecodeError) as exc:
            raise ServiceError("The saved pickup could not be read. Please retry shortly.") from exc
