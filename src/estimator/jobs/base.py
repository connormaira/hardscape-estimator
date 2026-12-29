from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_CEILING, Decimal


@dataclass(frozen=True)
class Quantity:
    item: str       # price list item
    unit: str       # unit the price must be in
    amount: Decimal
    working: str    # the arithmetic, in words


def round_up(x: Decimal) -> Decimal:
    return x.to_integral_value(rounding=ROUND_CEILING)
