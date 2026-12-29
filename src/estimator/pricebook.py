"""The contractor's price list. A price without a source, a date and a unit
is not a price."""
from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from pathlib import Path

from .facts import to_decimal
from .stops import Stop

COLUMNS = ["item", "description", "unit", "unit_price", "source", "priced_on",
           "valid_until"]


@dataclass(frozen=True)
class Price:
    item: str
    description: str
    unit: str
    unit_price: Decimal
    source: str
    priced_on: date
    valid_until: date


def _date(raw: str, what: str) -> date:
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise Stop("price", f"{what}: {raw!r} is not a date (YYYY-MM-DD)") from None


class PriceBook:
    def __init__(self, prices: list[Price]):
        self._by_item: dict[str, Price] = {}
        for p in prices:
            if p.item in self._by_item:
                raise Stop("price", f"{p.item} is listed twice in the price list")
            self._by_item[p.item] = p

    @classmethod
    def load(cls, path: Path) -> "PriceBook":
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != COLUMNS:
                raise Stop("price", f"price list columns must be {COLUMNS}")
            prices = []
            for n, row in enumerate(reader, start=2):
                if None in row or any(not (v or "").strip() for v in row.values()):
                    raise Stop("price", f"price list line {n} is incomplete")
                price = to_decimal(row["unit_price"], f"price list line {n}", "price")
                if price <= 0:
                    raise Stop("price", f"price list line {n}: price must be above zero")
                prices.append(Price(
                    row["item"], row["description"], row["unit"], price,
                    row["source"], _date(row["priced_on"], f"line {n}"),
                    _date(row["valid_until"], f"line {n}")))
        return cls(prices)

    def get(self, item: str, unit: str, today: date) -> Price:
        p = self._by_item.get(item)
        if p is None:
            raise Stop("price", f"no price for {item!r} in the price list")
        if p.unit != unit:
            raise Stop("price", f"{item!r} is priced per {p.unit}, "
                                f"but the job needs it per {unit}")
        if p.priced_on > today:
            raise Stop("price", f"the price for {item!r} is dated in the future")
        if today > p.valid_until:
            raise Stop("price", f"the price for {item!r} expired on {p.valid_until}")
        return p
