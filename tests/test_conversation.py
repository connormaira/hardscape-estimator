"""Conversations with invented people. Readings are written by hand: no model calls."""
import json

import pytest

from conftest import ROOT, TODAY
from estimator import chat, record
from estimator import read_message as R
from estimator.conversation import Conversation, is_no, is_yes, replay
from estimator.estimate import Estimate
from estimator.stops import Stop

CASES = [json.loads(x) for x in (ROOT / "evals/conversations.jsonl").read_text().splitlines()]
PATIO = {"category": "paver_patio", "action": "want", "quote": "paver patio"}


def reading(work=(), size=None, ground=()):
    """size is (length, width, quote)."""
    m = [{"field": f, "value": v, "quote": size[2]}
         for f, v in zip(("length_ft", "width_ft"), size or ()) if v]
    return {"work": list(work), "measurements": m,
            "ground": [{"value": v, "quote": q} for v, q in ground]}


def work(category, quote, action="want"):
    return {"category": category, "action": action, "quote": quote}


FIRST = ("a paver patio 16x20", reading([PATIO], ("16", "20", "16x20")))
FIRE = ("a paver patio 16x20 and fire pit",
        reading([PATIO, work("fire_feature", "fire pit")], ("16", "20", "16x20")))
NO_FIRE = ("a paver patio 16x20 no fire pit",
           reading([PATIO, work("fire_feature", "no fire pit", "drop")], ("16", "20", "16x20")))


@pytest.fixture
def talk(job):
    def run(*turns, **contractor):
        c = Conversation({**job["contractor"], **contractor}, job["profile"], job["prices"], TODAY)
        for text, read in turns:
            c.add(text, read)
        return c
    return run


def kinds(c):
    return [t.kind for t in c.turns]


# --- the scripted conversations -------------------------------------------

@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_scripted_conversation(case, talk):
    c = talk(*[(m["text"], m["reading"]) for m in case["messages"]], **case["contractor"],
             **({} if "ground" in case["contractor"] else {"ground": None}))
    assert kinds(c) == case["expect"]
    last = c.turns[-1].result
    if "total" in case:
        assert str(last.total) == case["total"]
    if "check" in case:
        assert last.gate == case["check"]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c["id"])
def test_no_price_unless_the_turn_is_an_estimate(case, job):
    c = Conversation(case["contractor"], job["profile"], job["prices"], TODAY)
    for m in case["messages"]:
        t = c.add(m["text"], m["reading"])
        d = chat.draft(c, t)
        assert (t.kind == "estimate") == isinstance(t.result, Estimate)
        if t.kind != "estimate":
            assert "$" not in d.text


def test_a_saved_conversation_replays_the_same(job):
    args = job["profile"], job["prices"], TODAY
    a, b = replay(CASES[0], *args), replay(CASES[0], *args)
    assert [chat.show(a, t, chat.draft(a, t)) for t in a.turns] == \
           [chat.show(b, t, chat.draft(b, t)) for t in b.turns]


# --- changes need a yes ----------------------------------------------------

def test_dropped_work_is_repeated_back(talk):
    c = talk(FIRE, ("skip the fire pit", reading([work("fire_feature", "skip the fire pit", "drop")])))
    assert kinds(c) == ["questions", "readback"]
    assert "Left out: fire pit" in c.turns[-1].result.lines


@pytest.mark.parametrize("text,quote", [("don't skip the fire pit", "skip the fire pit"),
                                        ("the fire pit is a must", "fire pit")])
def test_work_the_model_wrongly_drops_goes_to_a_person(talk, text, quote):
    c = talk(FIRE, (text, reading([work("fire_feature", quote, "drop")])))
    assert kinds(c)[-1] == "handover"


GAS_FIRE_PIT = ("a paver patio 16x20 with a gas fire pit",
                reading([PATIO, work("fire_feature", "gas fire pit"), work("gas", "gas fire pit")],
                        ("16", "20", "16x20")))


def test_dropping_a_gas_fire_pit_drops_its_gas(talk):
    """The real model reads "gas fire pit" as a fire feature and as gas."""
    c = talk(GAS_FIRE_PIT,
             ("skip the fire pit", reading([work("fire_feature", "skip the fire pit", "drop")])))
    assert kinds(c) == ["questions", "readback"]
    assert "Left out: gas fire pit" in c.turns[-1].result.lines


def test_dropping_only_the_gas_keeps_the_fire_pit_open(talk):
    c = talk(GAS_FIRE_PIT, ("skip the gas", reading([work("gas", "skip the gas", "drop")])))
    assert kinds(c)[-1] == "questions"


def test_a_separate_gas_line_stays_open(talk):
    text = "a paver patio 16x20, a fire pit and a gas line for the grill"
    c = talk((text, reading([PATIO, work("fire_feature", "fire pit"), work("gas", "gas line")],
                            ("16", "20", "16x20"))),
             ("skip the fire pit", reading([work("fire_feature", "skip the fire pit", "drop")])))
    assert kinds(c)[-1] == "questions"
    assert "gas line" in c.turns[-1].result.questions[0]


def test_insisting_on_work_we_cannot_price_goes_to_a_person(talk):
    """A reading from the real model. It used to ask the same question again."""
    c = talk(FIRE, ("No way, the fire pit is the whole point",
                    reading([work("fire_feature", "fire pit")])))
    assert kinds(c) == ["questions", "handover"]
    assert c.turns[-1].result.gate == "scope"


def test_two_sizes_in_one_message_are_checked(talk):
    c = talk(("a paver patio 12x12, no 16x20", reading([PATIO], ("16", "20", "16x20"))))
    assert kinds(c) == ["readback"]


def test_a_number_the_reading_left_out_is_checked(talk):
    c = talk(("a paver patio", reading([PATIO])),
             ("14x20 and add 2 ft", reading((), ("14", "20", "14x20"))))
    assert kinds(c)[-1] == "readback"


def test_yes_but_is_not_a_yes(talk):
    c = talk(NO_FIRE, ("yes but 18x20", reading((), ("18", "20", "18x20"))))
    assert kinds(c)[-1] == "readback"
    assert "length 18 ft" in c.turns[-1].result.lines[0]


def test_changing_it_again_and_again_goes_to_a_person(talk):
    c = talk(FIRST, *[(q, reading((), (a, b, q))) for a, b, q in
                      [("14", "20", "14x20"), ("15", "20", "15x20"), ("16", "21", "16x21")]])
    assert kinds(c)[-1] == "handover"


@pytest.mark.parametrize("text", ["yes", "Yes, that\u2019s right!", "Yep, looks good. Thanks", "ok"])
def test_yes(text):
    assert is_yes(text) and not is_no(text)


@pytest.mark.parametrize("text", ["thanks", "yes?", "yes but bigger", "yes and a wall", "not right",
                                  "no", "", "right side is 20"])
def test_not_yes(text):
    assert not is_yes(text)


# --- what a person has to handle -------------------------------------------

@pytest.mark.parametrize("text,read", [
    ("make it 14x20", reading()),                       # the model missed a change
    ("Thanks!", reading()),
    ("ok", None),                                       # a yes to a price
    ("forget the patio", reading([work("paver_patio", "forget the patio", "drop")])),
    ("the yard has a steep slope", reading([work("grading", "steep slope")])),
    ("make it round", reading([work("paver_patio", "make it round")])),
    ("and a pergola", reading([work("other", "pergola")])),
    ("14x20", reading((), ("14", "20", "14 x 20 feet"))),   # quote isn't theirs
])
def test_goes_to_a_person_after_a_price(talk, text, read):
    assert kinds(talk(FIRST, (text, read))) == ["estimate", "handover"]


def test_work_only_the_word_scan_catches(talk):
    c = talk(FIRST, ("also add lights", reading()))
    assert kinds(c)[-1] == "questions"
    assert "lights" in c.turns[-1].result.questions[0]


def test_a_wide_quote_cannot_hide_other_work(talk):
    c = talk(("a paver patio 16x20 with fire pit and lights",
              reading([PATIO, work("fire_feature", "fire pit and lights")], ("16", "20", "16x20"))),
             ("skip the fire pit", reading([work("fire_feature", "skip the fire pit", "drop")])))
    assert kinds(c)[-1] == "questions"


@pytest.mark.parametrize("value,quote", [("grass", "artificial grass"), ("grass", "concrete"),
                                         ("other", "concrete")])
def test_ground_that_needs_a_look(talk, value, quote):
    c = talk((f"a paver patio 16x20 on {quote}",
              reading([PATIO], ("16", "20", "16x20"), [(value, quote)])), ground=None)
    assert kinds(c) == ["handover"]


def test_your_measurement_and_a_later_size_conflict(talk):
    c = talk(FIRST, ("make it 40x40", reading((), ("40", "40", "40x40"))),
             measurements={"length_ft": "16", "width_ft": "20"})
    assert kinds(c) == ["estimate", "handover"]


@pytest.mark.parametrize("bad", [None, {}, {"work": "patio", "measurements": [], "ground": []}])
def test_a_bad_reading_goes_to_a_person(talk, bad):
    c = talk(("a paver patio", bad))
    assert c.turns[-1].result.gate == "reading"


def test_nothing_is_added_after_a_person_takes_over(talk):
    c = talk(("a pool please", reading()))
    with pytest.raises(ValueError):
        c.add("16x20", reading())


def test_missing_past_work_never_reaches_the_customer(talk):
    c = talk(FIRST, prior_12mo_usd=None)
    assert kinds(c) == ["handover"] and c.turns[0].result.gate == "license"


def test_a_question_is_pointed_out_to_the_contractor(talk):
    c = talk(("a paver patio", reading([PATIO])),
             ("16x20. When can you start?", reading((), ("16", "20", "16x20"))))
    assert kinds(c)[-1] == "estimate" and c.turns[-1].notes


# --- the model's side ------------------------------------------------------

def test_turn_schema_uses_only_supported_keywords():
    allowed = {"type", "properties", "required", "additionalProperties", "items", "enum"}

    def walk(s):
        assert set(s) <= allowed
        for child in s.get("properties", {}).values():
            walk(child)
        if "items" in s:
            walk(s["items"])
    walk(R.turn_schema("paver_patio"))


def test_the_model_sees_what_was_asked(monkeypatch):
    seen = {}
    monkeypatch.setattr(R, "ask", lambda client, system, content, spec: seen.update(c=content))
    R.read_turn("16", ["How wide should the patio be, in feet?"], "paver_patio", None)
    assert "How wide" in seen["c"] and "<message>\n16\n</message>" in seen["c"]


# --- the command line and the page -----------------------------------------

def run(*args, path=ROOT / "sample/conversation.json"):
    return chat.main([str(path), "--today", str(TODAY), "--profile", str(ROOT / "sample/profile.json"),
                      "--prices", str(ROOT / "sample/prices.csv"), *args])


def test_chat_shows_the_sample(capsys):
    assert run() == 0
    out = capsys.readouterr().out
    assert "Left out: gas fire pit" in out and "$7,180.80" in out


def test_say_adds_a_plain_yes_without_the_model(tmp_path, capsys):
    saved = json.loads((ROOT / "sample/conversation.json").read_text())
    saved["messages"].pop()
    p = tmp_path / "c.json"
    p.write_text(json.dumps(saved))
    assert run("--say", "yes", path=p) == 0
    assert json.loads(p.read_text())["messages"][-1] == {"text": "yes", "reading": None}


def test_say_needs_live_for_anything_else(tmp_path):
    p = tmp_path / "c.json"
    before = (ROOT / "sample/conversation.json").read_text()
    p.write_text(before)
    assert run("--say", "make it bigger", path=p) == 2
    assert p.read_text() == before


def test_bad_file(tmp_path):
    p = tmp_path / "c.json"
    p.write_text("[]")
    assert run(path=p) == 2


def test_the_page_shows_what_the_code_does_now():
    """If this fails, run: PYTHONPATH=src python -m estimator.record && cd demo && npm run build"""
    runs = record.record(ROOT)
    assert json.loads((ROOT / "demo/runs.json").read_text()) == runs
    data = (ROOT / "demo/index.html").read_text().split('id="runs">')[1].split("</script>")[0]
    assert json.loads(data) == runs
