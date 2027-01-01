"""The two pages and the emails. Everything a person typed is escaped."""
from __future__ import annotations

import json
from datetime import date, datetime, timezone
from html import escape as e
from urllib.parse import quote

from .questions import COMMON, JOBS, MAX_ROOMS, readable
from .settings import Contractor

HEAD = ('<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        '<meta name="robots" content="noindex"><title>{}</title>'
        '<link rel="stylesheet" href="/static/page.css">')


def form(c: Contractor, photo_limit: int) -> str:
    def q(x):
        return {"id": x.id, "text": x.text, "kind": x.kind, "options": x.options,
                "required": x.required, "help": x.help}
    data = {"jobs": [{"id": j, "name": JOBS[j].name, "photos": JOBS[j].photos,
                      "questions": [q(x) for x in JOBS[j].questions]} for j in c.jobs],
            "common": [q(x) for x in COMMON], "max_rooms": MAX_ROOMS, "max_photos": photo_limit,
            "post": f"/c/{c.id}/requests"}
    safe = json.dumps(data).replace("<", "\\u003c")
    return (HEAD.format(f"Request an estimate: {e(c.name)}") +
            '<script src="/static/form.js" defer></script></head><body><main>'
            f'<h1>Tell {e(c.name)} about your project</h1>'
            f'<p class="soft">About 3 minutes. Serving {e(c.area)}.</p>'
            f'<form id="form" novalidate></form>'
            f'<div id="done" hidden tabindex="-1"><h2>Thank you. We have your request.</h2>'
            f'<p>{e(c.name)} will look at it and reply {e(c.reply_promise)}.</p>'
            f'<p>Need us sooner? Call {e(c.phone)}.</p></div>'
            f'<noscript><p>Please call {e(c.phone)} or email {e(c.email)}.</p></noscript>'
            f'<script type="application/json" id="data">{safe}</script></main></body></html>')


def _details(r: dict) -> str:
    rows = "".join(f"<dt>{e(k)}</dt><dd>{e(v)}</dd>" for k, v in readable(JOBS[r["job"]], r["answers"]))
    return f"<dl>{rows}</dl>"


def review(c: Contractor, r: dict, key: str, error: str = "", entered: dict | None = None) -> str:
    who, job, d = r["contact"], JOBS[r["job"]], r["draft"]
    out = [HEAD.format(f"Request from {e(who['name'])}"), "</head><body><main>",
           f"<h1>{e(job.name)}: {e(who['name'])}</h1>",
           f"<p>{e(who['address'])}<br><a href='mailto:{e(quote(who['email'], safe='@'))}'>{e(who['email'])}</a>"
           + (f"<br>{e(who['phone'])}" if who["phone"] else "") + "</p>",
           f"<p class='soft'>Sent {datetime.fromtimestamp(r['created'], timezone.utc):%B %d, %Y}</p>"]
    if error:
        out.append(f"<p class='alert' role='alert'>{e(error)}</p>")
    if r["reasons"]:
        out.append("<section class='look'><h2>Look at these first</h2><ul>"
                   + "".join(f"<li>{e(x)}</li>" for x in r["reasons"]) + "</ul></section>")
    if r["photos"]:
        out.append("<div class='photos'>" + "".join(
            f"<a href='/r/{key}/photo/{n}'><img src='/r/{key}/photo/{n}' alt='Photo {n + 1} from the homeowner'></a>"
            for n in range(r["photos"])) + "</div>")
    out.append("<h2>What they told us</h2>" + _details(r))
    if r["status"] == "sent":
        o = r["outcome"]
        out.append(f"<p class='ok'>You sent ${o['low']:,} to ${o['high']:,} to {e(who['email'])}.</p>")
    elif r["status"] == "closed":
        out.append("<p class='ok'>You closed this request. Nothing was sent.</p>")
    elif r["status"] == "sending":
        out.append("<p class='alert'>An email to the homeowner was started but not confirmed. "
                   "Check with them before sending anything else.</p>")
    else:
        if d:
            v = entered or {"low": d["low"], "high": d["high"], "note": ""}
            rows = "".join(f"<tr><td>{e(x['name'])}</td><td>{x['quantity']} {e(x['unit'])}</td>"
                           f"<td>${x['unit_price']}</td><td>${x['low']}</td><td>${x['high']}</td></tr>" for x in d["lines"])
            out.append(
                "<h2>Draft price range</h2><p>Only you can see this. Change it if it looks wrong.</p>"
                "<div class='wide'><table><thead><tr><th>Item</th><th>Quantity</th><th>Each</th><th>Low</th><th>High</th></tr></thead>"
                f"<tbody>{rows}</tbody></table></div>"
                f"<p class='soft'>Then {e(d['markup_pct'])}% markup, your minimum charge, and rounding out to $10. The high end allows for "
                "rough measurements and flattening the whole floor.</p>"
                f"<form method='post' action='/r/{key}/approve'>"
                f"<label>Low, in dollars<input name='low' inputmode='numeric' required value='{e(str(v['low']))}'></label>"
                f"<label>High, in dollars<input name='high' inputmode='numeric' required value='{e(str(v['high']))}'></label>"
                f"<label>A note to {e(who['name'])} (optional)<textarea name='note' rows='3' maxlength='1000'>{e(v['note'])}</textarea></label>"
                "<label class='tick'><input type='checkbox' name='checked' value='yes' required> I checked the photos, sizes and price</label>"
                f"<button>Approve and email {e(who['name'])}</button></form>")
        else:
            subject = quote(f"Your {job.name.lower()} request")
            out.append(f"<h2>No price was worked out</h2><p>{e(r['no_price'])}</p><p><a class='button' "
                       f"href='mailto:{e(quote(who['email'], safe='@'))}?subject={subject}'>Reply by email</a></p>")
        out.append(f"<form method='post' action='/r/{key}/close'><button class='quiet'>Close without sending a price</button></form>")
    return "".join(out) + "</main></body></html>"


def message(title: str, text: str) -> str:
    return HEAD.format(e(title)) + f"</head><body><main><h1>{e(title)}</h1><p>{e(text)}</p></main></body></html>"


def notice_email(c: Contractor, r: dict, link: str) -> tuple[str, str]:
    """No price here: the contractor's inbox may be shared or forwarded."""
    who = r["contact"]
    body = [f"{who['name']} asked about: {JOBS[r['job']].name}", who["address"], who["email"]]
    body += [who["phone"]] if who["phone"] else []
    if r["reasons"]:
        body += ["", "Look at these first:"] + [f"- {x}" for x in r["reasons"]]
    body += [""] + [f"{k} {v}" for k, v in readable(JOBS[r["job"]], r["answers"])]
    body += ["", f"Photos: {r['photos']}", "", "Open the request (private link, works for 30 days):", link,
             "", f"The homeowner was told you reply {c.reply_promise}."]
    return f"New request: {JOBS[r['job']].name}, {who['name']}", "\n".join(body)


def price_email(c: Contractor, r: dict, low: int, high: int, note: str) -> tuple[str, str]:
    d = r["draft"]
    until = date.fromisoformat(d["valid_until"])
    rooms = dict(readable(JOBS[r["job"]], r["answers"]))["How big is each room?"]
    price = f"${low:,}" if low == high else f"${low:,} to ${high:,}"
    body = [f"Hi {r['contact']['name']},", "", f"Here is a ballpark for your {r['answers']['product']} floor.", ""]
    body += [note, ""] if note else []
    body += [f"Ballpark price: {price}", f"Rooms: {rooms}", "Includes: " + ", ".join(d["includes"]) + "."]
    if r["answers"]["materials"] == "I will":
        body.append("Flooring material: you are buying it, so it isn't included.")
    body += ["Not included until we see it: rotten or damaged wood, moisture problems, and anything hidden under the old floor.",
             f"Sales tax: {d['tax_note']}", f"Prices hold until {until:%B} {until.day}, {until.year}.", "",
             "This is a starting range, not a bid. The final price depends on a visit. "
             "The high end allows for an uneven floor and rough measurements.", "",
             "Reply to this email to set up a visit.", "", c.name, c.phone]
    return f"Your flooring ballpark from {c.name}", "\n".join(body)
