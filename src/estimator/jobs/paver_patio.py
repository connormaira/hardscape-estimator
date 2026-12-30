"""A rectangular paver patio on bare or grassy ground."""
from __future__ import annotations

from decimal import Decimal

from .base import Quantity, round_up

NAME = "paver_patio"

# What the customer or contractor must give, and the question if it's missing.
REQUIRED = {
    "length_ft": "How long should the patio be, in feet?",
    "width_ft": "How wide should the patio be, in feet?",
}
LIMITS = {"length_ft": (Decimal(4), Decimal(100)),
          "width_ft": (Decimal(4), Decimal(100))}

# Words that mean these formulas don't apply. Leaving work out can't fix that.
NOT_FOR = {
    r"l[- ]?shaped?|round(?:ed)?|circular|semi[- ]?circ\w*|triang\w*|circle|curved?|oval|kidney|irregular|octagon\w*|hexagon\w*":
        "only rectangular patios can be priced",
    r"(?:[2-9]|two|three|four|several|multiple|both|(?:couple|pair) of) (?:\w+ ){0,2}patios":
        "only one patio can be priced at a time",
    r"stamped|poured|flagstones?|bluestone|travertine|porcelain|slate":
        "only concrete paver patios can be priced",
}

# Contractor settings, with the allowed range. No setting has a hidden default.
SETTINGS = {
    "base_depth_in": (Decimal(4), Decimal(16)),
    "base_overhang_in": (Decimal(0), Decimal(24)),
    "sand_depth_in": (Decimal("0.5"), Decimal(2)),
    "paver_thickness_in": (Decimal(1), Decimal(4)),
    "waste_pct": (Decimal(0), Decimal(30)),
    "joint_sand_sqft_per_bag": (Decimal(5), Decimal(200)),
}


def quantities(f: dict[str, Decimal], s: dict[str, Decimal]) -> list[Quantity]:
    length, width = f["length_ft"], f["width_ft"]
    area = length * width
    over = 2 * s["base_overhang_in"]
    # Kept in square inches so each quantity has one division, at the end.
    # Dividing twice can push an exact whole number up to the next one.
    base_sqin = (length * 12 + over) * (width * 12 + over)
    dig_in = s["base_depth_in"] + s["sand_depth_in"] + s["paver_thickness_in"]

    def cubic_yards(sqin: Decimal, inches: Decimal) -> Decimal:
        return round_up(sqin * inches / 46656)

    grown = f"{base_sqin / 144:.0f} sq ft including the edge allowance"
    return [
        Quantity("excavation", "cu yd", cubic_yards(base_sqin, dig_in),
                 f"{grown} x {dig_in} in deep"),
        Quantity("gravel_base", "cu yd", cubic_yards(base_sqin, s["base_depth_in"]),
                 f"{grown} x {s['base_depth_in']} in deep"),
        Quantity("bedding_sand", "cu yd", cubic_yards(area * 144, s["sand_depth_in"]),
                 f"{area} sq ft x {s['sand_depth_in']} in deep"),
        Quantity("pavers", "sq ft", round_up(area * (100 + s["waste_pct"]) / 100),
                 f"{area} sq ft + {s['waste_pct']}% waste"),
        Quantity("edging", "ft", round_up(2 * (length + width)),
                 f"2 x ({length} + {width}) ft"),
        Quantity("joint_sand", "bag", round_up(area / s["joint_sand_sqft_per_bag"]),
                 f"{area} sq ft / {s['joint_sand_sqft_per_bag']} sq ft per bag"),
        Quantity("labor", "sq ft", round_up(area), f"{length} x {width} ft"),
    ]
