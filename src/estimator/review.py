"""The contractor's decision. Nothing is approved by default, and approving
only saves a file: this project has no code that contacts a customer."""
from __future__ import annotations

from pathlib import Path
from typing import Callable

from .reply import Draft, problems


def decide(d: Draft, ask: Callable[[str], str] = input,
           show: Callable[[str], None] = print) -> bool:
    """Return True only when the contractor types the whole word 'approve'."""
    while True:
        show("\n--- Draft reply ---\n\n" + d.text)
        try:
            answer = ask("Type approve, edit or reject: ").strip().lower()
            if answer == "approve":
                return True
            if answer == "reject":
                return False
            if answer == "edit":
                opening = ask("Opening (Enter keeps it): ").strip() or d.opening
                closing = ask("Closing (Enter keeps it): ").strip() or d.closing
                for name, text in (("opening", opening), ("closing", closing)):
                    for p in problems(text, d.kind):
                        show(f"Check your {name}: {p}.")
                d.opening, d.closing, d.written_by = opening, closing, "contractor"
        except (EOFError, KeyboardInterrupt):
            return False


def save(d: Draft, folder: Path, run_id: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"reply-{run_id}.txt"
    with open(path, "x", encoding="utf-8") as f:
        f.write(d.text)
    return path
