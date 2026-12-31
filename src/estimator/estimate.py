"""Checks run in order; the first failure ends the job with no price."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from . import facts as F
from . import licensing, scope
from .jobs import JOB_TYPES
from .pricebook import Price, PriceBook
from .stops import NeedsInfo, Stop

CENT = Decimal("0.01")
GROUND_OK = {"bare", "grass"}


def money(x: Decimal) -> Decimal:
    return x.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Line:
    price: Price
    amount: Decimal
    working: str

    @property
    def cost(self) -> Decimal:
        return money(self.amount * self.price.unit_price)


@dataclass(frozen=True)
class Estimate:
    job_type: str
    facts: dict[str, F.Fact]
    lines: list[Line]
    markup_pct: Decimal
    excluded: list[str]
    site_visited: bool
    today: date

    @property
    def subtotal(self) -> Decimal:
        return sum((x.cost for x in self.lines), Decimal(0))

    @property
    def markup(self) -> Decimal:
        return money(self.subtotal * self.markup_pct / 100)

    @property
    def total(self) -> Decimal:
        return self.subtotal + self.markup

    @property
    def valid_until(self) -> date:
        return min(x.price.valid_until for x in self.lines)


def _settings(raw: dict[str, Any], limits: dict) -> dict[str, Decimal]:
    out = {}
    for name, (low, high) in limits.items():
        if name not in raw:
            raise Stop("settings", f"the contractor setting {name!r} is missing")
        value = F.to_decimal(raw[name], name, "settings")
        if not low <= value <= high:
            raise Stop("settings", f"{name} = {value} is outside {low} to {high}")
        out[name] = value
    return out


def build(message: str, reading: dict, contractor: dict, profile: dict,
          prices: PriceBook, today: date) -> Estimate:
    """message     the customer's words
    reading     what was read from it: {"work_items": [...], "measurements": [...]}
    contractor  the contractor's entries for this job
    profile     the contractor's standing settings and licenses
    """
    job = JOB_TYPES.get(profile.get("job_type", ""))
    if job is None:
        raise Stop("scope", f"unknown job type {profile.get('job_type')!r}")

    excluded = scope.check(message, reading["work_items"], job.NAME,
                           contractor.get("excluded_work", []), job.NOT_FOR)

    typed = contractor.get("measurements", {})
    unknown = sorted(set(typed) - set(job.REQUIRED))
    if unknown:
        raise Stop("facts", f"unknown measurement: {unknown}")
    found = [F.contractor_fact(k, v) for k, v in typed.items()]
    questions: list[str] = []
    for m in reading["measurements"]:
        if m["field"] not in job.REQUIRED:
            raise Stop("facts", f"unknown measurement {m['field']!r}")
        if m["field"] in typed:
            continue  # the contractor's own measurement replaces it
        try:
            found.append(F.customer_fact(m["field"], m["value"], m["quote"], message))
        except NeedsInfo as e:
            questions += e.questions
    try:
        F.check_shared_quotes(found)
        merged = F.merge(found)
    except NeedsInfo as e:
        merged, questions = {}, questions + e.questions
    if not questions:
        questions = [q for k, q in job.REQUIRED.items() if k not in merged]
    if contractor.get("ground") is None:
        questions.append("What is there now: bare ground, grass, or something else?")
    if contractor.get("prior_12mo_usd") is None:
        questions.append("Contractor: how much other work have you done at this "
                         "address in the past 12 months, in dollars? Enter 0 for none.")
    if questions:
        raise NeedsInfo(list(dict.fromkeys(questions)))
    return price(merged, excluded, contractor, profile, prices, today)


def price(merged: dict[str, F.Fact], excluded: list[str], contractor: dict,
          profile: dict, prices: PriceBook, today: date) -> Estimate:
    """The checks after the facts are settled: ground, limits, settings, prices, license."""
    job = JOB_TYPES[profile["job_type"]]
    if contractor["ground"] not in GROUND_OK:
        raise Stop("scope", f"ground is {contractor['ground']!r}; "
                            "removing what's there isn't priced yet")
    for name, (low, high) in job.LIMITS.items():
        if not low <= merged[name].value <= high:
            raise Stop("facts", f"{F.label(name)} of {merged[name].value} ft is "
                                f"outside {low} to {high} ft")

    settings = _settings(profile.get("settings", {}), job.SETTINGS)
    markup = _settings(profile, {"markup_pct": (Decimal(0), Decimal(100))})["markup_pct"]
    if "licenses" not in profile:
        raise Stop("license", "the contractor's licenses are not listed; use [] for none")

    values = {k: f.value for k, f in merged.items()}
    lines = [Line(prices.get(q.item, q.unit, today), q.amount, q.working)
             for q in job.quantities(values, settings)]
    est = Estimate(job.NAME, merged, lines, markup, excluded,
                   contractor.get("site_visited") is True, today)
    licensing.check(est.total, F.to_decimal(contractor["prior_12mo_usd"], "earlier work",
                                             "license"),
                    profile["licenses"])
    return est
