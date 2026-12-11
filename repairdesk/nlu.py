"""Deterministic entity extraction for the supported English inputs."""

import calendar
import re
from dataclasses import dataclass, field
from datetime import date, timedelta


MONTHS = {
    name.lower(): number
    for number in range(1, 13)
    for name in (calendar.month_name[number], calendar.month_abbr[number])
}
MONTH_PATTERN = "|".join(sorted(MONTHS, key=len, reverse=True))
WEEKDAYS = {name.lower(): number for number, name in enumerate(calendar.day_name)}
DATE_PATTERN = re.compile(
    rf"\b(?:(?P<iso>\d{{4}}-\d{{2}}-\d{{2}})"
    rf"|(?P<month>{MONTH_PATTERN})\s+(?P<day>\d{{1,2}})(?:st|nd|rd|th)?"
    rf"(?:,?\s+(?P<year>\d{{4}}))?"
    rf"|(?P<day_first>\d{{1,2}})(?:st|nd|rd|th)?\s+(?P<month_second>{MONTH_PATTERN})"
    rf"(?:,?\s+(?P<year_second>\d{{4}}))?"
    rf"|(?P<relative>today|tomorrow)"
    rf"|(?P<next>next\s+)?(?P<weekday>{'|'.join(WEEKDAYS)}))\b",
    re.IGNORECASE,
)


@dataclass
class ParsedMessage:
    serials: list[str] = field(default_factory=list)
    slot_ids: list[str] = field(default_factory=list)
    pickup_date: date | None = None
    purchase_date: date | None = None
    date_error: str | None = None
    purchase_mentioned: bool = False
    pickup_mentioned: bool = False
    intent: str | None = None
    confirmation: bool | None = None
    change_requested: bool = False
    help_requested: bool = False
    booking_status: bool = False
    reference: str | None = None
    out_of_scope: bool = False


def _unique(values):
    return list(dict.fromkeys(values))


def parse_message(text: str, today: date) -> ParsedMessage:
    """Extract every supported detail before the dialogue manager chooses an action.

    A date following bought/purchased/purchase date belongs to the invoice.
    Other dates belong to pickup. Missing years use the reference year; weekday
    names use the next occurrence, including today unless explicitly prefixed next.
    """
    low = text.lower().strip()
    result = ParsedMessage()
    result.serials = _unique(
        value.replace("-", "").replace(" ", "")
        for value in re.findall(r"\b(?:[A-Z]{2,6}\d{4,10}|(?:LAP|MOB)[- ]\d{4,10})\b", text.upper())
        if not value.startswith(("SLOT", "REP"))
    )
    result.slot_ids = _unique(re.findall(r"\bSLOT\d+\b", text.upper()))
    result.change_requested = bool(re.search(r"\b(change|instead|actually|different|rather)\b", low))
    result.purchase_mentioned = bool(re.search(r"\b(bought|purchased|purchase\s+date)\b", low))
    result.help_requested = low in {"help", "hi", "hello", "what can you do", "what can you do?"}
    result.out_of_scope = bool(re.search(r"\bbook\s+(?:a\s+)?(hotel|flight|restaurant|table)\b", low))
    if re.search(r"\b(repair|pickup|pick[- ]up|appointment|book|booking|broken|stopped working|not working)\b", low):
        result.intent = "repair"
    elif re.search(r"\b(warranty|coverage|covered|check|serial)\b", low):
        result.intent = "warranty"

    answer = re.sub(r"[.!?]+$", "", low).strip()
    if answer in {"yes", "yes please", "confirm", "confirm booking", "book it", "okay", "ok", "sure"}:
        result.confirmation = True
    elif answer in {"no", "no thanks", "cancel", "don't book", "do not book", "cancel booking"}:
        result.confirmation = False
    reference = re.search(r"\bREP-[A-Z0-9]{12}\b", text.upper())
    result.reference = reference.group(0) if reference else None
    result.booking_status = bool(reference) or bool(
        re.search(r"\b(last booking|my booking|booking status|show booking|booking reference)\b", low)
    )

    dates = {"pickup": [], "purchase": []}
    previous_end = 0
    role = "pickup"
    for match in DATE_PATTERN.finditer(text):
        prefix = low[previous_end:match.start()]
        role_words = list(re.finditer(r"\b(bought|purchased|purchase\s+date|pickup|pick[- ]up|collect|appointment|repair)\b", prefix))
        if role_words:
            role = "purchase" if role_words[-1].group(0) in {"bought", "purchased", "purchase date"} else "pickup"
        if role == "purchase":
            result.purchase_mentioned = True
        else:
            result.pickup_mentioned = True
        previous_end = match.end()
        try:
            if match["iso"]:
                value = date.fromisoformat(match["iso"])
            elif match["month"]:
                value = date(int(match["year"] or today.year), MONTHS[match["month"].lower()], int(match["day"]))
            elif match["month_second"]:
                value = date(int(match["year_second"] or today.year), MONTHS[match["month_second"].lower()], int(match["day_first"]))
            elif match["relative"]:
                value = today + timedelta(days=int(match["relative"].lower() == "tomorrow"))
            else:
                days = (WEEKDAYS[match["weekday"].lower()] - today.weekday()) % 7
                value = today + timedelta(days=7 if days == 0 and match["next"] else days)
            dates[role].append(value)
        except ValueError:
            result.date_error = f"'{match.group(0)}' is not a valid calendar date. Please use YYYY-MM-DD."

    for role, values in dates.items():
        values = _unique(values)
        if len(values) > 1:
            result.date_error = f"I found more than one {role} date. Please specify one {role} date."
        elif values:
            setattr(result, f"{role}_date", values[0])
    result.pickup_mentioned = result.pickup_mentioned or bool(result.slot_ids)
    return result
