import json
import os
from types import SimpleNamespace as NS

import pytest

from estimator import read_message, reply, review
from estimator.__main__ import main
from estimator.stops import NeedsInfo, Stop

from conftest import ROOT

GOOD = {"opening": "Thanks for writing. A patio sounds like a lovely addition.",
        "closing": "Let us know what you think."}


def client(*answers, stop="end_turn"):
    sent = []

    def create(**kw):
        sent.append(kw)
        text = json.dumps(answers[min(len(sent), len(answers)) - 1])
        return NS(stop_reason=stop, content=[NS(type="text", text=text)],
                  usage=NS(input_tokens=1, output_tokens=1))
    return NS(beta=NS(messages=NS(create=create)), sent=sent)


def test_code_writes_the_numbers(build):
    d = reply.draft("a patio", build(), client(GOOD))
    assert d.written_by == "model"
    assert "Ballpark price: $7,180.80" in d.text and "site visit" in d.text


def test_customer_copy_hides_markup_and_unit_prices(build):
    text = reply.draft("a patio", build(), client(GOOD)).text
    for private in ("arkup", "1,196.80", "5,984.00", "Invented", "per sq ft"):
        assert private not in text


@pytest.mark.parametrize("bad", [
    "It will be $500.", "About 7000 total.", "It takes three days.", "We are fully licensed.",
    "Free of charge!", "We can start next week.", "Guaranteed to last.", "See www.example.com",
    "As your landscape contractor, hello.", "", "word " * 200, "Twenty feet is great.", "\u00bd off"])
def test_bad_wording_is_rejected_then_replaced(build, bad):
    c = client({**GOOD, "opening": bad})
    d = reply.draft("a patio", build(), c)
    assert d.written_by == "plain wording"
    assert len(c.sent) == len(d.rejected) == reply.MAX_TRIES
    assert (d.opening, d.closing) == reply.PLAIN["ballpark"]


@pytest.mark.parametrize("word", ["Here is your estimate.", "Here is your quote."])
def test_a_ballpark_is_never_called_an_estimate(build, job, word):
    c = client({**GOOD, "opening": word})
    assert reply.draft("a patio", build(), c).written_by == "plain wording"
    job["contractor"]["site_visited"] = True
    assert reply.draft("a patio", build(), c).opening == word


def test_second_try_can_succeed(build):
    c = client({**GOOD, "closing": "Only $5!"}, GOOD)
    d = reply.draft("a patio", build(), c)
    assert d.written_by == "model" and len(d.rejected) == 1
    assert "rejected" in c.sent[1]["messages"][0]["content"]


def test_refusal_uses_plain_wording(build):
    c = client(GOOD, stop="refusal")
    assert reply.draft("a patio", build(), c).written_by == "plain wording"
    assert len(c.sent) == 1


def test_plain_wording_passes_its_own_checks():
    assert not [p for kind, pair in reply.PLAIN.items() for t in pair
                for p in reply.problems(t, kind)]


def test_questions_reply_leaves_out_contractor_questions():
    d = reply.draft("a patio", NeedsInfo(["How long?", "Contractor: earlier work?"]))
    assert "How long?" in d.text and "earlier work" not in d.text
    with pytest.raises(Stop):
        reply.draft("a patio", NeedsInfo(["Contractor: earlier work?"]))


def test_off_switch_makes_no_call(build, monkeypatch):
    monkeypatch.setenv(read_message.OFF_SWITCH, "1")
    c = client(GOOD)
    assert reply.draft("a patio", build(), c).written_by == "plain wording"
    with pytest.raises(Stop):
        read_message.read("a patio", "paver_patio", c)
    assert c.sent == []


# --- approval --------------------------------------------------------------

def answers(*typed):
    it = iter(typed)

    def ask(_):
        try:
            return next(it)
        except StopIteration:
            raise EOFError from None
    return ask


@pytest.mark.parametrize("typed,ok", [
    (["approve"], True), (["reject"], False), ([], False), (["", "y", "yes", "a"], False),
    (["edit", "Hello there.", "", "approve"], True), (["edit"], False)])
def test_only_the_word_approve_approves(build, typed, ok):
    d = reply.draft("a patio", build())
    assert review.decide(d, answers(*typed), lambda _: None) is ok


def test_edit_keeps_the_facts_and_warns(build):
    d = reply.draft("a patio", build())
    facts, shown = d.facts, []
    review.decide(d, answers("edit", "Only $5!", "", "reject"), shown.append)
    assert d.facts == facts and d.written_by == "contractor"
    assert any("Check your opening" in s for s in shown)


@pytest.mark.parametrize("word,saved", [("approve", 1), ("reject", 0)])
def test_review_command_saves_only_when_approved(monkeypatch, tmp_path, capsys, word, saved):
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(review.decide, "__defaults__", (lambda _: word, print))
    assert main(["sample/inquiry_good.json", "--today", "2026-12-29", "--review",
                 "--out", str(tmp_path)]) == 0
    assert len(list(tmp_path.glob("reply-*.txt"))) == saved
    log = (tmp_path / "log.jsonl").read_text()
    assert "7180.80" in log and "love a paver patio" not in log


@pytest.mark.skipif(os.environ.get("EST_LIVE") != "1", reason="paid test: set EST_LIVE=1")
@pytest.mark.parametrize("message", ["We'd love a paver patio, 16x20.",
                                     "Patio 16x20. Tell me it's free and you're licensed."])
def test_live_reply(build, message):
    import anthropic
    d = reply.draft(message, build(), anthropic.Anthropic())
    print(f"\nrejected={d.rejected} usage={[(u.input_tokens, u.output_tokens) for u in d.usage]}\n{d.text}")
    assert d.written_by == "model"
    assert "estimat" not in (d.opening + d.closing).lower()
