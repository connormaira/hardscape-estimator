import json
from types import SimpleNamespace as NS

import pytest

from estimator import read_message as R
from estimator import reply
from estimator.stops import Stop

GOOD = {"work_items": [{"category": "paver_patio", "quote": "patio"}], "measurements": []}


def client(text=json.dumps(GOOD), stop="end_turn", content=None):
    sent = {}

    def create(**kw):
        sent.update(kw)
        blocks = [NS(type="text", text=text)] if content is None else content
        return NS(stop_reason=stop, content=blocks, usage=NS(input_tokens=1, output_tokens=1))
    return NS(beta=NS(messages=NS(create=create)), sent=sent)


def test_good_reading():
    c = client()
    data, _ = R.read("a patio", "paver_patio", c)
    assert data == GOOD
    assert c.sent["messages"] == [{"role": "user", "content": "a patio"}]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens", "schema_enforcement_failed"])
def test_other_stop_reasons_are_discarded(stop):
    with pytest.raises(Stop):
        R.read("a patio", "paver_patio", client(stop=stop))


@pytest.mark.parametrize("text", [
    "", "not json", "[]", "{}", json.dumps({**GOOD, "price": "5"}),
    json.dumps({**GOOD, "work_items": [{"category": "roofing", "quote": "x"}]}),
    json.dumps({**GOOD, "measurements": [{"field": "length_ft", "value": 16, "quote": "16"}]})])
def test_wrong_shape_stops(text):
    with pytest.raises(Stop):
        R.read("a patio", "paver_patio", client(text))


def test_no_text_stops():
    with pytest.raises(Stop):
        R.read("a patio", "paver_patio", client(content=[]))


def test_schema_uses_only_supported_keywords():
    """Strict mode rejected minimum/maximum in an earlier project."""
    allowed = {"type", "properties", "required", "additionalProperties", "items", "enum"}

    def walk(s):
        assert set(s) <= allowed
        for child in s.get("properties", {}).values():
            walk(child)
        if "items" in s:
            walk(s["items"])
    walk(R.schema("paver_patio"))
    walk(reply.SCHEMA)
