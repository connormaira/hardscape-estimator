import copy
import json
from datetime import date
from pathlib import Path

import pytest

from estimator import estimate
from estimator.pricebook import PriceBook

ROOT = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 29)


def patio(quote="16x20", length="16", width="20"):
    return {"work_items": [{"category": "paver_patio", "quote": "patio"}],
            "measurements": [{"field": "length_ft", "value": length, "quote": quote},
                             {"field": "width_ft", "value": width, "quote": quote}]}


@pytest.fixture
def job():
    """Arguments for estimate.build that produce a good estimate."""
    return {
        "message": "We want a patio, 16x20, on the lawn.",
        "reading": patio(),
        "contractor": {"ground": "grass", "prior_12mo_usd": "0"},
        "profile": copy.deepcopy(json.loads((ROOT / "sample/profile.json").read_text())),
        "prices": PriceBook.load(ROOT / "sample/prices.csv"),
        "today": TODAY,
    }


@pytest.fixture
def build(job):
    return lambda **changes: estimate.build(**{**job, **changes})
