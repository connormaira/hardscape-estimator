"""Every way the estimator can refuse. A stop never carries a price."""
from __future__ import annotations


class Stop(Exception):
    """The job can't be estimated. `gate` names the check that stopped it."""

    def __init__(self, gate: str, message: str):
        super().__init__(message)
        self.gate = gate
        self.message = message


class NeedsInfo(Stop):
    """Something is missing or unclear. `questions` says what to ask."""

    def __init__(self, questions: list[str]):
        super().__init__("facts", "more information is needed")
        self.questions = questions


class Readback(Stop):
    """Something changed, so the customer must confirm it before any price.
    `lines` says what we now have."""

    def __init__(self, lines: list[str]):
        super().__init__("facts", "the customer has to confirm a change")
        self.lines = lines
