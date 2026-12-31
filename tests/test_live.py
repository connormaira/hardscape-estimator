"""Real model. COSTS MONEY. Skipped unless EST_LIVE=1.

    EST_LIVE=1 python -m pytest tests/test_live.py -s
"""
import json
import os

import pytest

from conftest import ROOT, TODAY
from estimator import read_message
from estimator.conversation import Conversation

pytestmark = pytest.mark.skipif(os.environ.get("EST_LIVE") != "1",
                                reason="paid test: set EST_LIVE=1")


@pytest.mark.parametrize("name", ["good", "missing_size", "gas_line"])
def test_live_reading(name):
    import anthropic
    sample = json.loads((ROOT / f"sample/inquiry_{name}.json").read_text())
    data, usage = read_message.read(sample["message"], "paver_patio", anthropic.Anthropic())
    print(f"\n{name}: in={usage.input_tokens} out={usage.output_tokens} {data}")
    want = sample["reading"]
    assert {w["category"] for w in want["work_items"]} <= {w["category"] for w in data["work_items"]}
    assert ({(m["field"], m["value"]) for m in data["measurements"]}
            == {(m["field"], m["value"]) for m in want["measurements"]})


CONVERSATIONS = [json.loads(x) for x in
                 (ROOT / "evals/conversations.jsonl").read_text().splitlines()]


@pytest.mark.parametrize("case", CONVERSATIONS, ids=lambda c: c["id"])
def test_live_conversation(case, job):
    """The model reads each message; the outcome must match the hand-written readings."""
    import anthropic
    client = anthropic.Anthropic()
    c = Conversation(case["contractor"], job["profile"], job["prices"], TODAY)
    for m in case["messages"]:
        reading = None
        if c.needs_reading(m["text"]):
            reading, usage = read_message.read_turn(m["text"], c.asked, "paver_patio", client)
            print(f"\nin={usage.input_tokens} out={usage.output_tokens} {reading}")
        c.add(m["text"], reading)
        if c.closed:
            break
    assert [t.kind for t in c.turns] == case["expect"]
    if "total" in case:
        assert str(c.turns[-1].result.total) == case["total"]


MESSY = [json.loads(x) for x in
         (ROOT / "evals/messy_conversations.jsonl").read_text().splitlines()]


@pytest.mark.parametrize("case", MESSY, ids=lambda c: c["id"])
def test_live_messy_conversation(case, job):
    """Wording the prompt was not written against, so no hand-written readings."""
    import anthropic
    client = anthropic.Anthropic()
    c = Conversation(case["contractor"], job["profile"], job["prices"], TODAY)
    for text in case["messages"]:
        reading = None
        if c.needs_reading(text):
            reading, usage = read_message.read_turn(text, c.asked, "paver_patio", client)
            print(f"\nin={usage.input_tokens} out={usage.output_tokens} {text!r} {reading}")
        t = c.add(text, reading)
        print(t.kind, getattr(t.result, "total", t.result))
        if c.closed:
            break
    assert [t.kind for t in c.turns] == case["expect"]
    if "total" in case:
        assert str(c.turns[-1].result.total) == case["total"]
