import re


def normalize_uzbek_phone(value: str) -> str:
    """Return an Uzbek phone number in +998XXXXXXXXX form or raise ValueError."""
    digits = re.sub(r"\D", "", value)
    if len(digits) == 9:
        digits = "998" + digits
    elif len(digits) == 10 and digits.startswith("0"):
        digits = "998" + digits[1:]
    if len(digits) != 12 or not digits.startswith("998"):
        raise ValueError("invalid_uzbek_phone")
    return "+" + digits
