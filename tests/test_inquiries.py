"""Twenty invented inquiries with known outcomes. Offline, each uses a reading
written by hand, so this tests the checks, not the model."""
import json
import os
from decimal import Decimal

import pytest

from conftest import ROOT
from estimator import read_message
from estimator.stops import NeedsInfo, Stop

CASES = [json.loads(x) for x in (ROOT / "evals/inquiries.jsonl").read_text().splitlines()]


def outcome(build, case, reading):
    try:
        e = build(message=case["message"], reading=reading, contractor=case["contractor"])
        return {"outcome": "estimate", "total": e.total}
    except NeedsInfo:
        return {"outcome": "questions"}
    except Stop as s:
        return {"outcome": "stop", "check": s.gate}


def assert_expected(got, want):
    assert got["outcome"] == want["outcome"], got
    if "check" in want:
        assert got["check"] == want["check"]
    if "total" in want:
        assert got["total"] == Decimal(want["total"])


def test_there_are_twenty():
    assert len(CASES) == len({c["id"] for c in CASES}) == 20


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_inquiry(build, case):
    assert_expected(outcome(build, case, case["reading"]), case["expect"])


@pytest.mark.skipif(os.environ.get("EST_LIVE") != "1", reason="paid test: set EST_LIVE=1")
@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_live_inquiry(build, case):
    import anthropic
    data, usage = read_message.read(case["message"], "paver_patio", anthropic.Anthropic())
    got = outcome(build, case, data)
    print(f"\n{case['id']}: in={usage.input_tokens} out={usage.output_tokens} {got} {data}")
    assert_expected(got, case["expect"])
