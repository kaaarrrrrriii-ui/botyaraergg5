from __future__ import annotations

import re
from datetime import datetime

PHONE_RE = re.compile(r"^\+?\d{10,15}$")


def normalize_phone(phone: str) -> str | None:
    clean = (
        phone.strip()
        .replace(" ", "")
        .replace("-", "")
        .replace("(", "")
        .replace(")", "")
    )
    if clean.startswith("8") and len(clean) == 11 and clean.isdigit():
        clean = f"+7{clean[1:]}"
    if clean.isdigit():
        clean = f"+{clean}"
    if PHONE_RE.match(clean):
        return clean
    return None


def parse_slot_datetime(value: str) -> datetime | None:
    try:
        return datetime.strptime(value.strip(), "%d.%m.%Y %H:%M")
    except ValueError:
        return None
