"""python -m estimator.record

Runs four conversations from evals/ and writes what the tool did to
demo/runs.json, for the click-through page. The readings are written by hand,
so this makes no model calls and costs nothing.
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from . import facts as F
from .chat import draft
from .conversation import Conversation, Turn
from .pricebook import PriceBook

SHOWN = ["change_of_mind", "correction", "old_slab", "never_answers"]
TODAY = date(2026, 12, 29)
GROUND = {"bare": "bare ground", "grass": "grass", "other": "something else"}


def marks(reading: dict | None) -> list[dict]:
    """The customer's words, and what each was read as."""
    found: dict[str, list[str]] = {}
    for w in (reading or {}).get("work", []):
        name = w["category"].replace("_", " ")
        found.setdefault(w["quote"], []).append(
            f"leave out: {name}" if w["action"] == "drop" else f"mentions: {name}")
    for m in (reading or {}).get("measurements", []):
        found.setdefault(m["quote"], []).append(f"{F.label(m['field'])} {m['value']} ft")
    for g in (reading or {}).get("ground", []):
        found.setdefault(g["quote"], []).append(f"ground: {GROUND[g['value']]}")
    return [{"quote": q, "means": ", ".join(v)} for q, v in found.items()]


def record_turn(c: Conversation, turn: Turn, reading: dict | None) -> dict:
    d = draft(c, turn)
    out = {"message": c.messages[turn.message], "marks": marks(reading),
           "read_by_ai": reading is not None, "kind": turn.kind,
           "reply": d.text, "why": None, "estimate": None}
    if turn.kind == "handover":
        out["why"] = turn.result.message
    if turn.kind == "estimate":
        e = turn.result
        out["estimate"] = {
            "total": f"${e.total:,.2f}",
            "sizes": [f"{F.label(f.field).capitalize()} {f.value} ft, from “{f.quote}” in "
                      f"message {c.said_in[k] + 1}" for k, f in e.facts.items()],
            "lines": [{"name": x.price.description, "how": x.working, "cost": f"${x.cost:,.2f}"} for x in e.lines],
            "markup": f"${e.markup:,.2f}"}
    return out


def record(root: Path) -> list[dict]:
    cases = {x["id"]: x for x in map(json.loads,
             (root / "evals/conversations.jsonl").read_text(encoding="utf-8").splitlines())}
    profile = json.loads((root / "sample/profile.json").read_text(encoding="utf-8"))
    prices = PriceBook.load(root / "sample/prices.csv")
    runs = []
    for name in SHOWN:
        case = cases[name]
        c = Conversation(case["contractor"], profile, prices, TODAY)
        turns = [record_turn(c, c.add(m["text"], m["reading"]), m["reading"])
                 for m in case["messages"]]
        runs.append({"title": case["title"], "ground": GROUND[case["contractor"]["ground"]],
                     "turns": turns})
    return runs


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    out = root / "demo/runs.json"
    out.write_text(json.dumps(record(root), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {out.relative_to(root)}")


if __name__ == "__main__":
    main()
