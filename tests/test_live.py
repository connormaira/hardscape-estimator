"""Real model. COSTS MONEY. Skipped unless EST_LIVE=1.

    EST_LIVE=1 python -m pytest tests/test_live.py -s
"""
import json
import os

import pytest

from conftest import ROOT
from estimator import read_message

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
