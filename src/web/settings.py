"""One JSON file per contractor. A file with a mistake is refused by name; the
others keep working. Prices have a second lock: see pricing_blocks()."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from pathlib import Path

from estimator.facts import to_decimal
from estimator.licensing import LICENSES
from estimator.pricebook import COLUMNS, Price, PriceBook
from estimator.stops import Stop

from . import flooring
from .questions import JOBS, BadAnswer, clean

FINISHED_JOBS_NEEDED = 3
_ID = re.compile(r"[a-z0-9][a-z0-9-]{1,40}")
_EMAIL = re.compile(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+")
TEXTS = ("name", "email", "phone", "area", "reply_promise")
KEYS = {"id", *TEXTS, "jobs", "licenses", "flooring"}
PRICING_KEYS = {"on", "markup_pct", "minimum_charge", "tax_note", "waste_pct", "measure_margin_pct",
                "max_area_sqft", "prices", "finished_jobs"}


class BadSettings(ValueError):
    pass


@dataclass(frozen=True)
class Contractor:
    id: str
    name: str
    email: str
    phone: str
    area: str
    reply_promise: str
    jobs: tuple[str, ...]
    licenses: tuple[str, ...]
    flooring: dict = field(default_factory=dict)


def is_email(text: str) -> bool:
    return len(text) <= 200 and bool(_EMAIL.fullmatch(text))


def parse(raw: object) -> Contractor:
    if not isinstance(raw, dict):
        raise BadSettings("the file must hold one contractor")
    unknown = sorted(set(raw) - KEYS)
    if unknown:
        raise BadSettings(f"unknown setting: {unknown}")
    if not isinstance(raw.get("id"), str) or not _ID.fullmatch(raw["id"]):
        raise BadSettings("id must be lowercase letters, digits and dashes")
    for key in TEXTS:
        if not isinstance(raw.get(key), str) or not raw[key].strip() or "\n" in raw[key]:
            raise BadSettings(f"{key} is missing")
    if not is_email(raw["email"]):
        raise BadSettings("email is not an email address")
    jobs, licenses = raw.get("jobs"), raw.get("licenses")
    if not isinstance(jobs, list) or not jobs or any(j not in JOBS for j in jobs):
        raise BadSettings(f"jobs must be a list from {sorted(JOBS)}")
    if not isinstance(licenses, list) or any(x not in LICENSES for x in licenses):
        raise BadSettings(f"licenses must be a list from {sorted(LICENSES)}; use [] for none")
    pricing = raw.get("flooring", {})
    if not isinstance(pricing, dict) or set(pricing) - PRICING_KEYS:
        raise BadSettings(f"flooring may only hold {sorted(PRICING_KEYS)}")
    return Contractor(raw["id"], *(raw[k].strip() for k in TEXTS), tuple(jobs), tuple(licenses), pricing)


def load_all(folder: Path) -> tuple[dict[str, Contractor], list[str]]:
    """Every usable contractor, and what is wrong with the rest."""
    good: dict[str, Contractor] = {}
    problems = []
    for path in sorted(folder.glob("*.json")):
        try:
            c = parse(json.loads(path.read_text(encoding="utf-8")))
            if c.id in good:
                raise BadSettings(f"id {c.id!r} is used twice")
            good[c.id] = c
        except (ValueError, OSError) as e:
            problems.append(f"{path.name}: {e}")
    return good, problems


def _number(raw: dict, key: str, low: int, high: int) -> Decimal:
    if key not in raw:
        raise Stop("settings", f"{key} is missing")
    value = to_decimal(raw[key], key, "settings")
    if not low <= value <= high:
        raise Stop("settings", f"{key} is outside {low} to {high}")
    return value


def _prices(rows: object) -> PriceBook:
    if not isinstance(rows, list) or not rows:
        raise Stop("price", "there are no prices yet")
    out = []
    for n, r in enumerate(rows, 1):
        if not isinstance(r, dict) or set(r) != set(COLUMNS) or any(not isinstance(v, str) or not v.strip() for v in r.values()):
            raise Stop("price", f"price {n} must fill in {COLUMNS}, all as text")
        value = to_decimal(r["unit_price"], f"price {n}", "price")
        if value <= 0:
            raise Stop("price", f"price {n} must be above zero")
        try:
            days = [date.fromisoformat(r[k]) for k in ("priced_on", "valid_until")]
        except ValueError:
            raise Stop("price", f"price {n} has a date that isn't YYYY-MM-DD") from None
        out.append(Price(r["item"], r["description"], r["unit"], value, r["source"], *days))
    return PriceBook(out)


def draft_flooring(c: Contractor, answers: dict, today: date) -> flooring.Draft:
    """The arithmetic alone. Callers check pricing_blocks() first."""
    p = c.flooring
    setup = {"waste_pct": _number(p, "waste_pct", 0, 30),
             "measure_margin_pct": _number(p, "measure_margin_pct", 0, 50),
             "max_area_sqft": _number(p, "max_area_sqft", 1, 10000)}
    return flooring.draft(answers, setup, _prices(p.get("prices")), _number(p, "markup_pct", 0, 200),
                          _number(p, "minimum_charge", 1, 100000), list(c.licenses), today)


def check_finished_jobs(c: Contractor, today: date) -> list[str]:
    """Run the contractor's finished jobs through the tool. Returns what is wrong."""
    jobs = c.flooring.get("finished_jobs", [])
    if not isinstance(jobs, list) or len(jobs) < FINISHED_JOBS_NEEDED:
        return [f"needs {FINISHED_JOBS_NEEDED} finished flooring jobs to check against"]
    wrong, seen = [], []
    for n, j in enumerate(jobs, 1):
        try:
            answers = clean(JOBS["flooring"], j["answers"])
            actual = to_decimal(j["final_price"], "final_price", "settings")
            d = draft_flooring(c, answers, today)
        except (KeyError, TypeError) as e:
            wrong.append(f"finished job {n} is incomplete ({e})")
            continue
        except (BadAnswer, Stop) as e:
            wrong.append(f"finished job {n}: {e}")
            continue
        if answers in seen:
            wrong.append(f"finished job {n} repeats an earlier one")
        seen.append(answers)
        if not d.low <= actual <= d.high:
            wrong.append(f"finished job {n} cost ${actual:,.0f}, outside the tool's ${d.low:,} to ${d.high:,}")
    return wrong


def pricing_blocks(c: Contractor, today: date) -> list[str]:
    """Why flooring prices are off. Empty means they are on."""
    if c.flooring.get("on") is not True:
        return ["flooring prices are switched off"]
    if not isinstance(c.flooring.get("tax_note"), str) or not c.flooring["tax_note"].strip():
        return ["tax_note is missing: say whether sales tax is included"]
    return check_finished_jobs(c, today)
