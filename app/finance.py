"""Pure financial helpers (validation and money rounding)."""
import re
from datetime import date
from decimal import Decimal, ROUND_HALF_UP

PAYMENT_METHODS = {"especes", "virement", "carte", "cheque"}


def round_money(value) -> float:
    return float(Decimal(str(value)).quantize(Decimal("0.01"),
                                                rounding=ROUND_HALF_UP))


def valid_month(month: str) -> bool:
    return bool(re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", month or ""))


def valid_date(value: str) -> bool:
    try:
        date.fromisoformat(str(value)[:10])
        return True
    except (TypeError, ValueError):
        return False
