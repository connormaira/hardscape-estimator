"""Job facts, each tied to where it came from.

A fact from the customer must quote the customer's message word for word, and
its number must appear in that quote. A fact from the contractor is typed in
by the contractor. Nothing else is accepted.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from .stops import NeedsInfo, Stop

CUSTOMER = "customer"
CONTRACTOR = "contractor"

# Units other than feet. "16 yards" must never be read as 16 feet.
_OTHER_UNITS = re.compile(
    r"\d\s*-?\s*(?:m|cm|mm|yds?|yards?|in\.|inch(?:es)?|\"|\u201d|\u2033)(?![a-z])"
    r"|\d\s*in\s*(?:x|by|,|$)"
    r"|\b(?:met(?:er|re)s?|inches|yards)\b",
    re.IGNORECASE,
)
_RANGE = re.compile(r"\bbetween\s+\d|\d\s*(?:ft|feet|')?\s*(?:-|\u2013|\u2014|\bto\b|\bor\b)\s*\d",
                    re.IGNORECASE)
# "16½", "16 1/2", "16 and a half", "16' 6": reading these as 16 prices the
# wrong patio, so a person confirms them.
_FEET = r"(?:ft\.?|feet|foot|['\u2019\u2032])"
_PART_FEET = re.compile(
    rf"[\u00bc-\u00be\u2150-\u215e]|\d\s*[/\u2044]\s*\d|\d\s*{_FEET}\s*\d"
    rf"|\d\s*{_FEET}?\s*(?:and|&)\s+(?:a|one|three)[\s-]+(?:half|third|quarter)",
    re.IGNORECASE)
# "up to 16x20" and "not 16x20" give a limit, not a size.
_NOT_A_SIZE = re.compile(
    r"\b(?:not|up to|at (?:least|most)|(?:no )?(?:more|less|bigger|smaller|larger|"
    r"longer|wider) than|max(?:imum)?|min(?:imum)?)(?: of)?\s+(?:a |an )?\d", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\d.,])\d+(?:,\d{3})*(?:\.\d+)?(?![\d])")


@dataclass(frozen=True)
class Fact:
    field: str
    value: Decimal
    source: str       # CUSTOMER or CONTRACTOR
    quote: str = ""   # the customer's exact words, when source is CUSTOMER


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def quote_in_message(quote: str, message: str) -> bool:
    q = squash(quote)
    return bool(q) and q in squash(message)


def in_context(quote: str, message: str, reach: int = 8) -> list[str]:
    """Each place the quote appears, with a little text either side, so a
    trimmed quote can't hide "meters" or the other half of a range."""
    q, msg, out, at = squash(quote), squash(message), [], -1
    while (at := msg.find(q, at + 1)) != -1:
        end = at + len(q)
        cut_number = (at > 0 and msg[at - 1] in "0123456789.," and q[0].isdigit()) or (
            q[-1].isdigit() and re.match(r"[.,]?\d", msg[end:]) is not None)
        if cut_number:
            raise Stop("facts", f"the quote {quote!r} cuts a number in half")
        out.append(msg[max(0, at - reach):end + reach])
    return out


def numbers_in(quote: str) -> list[Decimal]:
    return [Decimal(n.replace(",", "")) for n in _NUMBER.findall(quote)]


def to_decimal(raw: object, what: str, gate: str = "facts") -> Decimal:
    if isinstance(raw, (bool, float)):
        raise Stop(gate, f"{what}: write the number as text, got {raw!r}")
    try:
        d = Decimal(str(raw).strip())
    except InvalidOperation:
        raise Stop(gate, f"{what}: {raw!r} is not a number") from None
    if not d.is_finite():
        raise Stop(gate, f"{what}: {raw!r} is not a number")
    return d


def customer_fact(field: str, raw: str, quote: str, message: str) -> Fact:
    """Build a measurement in feet from the customer's own words."""
    if not quote_in_message(quote, message):
        raise Stop("facts", f"{field}: the quote {quote!r} is not in the message")
    nearby = in_context(quote, message)
    if any(_OTHER_UNITS.search(t) for t in nearby):
        raise NeedsInfo([f"Please confirm the {label(field)} in feet."])
    wider = in_context(quote, message, 20)
    if any(_PART_FEET.search(t) for t in wider):
        raise NeedsInfo([f"Please confirm the {label(field)} in feet and inches."])
    if any(_RANGE.search(t) for t in nearby) or any(_NOT_A_SIZE.search(t) for t in wider):
        raise NeedsInfo([f"Which exact {label(field)} should we use, in feet?"])
    try:
        value = to_decimal(raw, field)
    except Stop:  # "sixteen", "about 16": a person should confirm it
        raise NeedsInfo([f"Please confirm the {label(field)} in feet."]) from None
    if value not in numbers_in(quote):
        raise Stop("facts", f"{field}: {value} does not appear in {quote!r}")
    return Fact(field, value, CUSTOMER, squash(quote))


def contractor_fact(field: str, raw: object) -> Fact:
    return Fact(field, to_decimal(raw, field), CONTRACTOR)


def label(field: str) -> str:
    return field.removesuffix("_ft").replace("_", " ")


def check_shared_quotes(facts: list[Fact]) -> None:
    """"16x20" gives one 16 and one 20. It can't supply 16 twice."""
    used: dict[str, Counter] = {}
    for f in facts:
        if f.source == CUSTOMER:
            used.setdefault(f.quote, Counter())[f.value] += 1
    for quote, values in used.items():
        if values - Counter(numbers_in(quote)):
            raise NeedsInfo([f"Please confirm the length and width in feet. "
                             f"The message says {quote!r}."])


def merge(facts: list[Fact]) -> dict[str, Fact]:
    """One value per field. The contractor's entry wins over the customer's.
    Two different customer values for one field are a question, not a guess."""
    out: dict[str, Fact] = {}
    for f in facts:
        old = out.get(f.field)
        if old is None or (old.source == CUSTOMER and f.source == CONTRACTOR):
            out[f.field] = f
        elif old.source == f.source and old.value != f.value:
            raise NeedsInfo([f"We have two values for the {label(f.field)} "
                             f"({old.value} and {f.value}). Which is right?"])
    return out
