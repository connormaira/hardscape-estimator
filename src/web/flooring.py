"""A draft price range for vinyl plank and laminate. Plain arithmetic, no AI.

Low is the job as the homeowner described it. High adds room for rough
measurements and for flattening the whole floor, which nobody can see in a
photo. Only the contractor sees either figure until they approve a range.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, ROUND_HALF_UP, Decimal

from estimator.licensing import GENERAL_LIMIT
from estimator.pricebook import PriceBook
from estimator.stops import Stop

ITEMS = {                           # item -> the unit its price must be in
    "vinyl_plank": "sq ft", "laminate": "sq ft", "install": "sq ft",
    "remove_carpet": "sq ft", "remove_floating": "sq ft", "shoe_molding": "ft",
    "doorway": "each", "stair_step": "each", "appliance": "each",
    "furnished_room": "each", "flatten": "sq ft",
}
MATERIAL = {"vinyl plank": "vinyl_plank", "laminate": "laminate"}
REMOVAL = {"carpet": "remove_carpet", "vinyl plank or laminate": "remove_floating"}


@dataclass(frozen=True)
class Draft:
    low: int
    high: int
    lines: list[dict]               # name, quantity, unit, unit_price, low, high
    includes: list[str]
    valid_until: str


def up(x: Decimal) -> Decimal:
    return x.to_integral_value(rounding=ROUND_CEILING)


def draft(answers: dict, setup: dict, prices: PriceBook, markup_pct: Decimal,
          minimum: Decimal, licenses: list[str], today: date) -> Draft:
    """Assumes questions.reasons() found nothing that needs a person."""
    sqin = sum(Decimal(r["length_in"] * r["width_in"]) for r in answers["rooms"])
    area = sqin / 144
    around = sum(Decimal(2 * (r["length_in"] + r["width_in"])) for r in answers["rooms"]) / 12
    if area > setup["max_area_sqft"]:
        raise Stop("scope", f"{up(area)} sq ft is more than the {setup['max_area_sqft']} sq ft limit for a draft")
    if answers["materials"] == "not sure":
        raise Stop("facts", "who buys the materials isn't settled")
    grow = 1 + setup["measure_margin_pct"] / 100
    waste = 1 + setup["waste_pct"] / 100

    wanted: list[tuple[str, Decimal, Decimal]] = []     # item, low quantity, high quantity
    if answers["materials"] == "the contractor":
        wanted.append((MATERIAL[answers["product"]], up(area * waste), up(area * grow * waste)))
    wanted.append(("install", up(area), up(area * grow)))
    if answers["current"] in REMOVAL:
        wanted.append((REMOVAL[answers["current"]], up(area), up(area * grow)))
    wanted.append(("shoe_molding", up(around), up(around * grow)))
    for item, key in (("doorway", "doorways"), ("stair_step", "steps"),
                      ("appliance", "appliances"), ("furnished_room", "furnished")):
        if answers[key]:
            wanted.append((item, Decimal(answers[key]), Decimal(answers[key])))
    wanted.append(("flatten", Decimal(0), up(area * grow)))

    lines, includes, low, high, until = [], [], Decimal(0), Decimal(0), []
    for item, few, many in wanted:
        p = prices.get(item, ITEMS[item], today)
        until.append(p.valid_until)
        low += few * p.unit_price
        high += many * p.unit_price
        lines.append({"name": p.description, "unit": p.unit, "unit_price": f"{p.unit_price:,.2f}",
                      "quantity": f"{few}" if few == many else f"{few} to {many}",
                      "low": f"{few * p.unit_price:,.2f}", "high": f"{many * p.unit_price:,.2f}"})
        if item != "flatten":
            includes.append(p.description.lower())
    factor = 1 + markup_pct / 100
    low, high = max(low * factor, minimum), max(high * factor, minimum)
    # Cents first, so $2,000.00 exactly doesn't round up to $2,010.
    cents = Decimal("0.01")
    low_r = int((low.quantize(cents, ROUND_HALF_UP) / 10).to_integral_value(ROUND_FLOOR)) * 10
    high_r = int((high.quantize(cents, ROUND_HALF_UP) / 10).to_integral_value(ROUND_CEILING)) * 10
    check_license(high_r, licenses)
    return Draft(low_r, high_r, lines, includes, min(until).isoformat())


def check_license(high: int, licenses: list[str]) -> None:
    """North Carolina, G.S. 87-1. The top of the range is what counts."""
    if high >= GENERAL_LIMIT and not any(x.startswith("gc_") for x in licenses):
        raise Stop("license", "the top of the range reaches $40,000, which needs a general contractor license (G.S. 87-1)")
