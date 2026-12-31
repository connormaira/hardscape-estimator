"""A back-and-forth with one homeowner, decided by code one message at a time.

The model reads each new message. This module decides what it means:

- An answer to a question fills a blank.
- A changed size, or work taken back, is repeated to the customer and needs a
  yes before there is any price.
- Work we can't price is asked about once: leave it out, or talk to a person?
- After two rounds of questions, or anything it can't place, a person takes over.

The whole state is rebuilt from the messages and their readings, so a saved
conversation always replays to the same result.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from . import estimate, scope
from . import facts as F
from .jobs import JOB_TYPES
from .pricebook import PriceBook
from .read_message import well_formed_turn
from .stops import NeedsInfo, Readback, Stop

# One phrase can be read as two kinds of work: "gas fire pit" is a fire feature and
# gas. Dropping the fire pit drops its gas too, but not a gas line asked for apart.
_PART_OF_OTHER_WORK = {"gas", "electrical", "plumbing"}

MAX_QUESTIONS = 2
MAX_READBACKS = 2
MAX_QUOTE_WORDS = 5

GROUND_QUESTION = "What is there now: bare ground, grass, or something else?"
_GROUND_WORDS = {
    "grass": re.compile(r"\b(?:grass\w*|lawn|sod)\b", re.IGNORECASE),
    "bare": re.compile(r"\b(?:bare|dirt|soil|mud\w*)\b", re.IGNORECASE),
}
_NOT_REAL_GRASS = re.compile(r"\b(?:artificial|fake|synthetic|no|not|isn'?t)\b", re.IGNORECASE)

# The whole message must be a yes. "Yes, but make it 14 wide" is not one.
_YES = re.compile(
    r"(?:(?:yes|yep|yeah|yup|correct|right|perfect|ok(?:ay)?|sure|please|thanks|thank you|"
    r"exactly|that(?:'s| is|s)? (?:right|correct|it|works|fine)|(?:looks|sounds) (?:good|right|great))"
    r"[\s,.!]*)+", re.IGNORECASE)
_ONLY_POLITE = re.compile(r"(?:(?:please|thanks|thank you)[\s,.!]*)+", re.IGNORECASE)
_NO = re.compile(r"(?:no|nope|nah|not (?:quite|right)|that(?:'s| is|s)? (?:wrong|not right))[\s,.!]*"
                 r"(?:thanks|thank you)?[\s,.!]*", re.IGNORECASE)
_DROP = re.compile(
    r"\b(?:skip|forget|drop|scrap|cancel|leave|without|never ?mind|lose|ditch|no longer|no|not|"
    r"(?:do not|don'?t|won'?t) (?:need|want))\b", re.IGNORECASE)
_KEEP = re.compile(r"\b(?:do not|don'?t|never|not) (?:skip|forget|drop|scrap|cancel|leave|lose|ditch)\b",
                   re.IGNORECASE)
_SIZE = re.compile(r"\d+(?:\.\d+)?\s*(?:ft|feet|foot|')?\s*(?:x|by)\s*\d+(?:\.\d+)?", re.IGNORECASE)


@dataclass
class Item:
    """Work we can't price, and the words that asked for it."""
    category: str
    words: str
    message: int
    left_out: bool = False
    phrase: str = ""        # their exact words, when they name one thing only


@dataclass
class Turn:
    """What to do after one message. `result` is an Estimate, or the Stop that
    says what to ask, repeat back or hand over."""
    message: int
    kind: str               # "estimate", "questions", "readback" or "handover"
    result: Any
    notes: list[str] = field(default_factory=list)   # for the contractor only


def is_yes(text: str) -> bool:
    text = F.squash(text).replace("\u2019", "'")
    return bool(_YES.fullmatch(text)) and not _ONLY_POLITE.fullmatch(text)


def is_no(text: str) -> bool:
    return bool(_NO.fullmatch(F.squash(text).replace("\u2019", "'")))


class Conversation:
    def __init__(self, contractor: dict, profile: dict, prices: PriceBook, today: date):
        self.job = JOB_TYPES.get(profile.get("job_type", ""))
        if self.job is None:
            raise Stop("scope", f"unknown job type {profile.get('job_type')!r}")
        self.contractor, self.profile = contractor, profile
        self.prices, self.today = prices, today
        self.excluded = list(contractor.get("excluded_work", []))
        unknown = sorted(set(self.excluded) - set(scope.CATEGORIES))
        if unknown:
            raise Stop("scope", f"unknown work to leave out: {unknown}")
        typed = contractor.get("measurements", {})
        unknown = sorted(set(typed) - set(self.job.REQUIRED))
        if unknown:
            raise Stop("facts", f"unknown measurement: {unknown}")
        self.facts = {k: F.contractor_fact(k, v) for k, v in typed.items()}
        self.ground: str | None = contractor.get("ground")
        self.said_in: dict[str, int] = {}        # field -> message it came from
        self.unclear: dict[str, str] = {}        # field -> question to ask again
        self.items: list[Item] = []
        self.changes: list[str] = []             # what a yes would confirm
        self.messages: list[str] = []
        self.turns: list[Turn] = []
        self.asked: list[str] = []
        self.asked_items: list[Item] = []
        self.wants_job = False
        self.questions = self.readbacks = 0

    # --- the one entry point ----------------------------------------------

    @property
    def closed(self) -> bool:
        return bool(self.turns) and self.turns[-1].kind == "handover"

    def needs_reading(self, text: str) -> bool:
        """A plain yes or no is settled by code, with no model call."""
        return not (self.turns and (is_yes(text) or is_no(text)))

    def add(self, text: str, reading: dict | None = None) -> Turn:
        if self.closed:
            raise ValueError("a person has taken over this conversation")
        self.messages.append(text)
        n = len(self.messages) - 1
        notes: list[str] = []
        try:
            if n and "?" in text:
                notes.append("The customer may have asked something. Read their message before replying.")
            if not self.needs_reading(text):
                self._yes_or_no(is_yes(text))
            elif reading is None or not well_formed_turn(reading, self.job.NAME):
                raise Stop("reading", "the message has no usable reading")
            else:
                self._take(n, text, reading)
            result, kind = self._decide(), "estimate"
        except NeedsInfo as s:
            result, kind = s, "questions"
        except Readback as s:
            result, kind = s, "readback"
        except Stop as s:
            result, kind = s, "handover"
        self.asked = (result.questions if kind == "questions" else
                      ["Is this right? " + "; ".join(result.lines)] if kind == "readback" else [])
        turn = Turn(n, kind, result, notes)
        self.turns.append(turn)
        return turn

    # --- taking in a message ----------------------------------------------

    def _yes_or_no(self, yes: bool) -> None:
        last = self.turns[-1].kind
        if last == "readback":
            if not yes:
                raise Stop("facts", "the customer said our summary is wrong but not what to change")
            self.changes = []
        elif last == "questions" and self.asked_items and len(self.asked) == 1:
            # The only question was whether to leave this work out.
            if not yes:
                raise Stop("scope", "the customer wants work this tool can't price: "
                                    + ", ".join(i.words for i in self.asked_items))
            for item in self.asked_items:
                item.left_out = True
        elif last == "estimate":
            raise Stop("facts", "the customer answered the price; a person should take it from here")
        # Otherwise a bare yes answers nothing, so the questions are asked again.

    def _take(self, n: int, text: str, reading: dict) -> None:
        scope.not_for(text, self.job.NOT_FOR)
        found = self._take_work(n, text, reading["work"])
        found |= self._take_sizes(n, text, reading["measurements"])
        found |= self._take_ground(n, text, reading["ground"])
        if not self.wants_job:
            raise Stop("scope", f"the message doesn't ask for a {self.job.NAME.replace('_', ' ')}")
        if n and not found:
            raise Stop("reading", "the message says something this tool can't place")

    def _take_work(self, n: int, text: str, work: list[dict]) -> bool:
        spans: list[tuple[int, int]] = []        # words already covered by an item or a drop
        dropped: set[str] = set()
        new: list[Item] = []
        for w in work:
            category, quote = w["category"], w["quote"]
            if not F.quote_in_message(quote, text):
                raise Stop("scope", f"the quote {quote!r} is not in the message")
            if category == scope.OTHER:
                raise Stop("scope", f"work this tool doesn't know: {quote!r}")
            at = text.find(quote)
            narrow = (at >= 0 and len(quote.split()) <= MAX_QUOTE_WORDS
                      and not re.search(r",|&|\+|\b(?:and|with|plus|or)\b", quote, re.IGNORECASE))
            if w["action"] == "drop":
                if category == self.job.NAME:
                    raise Stop("scope", "the customer no longer wants the patio")
                if not self._really_drops(text, quote):
                    raise Stop("scope", f"it isn't clear whether to leave out {quote!r}")
                dropped.add(category)
                if narrow:
                    spans.append((at, at + len(quote)))
            elif category == self.job.NAME:
                self.wants_job = True
            else:
                new.append(Item(category, quote if narrow else category.replace("_", " "), n,
                                phrase=quote if narrow else ""))
                if narrow:
                    spans.append((at, at + len(quote)))
        # The word scan catches work the model overlooked.
        for category, start, end in scope.hits(text):
            if category in dropped or any(a <= start and end <= b for a, b in spans):
                continue
            if category not in {i.category for i in new}:
                new.append(Item(category, text[start:end].lower(), n))
        new = [i for i in new if i.category not in self.excluded]
        fixed = [i for i in new if i.category not in scope.DROPPABLE]
        if fixed:
            raise Stop("scope", "the job may include work this tool can't price: "
                                + ", ".join(repr(i.words) for i in fixed))
        # Asked whether to leave it out, they named it again without dropping it.
        again = {i.category for i in new} & {i.category for i in self.asked_items}
        if n and self.turns[-1].kind == "questions" and again:
            raise Stop("scope", "the customer wants work this tool can't price: "
                                + ", ".join(i.words for i in new if i.category in again))
        for category in sorted(dropped - set(self.excluded)):
            old = [i for i in self.items if i.category == category and not i.left_out]
            if not old and not any(i.category == category for i in self.items):
                old = [Item(category, category.replace("_", " "), n)]
                self.items += old
            phrases = {(i.message, i.phrase) for i in old if i.phrase}
            if category not in _PART_OF_OTHER_WORK:
                old += [i for i in self.items if not i.left_out and i not in old
                        and i.category in _PART_OF_OTHER_WORK and (i.message, i.phrase) in phrases]
            for item in old:
                item.left_out = True
                self._change(f"drop:{item.words}")
        wanted = {i.category for i in new}      # a change back to wanting it
        self.items = [i for i in self.items if i.category not in wanted] + new
        return bool(work or new or dropped)

    @staticmethod
    def _really_drops(text: str, quote: str) -> bool:
        at = text.find(quote)
        nearby = text[max(0, at - 25):at + len(quote)] if at >= 0 else quote
        nearby = re.split(r"[.!?;\n]", nearby[:-1])[-1] + nearby[-1:]
        return bool(_DROP.search(nearby)) and not _KEEP.search(nearby)

    def _take_sizes(self, n: int, text: str, measurements: list[dict]) -> bool:
        fresh: list[F.Fact] = []
        typed = self.contractor.get("measurements", {})
        for m in measurements:
            name = m["field"]
            if name in typed:
                # Your own measurement wins over their first guess, but a later
                # message with a different size may be a change of plan.
                if n and F.numbers_in(m["value"]) != [self.facts[name].value]:
                    raise Stop("facts", f"the customer's {F.label(name)} differs from yours: "
                                        f"{m['quote']!r}")
                continue
            try:
                fresh.append(F.customer_fact(name, m["value"], m["quote"], text))
            except NeedsInfo as e:
                self.unclear[name] = e.questions[0]
        try:
            F.check_shared_quotes(fresh)
            merged = F.merge(fresh)
        except NeedsInfo as e:
            for f in fresh:
                self.unclear[f.field] = e.questions[0]
            return True
        for name, fact in merged.items():
            old = self.facts.get(name)
            if old is not None and old.value != fact.value:
                self._change(name)
            self.facts[name] = fact
            self.said_in[name] = n
            self.unclear.pop(name, None)
        # A number the reading left out may be a size it missed.
        used = {v for m in measurements for v in F.numbers_in(m["quote"])}
        if n and set(F.numbers_in(text)) - used:
            self._change("sizes")
        if len({tuple(F.numbers_in(s)) for s in _SIZE.findall(text)}) > 1:
            self._change("sizes")
        return bool(measurements)

    def _take_ground(self, n: int, text: str, ground: list[dict]) -> bool:
        if self.contractor.get("ground") is not None or not ground:
            return False
        for g in ground:
            if not F.quote_in_message(g["quote"], text):
                raise Stop("facts", f"the quote {g['quote']!r} is not in the message")
        values = {g["value"] for g in ground}
        said = {v for v, p in _GROUND_WORDS.items() if any(p.search(g["quote"]) for g in ground)}
        doubt = any(_NOT_REAL_GRASS.search(q) for q in F.in_context(ground[0]["quote"], text, 12))
        if len(values) != 1 or values != said or doubt:
            raise Stop("scope", f"the ground needs a person to look at it: {ground[0]['quote']!r}")
        value = values.pop()
        if self.ground is not None and self.ground != value:
            self._change("ground")
        self.ground, self.said_in["ground"] = value, n
        return True

    def _change(self, what: str) -> None:
        if what not in self.changes:
            self.changes.append(what)

    # --- deciding what to say ---------------------------------------------

    def _decide(self) -> estimate.Estimate:
        """Return a price, or raise what stands in its way."""
        asks = list(dict.fromkeys(self.unclear.values()))
        asks += [q for k, q in self.job.REQUIRED.items()
                 if k not in self.facts and k not in self.unclear]
        if self.ground is None:
            asks.append(GROUND_QUESTION)
        self.asked_items = [i for i in self.items if not i.left_out]
        if self.asked_items:
            names = " or ".join(dict.fromkeys(i.words for i in self.asked_items))
            asks.append(f"We can't price the {names} by message. Should we price the patio without it?")
        if asks:
            self.questions += 1
            if self.questions > MAX_QUESTIONS:
                raise Stop("facts", f"still unclear after {MAX_QUESTIONS} rounds of questions: "
                                    + " ".join(asks))
            raise NeedsInfo(asks)
        if self.contractor.get("prior_12mo_usd") is None:
            raise Stop("license", "enter how much other work you've done at this address in "
                                  "the past 12 months, in dollars (0 for none)")
        if self.changes:
            self.readbacks += 1
            if self.readbacks > MAX_READBACKS:
                raise Stop("facts", "the customer keeps changing the job")
            raise Readback(self.summary())
        left_out = sorted({i.category for i in self.items if i.left_out} | set(self.excluded))
        return estimate.price(self.facts, left_out, {**self.contractor, "ground": self.ground},
                              self.profile, self.prices, self.today)

    def summary(self) -> list[str]:
        size = ", ".join(f"{F.label(k)} {self.facts[k].value} ft" for k in self.job.REQUIRED)
        out = [f"{self.job.NAME.replace('_', ' ').capitalize()}: {size}"]
        if "ground" in self.said_in:
            out.append("On bare ground" if self.ground == "bare" else "On grass")
        words = dict.fromkeys(i.words for i in self.items if i.left_out)
        if words:
            out.append("Left out: " + ", ".join(words))
        return out


def replay(saved: dict, profile: dict, prices: PriceBook, today: date) -> Conversation:
    """Rebuild a saved conversation: {"contractor": {...}, "messages": [{"text", "reading"}]}."""
    c = Conversation(saved["contractor"], profile, prices, today)
    for m in saved["messages"]:
        c.add(m["text"], m.get("reading"))
    return c
