"""What the job includes. Unsupported work stops the estimate unless the
contractor has explicitly left it out, and then it is printed as left out.

The word scan runs on the customer's message itself, so work the model
overlooks is still caught. It has no sense of context: "no lights needed"
stops too, and the contractor clears it.
"""
from __future__ import annotations

import re

from .facts import quote_in_message
from .stops import Stop

OTHER = "other"
CATEGORIES = {
    "gas": r"gas|propane|gas ?lines?",
    "electrical": r"electric\w*|wir(?:e|es|ing)|outlets?|lights|lighting|lamp\w*|"
                  r"(?:voltage|flood|porch|post|led|solar)[- ]?light|hot[- ]?tubs?",
    "plumbing": r"plumb\w*|water[- ]?lines?|sinks?|sewers?|irrigation|sprinklers?",
    "retaining_wall": r"retaining|walls?",
    "steps": r"steps?|stairs?|staircase",
    "fire_feature": r"fire[- ]?(?:pits?|places?|bowls?|tables?)",
    "outdoor_kitchen": r"kitchens?|grill(?:s| island)?|bbqs?|barbe[cq]ues?",
    "walkway": r"walk[- ]?ways?|paths?|pathways?",
    "driveway": r"driveways?|aprons?",
    "drainage": r"drain\w*|flood\w*|standing water|pudd\w*",
    "demolition": r"demo\w*|remove|removal|tear(?:ing)? (?:out|up)|rip(?:ping)? (?:out|up)|"
                  r"replac\w*|existing (?:patio|concrete)|slabs?|haul\w*|get rid of|"
                  r"(?:tak|break|pull)(?:e|ing)? (?:out|up)",
    "grading": r"slop(?:e|es|ed|ing)|hills?|hillside|steep|uneven|grading|level(?:ed|ing)",
    "pool": r"pools?",
    "structure": r"pergolas?|roof\w*|covered|gazebos?|decks?|pavilions?",
    "bathroom": r"bath\w*|showers?",
}
_PATTERNS = {c: re.compile(rf"\b(?:{p})\b", re.IGNORECASE)
             for c, p in CATEGORIES.items()}


# Work a customer can take back in a later message. The rest describes the site
# (a slope, an old slab, a wall that may hold up ground), so changing the
# customer's mind doesn't make it go away, and a person has to look.
DROPPABLE = {"gas", "electrical", "plumbing", "fire_feature", "outdoor_kitchen",
             "walkway", "driveway"}


def hits(message: str) -> list[tuple[str, int, int]]:
    """Every (category, start, end) the word scan finds."""
    return [(c, m.start(), m.end()) for c, p in _PATTERNS.items()
            for m in p.finditer(message)]


def not_for(message: str, patterns: dict[str, str]) -> None:
    for pattern, why in patterns.items():
        m = re.search(rf"\b(?:{pattern})\b", message, re.IGNORECASE)
        if m:
            raise Stop("scope", f"{why} ({m.group(0)!r})")


def scan(message: str) -> dict[str, str]:
    """Category -> the first matching word in the message."""
    found = {}
    for category, pattern in _PATTERNS.items():
        m = pattern.search(message)
        if m:
            found[category] = m.group(0)
    return found


def check(message: str, work_items: list[dict], supported: str,
          excluded: list[str], patterns: dict[str, str]) -> list[str]:
    """Return the work left out by the contractor, or raise Stop."""
    unknown = sorted(set(excluded) - set(CATEGORIES))
    if unknown:
        raise Stop("scope", f"unknown work to leave out: {unknown}")
    not_for(message, patterns)
    found = scan(message)
    asked_for_supported = False
    for item in work_items:
        category, quote = item["category"], item["quote"]
        if not quote_in_message(quote, message):
            raise Stop("scope", f"the quote {quote!r} is not in the message")
        if category == supported:
            asked_for_supported = True
        elif category in CATEGORIES:
            found.setdefault(category, quote)
        else:
            raise Stop("scope", f"work this tool doesn't know: {quote!r}")
    if not asked_for_supported:
        raise Stop("scope", f"the message doesn't ask for a {supported.replace('_', ' ')}")
    left = {c: q for c, q in found.items() if c not in excluded}
    if left:
        what = "; ".join(f"{c.replace('_', ' ')} ({q!r})" for c, q in sorted(left.items()))
        raise Stop("scope", f"the job may include work this tool can't price: {what}")
    return sorted(excluded)
