"""Local PII detection and redaction.

Regex rules for emails, phone numbers, and card-like digit runs that pass the
Luhn check. This is a small local helper, not a compliance tool.
"""

from __future__ import annotations

import re
from typing import Any

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(
    r"(?<![\w])(?:\+\d{1,3}[\s-]?)?(?:\(\d{2,4}\)|\d{2,4})[\s-]\d{3,4}[\s-]\d{3,4}(?![\w])"
)
CARD_RE = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")


def luhn_valid(digits: str) -> bool:
    """True when a digit string passes the Luhn checksum."""
    clean = re.sub(r"\D", "", digits)
    if not 13 <= len(clean) <= 19:
        return False
    total = 0
    parity = len(clean) % 2
    for index, char in enumerate(clean):
        value = int(char)
        if index % 2 == parity:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return total % 10 == 0


def _is_phone(value: str) -> bool:
    digits = re.sub(r"\D", "", value)
    if not 7 <= len(digits) <= 15:
        return False
    # Reject card-like 4-4-4 groupings such as "1234 5678 9012".
    groups = [g for g in re.split(r"[\s-]+", value.strip()) if re.sub(r"\D", "", g)]
    return not (len(groups) == 3 and all(len(re.sub(r"\D", "", g)) == 4 for g in groups))


def _blank_spans(text: str, spans: list[tuple[int, int]]) -> str:
    """Replace matched card spans with spaces so phone rules do not match them."""
    chars = list(text)
    for start, end in spans:
        for index in range(start, end):
            chars[index] = " "
    return "".join(chars)


def detect_pii(text: str) -> dict[str, Any]:
    """Count likely PII items in text without returning the raw values."""
    counts = {"email": 0, "phone": 0, "card": 0}
    samples: list[dict[str, str]] = []
    source = text or ""
    for match in EMAIL_RE.finditer(source):
        counts["email"] += 1
        if len(samples) < 5:
            samples.append({"type": "email", "masked": match.group(0)[:2] + "***@" + match.group(0).split("@", 1)[1]})
    card_spans: list[tuple[int, int]] = []
    for match in CARD_RE.finditer(source):
        if luhn_valid(match.group(0)):
            counts["card"] += 1
            card_spans.append(match.span())
            if len(samples) < 5:
                samples.append({"type": "card", "masked": "****" + re.sub(r"\D", "", match.group(0))[-4:]})
    for match in PHONE_RE.finditer(_blank_spans(source, card_spans)):
        if _is_phone(match.group(0)):
            counts["phone"] += 1
            if len(samples) < 5:
                digits = re.sub(r"\D", "", match.group(0))
                samples.append({"type": "phone", "masked": "***" + digits[-2:]})
    return {
        "found": any(counts.values()),
        "counts": counts,
        "total": sum(counts.values()),
        "samples": samples,
    }


def redact_pii(text: str) -> str:
    """Replace emails, valid card numbers, and phone numbers with tags."""
    if not text:
        return text
    redacted = EMAIL_RE.sub("[email]", text)

    def _replace_card(match: re.Match[str]) -> str:
        return "[card]" if luhn_valid(match.group(0)) else match.group(0)

    redacted = CARD_RE.sub(_replace_card, redacted)

    def _replace_phone(match: re.Match[str]) -> str:
        return "[phone]" if _is_phone(match.group(0)) else match.group(0)

    return PHONE_RE.sub(_replace_phone, redacted)
