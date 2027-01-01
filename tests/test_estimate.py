import csv
import re
from datetime import date
from decimal import Decimal as D

import pytest

from conftest import ROOT, patio
from estimator import licensing, render
from estimator.jobs import paver_patio
from estimator.pricebook import COLUMNS, PriceBook
from estimator.stops import NeedsInfo, Stop


def test_known_answer(build):
    """Worked out by hand: 17x21 base = 357 sq ft; 357x9.375in = 10.3 -> 11 cu yd;
    357x6in = 6.6 -> 7; 320x1in = 0.99 -> 1; 320+10% = 352; 2x36 = 72; 320/40 = 8."""
    e = build()
    assert [(x.price.item, x.amount) for x in e.lines] == [
        ("excavation", 11), ("gravel_base", 7), ("bedding_sand", 1), ("pavers", 352),
        ("edging", 72), ("joint_sand", 8), ("labor", 320)]
    assert (e.subtotal, e.markup, e.total) == (D("5984.00"), D("1196.80"), D("7180.80"))


def test_exact_whole_yards_do_not_round_up():
    s = {"base_depth_in": D(4), "base_overhang_in": D(4), "sand_depth_in": D(1),
         "paver_thickness_in": D(1), "waste_pct": D(0), "joint_sand_sqft_per_bag": D(40)}
    # 18 x 18 ft of sand 1 in deep is exactly 1 cu yd
    q = {x.item: x.amount for x in paver_patio.quantities({"length_ft": D(18), "width_ft": D(18)}, s)}
    assert q["bedding_sand"] == 1


def test_ballpark_until_site_visit(build, job):
    assert "Ballpark" in render.estimate(build())
    job["contractor"]["site_visited"] = True
    assert "Ballpark" not in render.estimate(build())


# --- prices ----------------------------------------------------------------

def book(tmp_path, edit):
    rows = list(csv.DictReader(open(ROOT / "sample/prices.csv")))
    rows = edit(rows)
    path = tmp_path / "p.csv"
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, COLUMNS)
        w.writeheader()
        w.writerows(rows)
    return PriceBook.load(path)


@pytest.mark.parametrize("item", [r["item"] for r in csv.DictReader(open(ROOT / "sample/prices.csv"))])
def test_any_missing_price_stops(build, tmp_path, item):
    with pytest.raises(Stop) as s:
        build(prices=book(tmp_path, lambda rows: [r for r in rows if r["item"] != item]))
    assert s.value.gate == "price"
    assert "Total" not in render.stop(s.value)


@pytest.mark.parametrize("field,value", [
    ("unit", "ton"), ("unit_price", "0"), ("unit_price", "-5"), ("unit_price", "NaN"),
    ("unit_price", "cheap"), ("source", " "), ("valid_until", "soon"),
    ("valid_until", "2026-12-28"), ("priced_on", "2026-12-30")])
def test_bad_price_stops(build, tmp_path, field, value):
    def edit(rows):
        rows[1][field] = value
        return rows
    with pytest.raises(Stop) as s:
        build(prices=book(tmp_path, edit))
    assert s.value.gate == "price"


def test_price_is_good_on_its_last_day(build):
    assert build(today=date(2027, 12, 31)).total
    with pytest.raises(Stop):
        build(today=date(2028, 1, 1))


def test_duplicate_price_stops(tmp_path):
    with pytest.raises(Stop):
        book(tmp_path, lambda rows: rows + rows[:1])


# --- licenses --------------------------------------------------------------

@pytest.mark.parametrize("total,prior,licenses,ok", [
    ("29999.99", "0", [], True),
    ("30000", "0", [], False),
    ("39999.99", "0", [], False),          # landscape limit applies first
    ("10000", "19999.99", [], True),
    ("10000", "20000", [], False),
    ("39999.99", "0", ["landscape"], True),
    ("40000", "0", ["landscape"], True),   # G.S. 89D-12(c)
    ("40000", "0", ["gc_residential"], True),
    ("29999.99", "0", ["gc_other"], True),
    ("30000", "0", ["gc_other"], False),
])
def test_license_limits(total, prior, licenses, ok):
    if ok:
        licensing.check(D(total), D(prior), licenses)
    else:
        with pytest.raises(Stop) as s:
            licensing.check(D(total), D(prior), licenses)
        assert s.value.gate == "license"


def test_license_uses_total_with_markup(build, job):
    job["contractor"]["prior_12mo_usd"] = "22819.20"   # + 7180.80 = 30000.00
    with pytest.raises(Stop):
        build()
    job["contractor"]["prior_12mo_usd"] = "22819.19"
    assert build()


def test_unlisted_or_unknown_license_stops(build, job):
    job["profile"]["licenses"] = ["handyman"]
    with pytest.raises(Stop):
        build()
    del job["profile"]["licenses"]
    with pytest.raises(Stop):
        build()


# --- settings and contractor entries ---------------------------------------

@pytest.mark.parametrize("name", list(paver_patio.SETTINGS))
def test_missing_setting_stops(build, job, name):
    del job["profile"]["settings"][name]
    with pytest.raises(Stop) as s:
        build()
    assert s.value.gate == "settings"


def test_out_of_range_setting_stops(build, job):
    job["profile"]["settings"]["base_depth_in"] = "2"
    with pytest.raises(Stop):
        build()


@pytest.mark.parametrize("field", ["ground", "prior_12mo_usd"])
def test_missing_contractor_entry_is_a_question(build, job, field):
    del job["contractor"][field]
    with pytest.raises(NeedsInfo):
        build()


def test_contractor_measurement_wins(build, job):
    job["contractor"]["measurements"] = {"length_ft": "10", "width_ft": "10"}
    e = build()
    assert e.facts["length_ft"].source == "contractor"
    assert "entered by contractor" in render.estimate(e)


# --- the customer's words --------------------------------------------------

@pytest.mark.parametrize("message,quote,length,width", [
    ("patio 16x20", "16x24", "16", "24"),            # quote not in the message
    ("patio 16x20", "16x20", "16", "24"),            # number not in the quote
    ("patio 116x20", "16x20", "16", "20"),           # number cut in half
    ("patio 16x200", "16x20", "16", "20"),
    ("patio 2x3", "2x3", "2", "3"),                  # too small to be right
    ("patio 16x200", "16x200", "16", "200"),
])
def test_bad_measurement_stops(build, message, quote, length, width):
    with pytest.raises(Stop) as s:
        build(message=message, reading=patio(quote, length, width))
    assert s.value.gate == "facts"


@pytest.mark.parametrize("message,quote,length,width", [
    ("patio 16x20 meters", "16x20", "16", "20"),     # unit left out of the quote
    ("patio 16 m x 20 m", "16 m x 20 m", "16", "20"),
    ('patio 16\'6" x 20', '16\'6" x 20', "16", "20"),
    ("patio 16 yards by 20 yards", "16 yards by 20 yards", "16", "20"),
    ("patio 16x20 or 18x22", "16x20", "16", "20"),   # two options
    ("patio 16 to 18 by 20", "16 to 18 by 20", "16", "20"),
    ("patio 16x20", "16x20", "16", "16"),            # one 16 used twice
    ("patio 16\u00bd x 20", "16\u00bd x 20", "16", "20"),    # part of a foot dropped
    ("patio 16\u00bd x 20", "16", "16", "20"),
    ("patio 16 1/2 x 20", "16 1/2 x 20", "16", "20"),
    ("patio 16 and a half by 20", "16 and a half by 20", "16", "20"),
    ("patio 16 feet and a half by 20", "16", "16", "20"),
    ("patio 16' 6 x 20'", "16' 6 x 20'", "16", "20"),
    ("patio 16 ft 6 x 20 ft", "16 ft 6 x 20 ft", "16", "20"),
    ("patio up to 16x20", "16x20", "16", "20"),      # a limit, not a size
    ("patio, at least 16x20", "16x20", "16", "20"),
    ("patio, not 16x20 but bigger", "16x20", "16", "20"),
])
def test_unclear_measurement_is_a_question(build, message, quote, length, width):
    with pytest.raises(NeedsInfo):
        build(message=message, reading=patio(quote, length, width))


@pytest.mark.parametrize("message", [
    "patio 16x20", "patio 16x20 and a table", "patio 16x20 with room for 6", "patio, 16' x 20'", "patio 16 ft by 20 ft", "patio 16.0 by 20 feet, more later"])
def test_ways_to_write_feet(build, message):
    quote = message.split("patio")[1].strip(", ")
    for later in (", more later", " and a table", " with room for 6"):
        quote = quote.removesuffix(later)
    assert build(message=message, reading=patio(quote)).total == D("7180.80")


# --- scope -----------------------------------------------------------------

@pytest.mark.parametrize("extra", [
    "with a gas line", "plus outlets", "and a sink", "and a retaining wall",
    "with steps", "and a fire pit", "tear out the old slab", "and fix the drainage",
    "and a fire-pit", "where the old slab is", "take out the brick first", "and a bbq",
    "with lamp posts", "with low voltage light", "for our hot tubs", "semi-circular"])
def test_word_scan_catches_work_the_model_missed(build, extra):
    with pytest.raises(Stop) as s:
        build(message=f"We want a patio, 16x20, {extra}.")
    assert s.value.gate == "scope"


@pytest.mark.parametrize("message", [
    "We want 2 patios, each 16x20.", "Two paver patios please, 16x20 each. One patio per side."])
def test_two_patios_are_not_priced_as_one(build, job, message):
    job["reading"]["work_items"] = [{"category": "paver_patio", "quote": "patios"}]
    with pytest.raises(Stop) as s:
        build(message=message)
    assert s.value.gate == "scope"


def test_left_out_work_is_printed(build, job):
    job["message"] = "We want a patio, 16x20, with a fire pit."
    job["contractor"]["excluded_work"] = ["fire_feature"]
    assert "Not included: fire feature." in render.estimate(build())


def test_unknown_work_stops_even_if_excluded(build, job):
    job["reading"]["work_items"].append({"category": "other", "quote": "on the lawn"})
    with pytest.raises(Stop):
        build()


def test_no_patio_request_stops(build, job):
    job["reading"]["work_items"] = []
    with pytest.raises(Stop):
        build()


def test_no_send_code():
    """The estimator has no way to contact anyone. Only src/web/mail.py can, and
    test_web.py checks what it sends and when."""
    for path in [*(ROOT / "src/estimator").rglob("*.py"),
                 *(p for p in (ROOT / "src/web").rglob("*.py") if p.name != "mail.py")]:
        text = path.read_text()
        for module in ("smtplib", "socket", "http", "urllib.request", "requests", "httpx",
                       "twilio", "sendgrid"):
            assert not re.search(rf"^\s*(?:import|from)\s+{module}\b", text, re.M), path
