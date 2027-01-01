import copy
import json
import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from estimator.stops import Stop
from web import settings
from web.app import make_app
from web.mail import Mailer
from web.questions import JOBS, BadAnswer, clean, reasons

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "sample/contractors"
TODAY = date(2026, 12, 31)
JPEG = b"\xff\xd8\xff\xe0" + b"0" * 50


class FixedDay(date):
    @classmethod
    def today(cls):
        return cls(2026, 12, 31)


@pytest.fixture
def raw():
    return json.loads((SAMPLES / "sample-floors.json").read_text())


@pytest.fixture
def answers(raw):
    return copy.deepcopy(raw["flooring"]["finished_jobs"][0]["answers"])


class Service:
    def __init__(self, folder, contractors=SAMPLES, **options):
        self.mail = []
        self.broken = False
        mailer = Mailer(folder / "outbox")
        mailer.send = self._send
        self.app = make_app(contractors, folder / "data", "http://testserver", mailer, **options)
        self.web = TestClient(self.app, follow_redirects=True)

    def _send(self, to, subject, body, reply_to, from_name):
        if self.broken:
            raise OSError("mail server is down")
        self.mail.append({"to": to, "subject": subject, "body": body, "reply_to": reply_to})

    def post(self, answers, contractor="sample-floors", job="flooring", photos=1, **changes):
        sent = {"job": job, "answers": answers, "name": "Pat Sample", "email": "pat@example.com",
                "phone": "", "address": "1 Invented St", **changes}
        # Sent as multipart even with no photos, as the browser does.
        files = [("photos", ("p.jpg", JPEG, "image/jpeg"))] * photos or [("request", (None, json.dumps(sent)))]
        return self.web.post(f"/c/{contractor}/requests", data={"request": json.dumps(sent)} if photos else None, files=files)

    def link(self):
        return re.search(r"http://testserver(/r/\S+)", self.mail[-1]["body"]).group(1)


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr("web.app.date", FixedDay)
    return Service(tmp_path)


def approve(s, link, **changes):
    return s.web.post(link + "/approve", data={"low": "3000", "high": "3,400", "note": "", "checked": "yes", **changes})


# --- the arithmetic ---

def test_range_by_hand(raw, answers):
    """One 15 x 20 room. Worked out by hand, not copied from the tool."""
    d = settings.draft_flooring(settings.parse(raw), clean(JOBS["flooring"], answers), TODAY)
    low = (324 * 3 + 300 * Decimal("2.5") + 300 * Decimal(".75") + 70 * Decimal("2.25") + 2 * 35 + 50) * Decimal("1.2")
    # 5% more area: 315 sq ft, 340.2 rounded up to 341 with waste, 73.5 rounded up to 74 ft of trim
    high = (341 * 3 + 315 * Decimal("2.5") + 315 * Decimal(".75") + 74 * Decimal("2.25") + 2 * 35 + 50
            + 315 * Decimal("1.25")) * Decimal("1.2")
    assert (low, high) == (Decimal("2669.4"), Decimal("3272.4"))
    assert (d.low, d.high) == (2660, 3280)


def test_inches_count(raw, answers):
    answers["rooms"] = [{"name": "A", "length_ft": 10, "length_in": 6, "width_ft": 10, "width_in": 0}]
    d = settings.draft_flooring(settings.parse(raw), clean(JOBS["flooring"], answers), TODAY)
    assert next(x for x in d.lines if x["name"] == "Installation")["quantity"] == "105 to 111"


def test_own_materials_are_left_out(raw, answers):
    answers["materials"] = "I will"
    d = settings.draft_flooring(settings.parse(raw), clean(JOBS["flooring"], answers), TODAY)
    assert "vinyl plank flooring" not in d.includes


def test_minimum_charge(raw, answers):
    answers["rooms"] = [{"name": "A", "length_ft": 3, "width_ft": 3}]
    d = settings.draft_flooring(settings.parse(raw), clean(JOBS["flooring"], answers), TODAY)
    assert d.low == 750


@pytest.mark.parametrize("change, gate", [
    ({"max_area_sqft": "299"}, "scope"), ({"waste_pct": "31"}, "settings"), ({"prices": []}, "price"),
    ({"minimum_charge": "40000"}, "license"), ({"markup_pct": 20.5}, "settings"),
])
def test_flooring_refuses(raw, answers, change, gate):
    raw["flooring"].update(change)
    with pytest.raises(Stop) as s:
        settings.draft_flooring(settings.parse(raw), clean(JOBS["flooring"], answers), TODAY)
    assert s.value.gate == gate


def test_expired_price_refuses(raw, answers):
    with pytest.raises(Stop, match="expired"):
        settings.draft_flooring(settings.parse(raw), clean(JOBS["flooring"], answers), date(2028, 1, 1))


# --- the lock on prices ---

def test_sample_prices_are_on(raw):
    assert settings.pricing_blocks(settings.parse(raw), TODAY) == []


def break_it(raw, how):
    f = raw["flooring"]
    if how == "off":
        f["on"] = False
    elif how == "text instead of true":
        f["on"] = "true"
    elif how == "no tax note":
        del f["tax_note"]
    elif how == "two jobs":
        f["finished_jobs"].pop()
    elif how == "same job twice":
        f["finished_jobs"][1] = f["finished_jobs"][0]
    elif how == "price outside the range":
        f["finished_jobs"][0]["final_price"] = "9000"
    elif how == "incomplete job":
        del f["finished_jobs"][0]["answers"]["rooms"]


@pytest.mark.parametrize("how", ["off", "text instead of true", "no tax note", "two jobs", "same job twice",
                                 "price outside the range", "incomplete job"])
def test_prices_stay_off(raw, how):
    break_it(raw, how)
    assert settings.pricing_blocks(settings.parse(raw), TODAY)


# --- answers and reasons for a person to look ---

@pytest.mark.parametrize("question, value", [
    ("built", "before 1978"), ("built", "not sure"), ("water", "yes"), ("water", "not sure"), ("moving", "yes"),
    ("started", "yes"), ("current", "sheet vinyl or old tile squares"), ("current", "not sure"), ("bounce", "not sure"),
    ("layers", "yes"), ("product", "hardwood"),
])
def test_answers_that_need_a_person(service, answers, question, value):
    answers[question] = value
    assert service.post(answers).status_code == 200
    page = service.web.get(service.link()).text
    assert "Look at these first" in page and "Draft price range" not in page


def test_no_photos_needs_a_person(answers):
    assert reasons(JOBS["flooring"], clean(JOBS["flooring"], answers), 0) == ["no photos were sent"]


@pytest.mark.parametrize("change", [{"rooms": []}, {"rooms": [{"length_ft": "12.5", "width_ft": 10}]},
                                    {"rooms": [{"length_ft": -3, "width_ft": 10}]}, {"product": "marble"},
                                    {"doorways": "two"}, {"doorways": True}, {"water": None}, {"product": ["carpet"]}])
def test_bad_answers_are_refused(answers, change):
    with pytest.raises(BadAnswer):
        clean(JOBS["flooring"], {**answers, **change})


def test_budget_never_changes_the_price(service, answers):
    drafts = []
    for budget in ("", "$500", "$50,000"):
        service.post({**answers, "budget": budget})
        drafts.append(re.findall(r"name='(?:low|high)'[^>]*value='(\d+)'", service.web.get(service.link()).text))
    assert drafts == [["2660", "3280"]] * 3


# --- who sees a price, and when ---

def test_no_price_before_approval(service, answers):
    form = service.web.get("/c/sample-floors")
    reply = service.post(answers)
    assert reply.json() == {"ok": True}
    assert [m["to"] for m in service.mail] == ["owner@example.com"]
    for text in (form.text, reply.text, service.mail[0]["body"]):
        assert "$" not in text and "2660" not in text and "3280" not in text
    page = service.web.get(service.link()).text
    assert "2660" in page and "3280" in page
    assert len(service.mail) == 1


def test_approved_figures_are_what_the_homeowner_gets(service, answers):
    service.post(answers)
    assert "You sent $3,000 to $3,400" in approve(service, service.link(), note="See you soon").text
    sent = service.mail[-1]
    assert (sent["to"], sent["reply_to"]) == ("pat@example.com", "owner@example.com")
    assert "$3,000 to $3,400" in sent["body"] and "See you soon" in sent["body"]
    assert "2,660" not in sent["body"] and "markup" not in sent["body"].lower()


def test_second_click_sends_nothing(service, answers):
    service.post(answers)
    link = service.link()
    approve(service, link)
    approve(service, link, high="9999")
    assert len(service.mail) == 2


@pytest.mark.parametrize("change", [{"checked": ""}, {"low": "5000"}, {"low": "0"}, {"high": "lots"},
                                    {"high": "40000"}, {"high": "3400.50"}])
def test_bad_approval_sends_nothing(service, answers, change):
    service.post(answers)
    assert approve(service, service.link(), **change).status_code == 400
    assert len(service.mail) == 1


def test_closing_sends_nothing(service, answers):
    service.post(answers)
    link = service.link()
    assert "Nothing was sent" in service.web.post(link + "/close").text
    approve(service, link)
    assert len(service.mail) == 1


def test_failed_price_email_can_be_tried_again(service, answers):
    service.post(answers)
    link = service.link()
    service.broken = True
    assert approve(service, link).status_code == 502
    service.broken = False
    assert "You sent" in approve(service, link).text


# --- requests without prices, and a second contractor ---

def test_second_contractor_needs_only_a_file(service, answers):
    assert service.post(answers, contractor="sample-remodeling").status_code == 200
    assert service.mail[-1]["to"] == "office@example.com"
    page = service.web.get(service.link()).text
    assert "No price was worked out" in page and "switched off" in page
    approve(service, service.link())
    assert len(service.mail) == 1


@pytest.mark.parametrize("job", [j for j in JOBS if j != "flooring"])
def test_every_other_job_reaches_the_contractor(service, answers, job):
    filled = {q.id: "1" if q.kind == "count" else q.options[0] if q.options else "some words"
              for q in JOBS[job].questions}
    contractor = "sample-remodeling"
    assert service.post({**answers, **filled}, contractor=contractor, job=job).status_code == 200
    assert "Draft price range" not in service.web.get(service.link()).text


def test_a_job_the_contractor_does_not_do(service, answers):
    assert service.post(answers, job="kitchen").status_code == 400


# --- keeping requests, links and strangers out ---

def test_request_is_kept_and_retried_when_email_fails(tmp_path, monkeypatch, answers):
    monkeypatch.setattr("web.app.date", FixedDay)
    s = Service(tmp_path, retry_seconds=0.05)
    s.broken = True
    with s.web:
        assert s.post(answers).status_code == 200
        assert s.web.get("/healthz").json()["emails_waiting"] == 1
        s.broken = False
        for _ in range(100):
            if s.web.get("/healthz").json()["emails_waiting"] == 0:
                break
            __import__("time").sleep(0.05)
    assert [m["to"] for m in s.mail] == ["owner@example.com"]


def test_links_are_private(service, answers):
    service.post(answers)
    link = service.link()
    assert service.web.get("/r/guess").status_code == 404
    assert service.web.get(link[:-1]).status_code == 404
    r = service.web.get(link)
    assert r.headers["cache-control"] == "no-store" and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "frame-ancestors" not in service.web.get("/c/sample-floors").headers["content-security-policy"]
    key = link.split("/")[-1].encode()
    assert key not in (service.app.state.store.folder / "requests.db").read_bytes()


def test_old_link_stops_working(service, answers, monkeypatch):
    service.post(answers)
    link, now = service.link(), __import__("time").time()
    monkeypatch.setattr("web.store.time.time", lambda: now + 31 * 86400)
    assert service.web.get(link).status_code == 404


def test_typed_text_cannot_run_or_add_email_headers(service, answers):
    service.post({**answers, "details": "<script>x</script>"}, name="A\r\nBcc: b@example.com", email="a@example.com")
    page = service.web.get(service.link()).text
    assert "<script>x" not in page and "&lt;script&gt;x" in page
    assert "\n" not in service.mail[0]["subject"]


@pytest.mark.parametrize("email", ["nope", "a@b", "a@example.com,b@example.com", "a@example.com\nBcc: b@example.com", ""])
def test_bad_email_is_refused(service, answers, email):
    assert service.post(answers, email=email).status_code == 400


def test_photos(service, answers):
    service.post(answers, photos=2)
    link = service.link()
    got = service.web.get(link + "/photo/1")
    assert got.content == JPEG and got.headers["content-type"] == "image/jpeg"
    assert service.web.get(link + "/photo/2").status_code == 404
    assert service.post(answers, photos=7).status_code == 400
    bad = service.web.post("/c/sample-floors/requests", data={"request": "{}"},
                           files=[("photos", ("p.jpg", b"<html>", "image/jpeg"))])
    assert bad.status_code == 400


def test_robots_and_floods(service, answers):
    assert service.post(answers, website="spam").json() == {"ok": True}
    assert service.mail == []
    assert [service.post(answers).status_code for _ in range(6)] == [200] * 5 + [429]


def test_faked_address_does_not_dodge_the_limit(tmp_path, monkeypatch, answers):
    monkeypatch.setattr("web.app.date", FixedDay)
    s = Service(tmp_path, proxies=1)
    codes = []
    for n in range(6):
        s.web.headers["x-forwarded-for"] = f"10.0.0.{n}, 203.0.113.9"
        codes.append(s.post(answers).status_code)
    assert codes[-1] == 429


def test_old_requests_are_deleted(service, answers, monkeypatch):
    service.post(answers)
    store, now = service.app.state.store, __import__("time").time()
    monkeypatch.setattr("web.store.time.time", lambda: now + 181 * 86400)
    assert store.delete_older_than(180) == 1
    assert not list((store.folder / "photos").iterdir())


# --- settings files ---

def test_one_bad_file_does_not_stop_the_others(tmp_path, raw):
    (tmp_path / "good.json").write_text(json.dumps(raw))
    (tmp_path / "typo.json").write_text(json.dumps({**raw, "id": "other", "emial": "x"}))
    (tmp_path / "twice.json").write_text(json.dumps(raw))
    (tmp_path / "broken.json").write_text("{")
    good, problems = settings.load_all(tmp_path)
    assert list(good) == ["sample-floors"]
    assert sorted(p.split(":")[0] for p in problems) == ["broken.json", "twice.json", "typo.json"]


def test_no_contractors_means_no_service(tmp_path):
    with pytest.raises(ValueError, match="no usable contractor"):
        Service(tmp_path, contractors=tmp_path)


def test_public_address_needs_a_mail_server(monkeypatch, tmp_path):
    from web.app import from_environment
    monkeypatch.setenv("BASE_URL", "https://requests.example.com")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.delenv("SMTP_HOST", raising=False)
    with pytest.raises(ValueError, match="SMTP_HOST"):
        from_environment()
