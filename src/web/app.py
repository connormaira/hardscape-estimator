"""The hosted service: a form for homeowners, a private page for contractors.

Run it: uvicorn web.app:app --app-dir src
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from dataclasses import asdict
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import BackgroundTasks, FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.formparsers import MultiPartException

from estimator.stops import Stop

from . import pages
from .flooring import check_license
from .mail import Mailer, one_line
from .questions import JOBS, BadAnswer, clean, reasons
from .settings import Contractor, draft_flooring, is_email, load_all, pricing_blocks
from .store import Store

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
log = logging.getLogger("uvicorn.error")

MAX_PHOTOS = 6
MAX_PHOTO = 3 * 1024 * 1024
MAX_BODY = MAX_PHOTOS * MAX_PHOTO + 200_000
PER_VISITOR_HOUR = 5
PER_CONTRACTOR_DAY = 50
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; "
       "connect-src 'self'; form-action 'self'; base-uri 'none'")


def image_type(data: bytes) -> str | None:
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    return None


def make_app(contractors_dir: Path, data_dir: Path, base_url: str, mailer: Mailer,
             keep_days: int = 180, proxies: int = 0, retry_seconds: int = 300) -> FastAPI:
    parts = urlsplit(base_url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise ValueError("BASE_URL must look like https://requests.example.com")
    base_url = base_url.rstrip("/")
    contractors, problems = load_all(contractors_dir)
    for p in problems:
        log.error("Settings refused. %s", p)
    if not contractors:
        raise ValueError(f"no usable contractor settings in {contractors_dir}")
    store = Store(data_dir)
    visits: dict[str, deque] = defaultdict(deque)

    def notify(rid: str) -> None:
        r = store.get(rid)
        c = contractors.get(r["contractor"]) if r else None
        if c is None:
            return
        try:
            subject, body = pages.notice_email(c, r, f"{base_url}/r/{store.new_link(rid)}")
            mailer.send(c.email, subject, body, r["contact"]["email"], "Website request")
            store.notified(rid)
        except Exception as e:      # kept, and tried again by the loop below
            log.error("Email for request %s failed: %s", rid, type(e).__name__)

    async def upkeep() -> None:
        while True:
            await asyncio.sleep(retry_seconds)
            try:
                for rid in await run_in_threadpool(store.unsent):
                    await run_in_threadpool(notify, rid)
                await run_in_threadpool(store.delete_older_than, keep_days)
                for who in [w for w, seen in visits.items() if not seen or seen[-1] < time.time() - 3600]:
                    del visits[who]
            except Exception:
                log.exception("Upkeep failed; trying again later")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(upkeep())
        yield
        task.cancel()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.store = store

    @app.middleware("http")
    async def headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        private = request.url.path.startswith("/r/")
        # The form must load inside other sites. The private page must not.
        response.headers["Content-Security-Policy"] = CSP + ("; frame-ancestors 'none'" if private else "")
        if private:
            response.headers["Cache-Control"] = "no-store"
        return response

    def visitor(request: Request) -> str:
        """Behind a proxy, count from the right: anything further left can be faked."""
        sent = [x.strip() for x in request.headers.get("x-forwarded-for", "").split(",") if x.strip()]
        if proxies and len(sent) >= proxies:
            return sent[-proxies]
        return request.client.host if request.client else "unknown"

    def find(contractor: str) -> Contractor:
        if contractor not in contractors:
            raise HTTPException(404)
        return contractors[contractor]

    def open_link(key: str) -> tuple[Contractor, dict]:
        r = store.by_link(key)
        if r is None or r["contractor"] not in contractors:
            raise HTTPException(404)
        c = contractors[r["contractor"]]
        if r["draft"] is None:
            blocks = [] if r["reasons"] else (pricing_blocks(c, date.today()) if r["job"] == "flooring"
                                              else [f"{JOBS[r['job']].name} isn't priced by this tool yet"])
            r["no_price"] = "A person should look first." if r["reasons"] else "; ".join(blocks) or "It was off when this arrived."
        return c, r

    @app.exception_handler(HTTPException)
    async def not_found(request: Request, exc: HTTPException):
        text = ("This link has expired or was replaced by a newer email." if request.url.path.startswith("/r/")
                else "There is nothing at this address.")
        return HTMLResponse(pages.message("Page not found" if exc.status_code == 404 else "That didn't work", text),
                            exc.status_code)

    @app.get("/healthz")
    def healthz():
        return {"ok": True, "contractors": len(contractors), "settings_refused": len(problems),
                "emails_waiting": len(store.unsent())}

    @app.get("/c/{contractor}")
    def form(contractor: str):
        return HTMLResponse(pages.form(find(contractor), MAX_PHOTOS))

    def answer(status: int, **data) -> JSONResponse:
        # No cookies are used, so any page may read the reply. Some site
        # builders run pasted code in a box where even our own page needs this.
        return JSONResponse(data, status, {"Access-Control-Allow-Origin": "*"})

    @app.post("/c/{contractor}/requests")
    async def submit(contractor: str, request: Request, later: BackgroundTasks):
        c = find(contractor)
        size = request.headers.get("content-length", "")
        if not size.isdecimal():
            return answer(411, error="Please try again.")
        if int(size) > MAX_BODY:
            return answer(413, error="Those photos are too large. Please send fewer.")
        now, seen = time.time(), visits[visitor(request)]
        while seen and seen[0] < now - 3600:
            seen.popleft()
        if len(seen) >= PER_VISITOR_HOUR or store.count_today(c.id) >= PER_CONTRACTOR_DAY:
            return answer(429, error=f"We can't take another request online right now. Please call {c.phone}.")
        try:
            sent = await request.form(max_files=MAX_PHOTOS, max_fields=2, max_part_size=100_000)
        except (MultiPartException, HTTPException):
            return answer(400, error="Please try again with fewer photos.")
        try:
            raw = json.loads(str(sent.get("request", "")))
            if not isinstance(raw, dict):
                raise ValueError
        except (ValueError, RecursionError):
            return answer(400, error="Please fill in the form.")
        if raw.get("website"):          # a hidden box only robots fill in
            return answer(200, ok=True)
        photos = []
        for f in sent.getlist("photos"):
            data = b"" if isinstance(f, str) else await f.read(MAX_PHOTO + 1)
            if len(data) > MAX_PHOTO or image_type(data) is None:
                return answer(400, error="One of the photos can't be used. Please send JPEG or PNG photos.")
            photos.append(data)
        try:
            if raw.get("job") not in c.jobs:
                raise BadAnswer("Please choose a project.")
            job = JOBS[raw["job"]]
            answers = clean(job, raw.get("answers"))
            contact = {}
            for k, name, needed in (("name", "your name", True), ("email", "your email", True),
                                    ("address", "the project address", True), ("phone", "your phone", False)):
                v = one_line(raw[k])[:200] if isinstance(raw.get(k), str) else ""
                if needed and not v:
                    raise BadAnswer(f"Please enter {name}.")
                contact[k] = v
            if not is_email(contact["email"]):
                raise BadAnswer("Please check your email address.")
        except BadAnswer as e:
            return answer(400, error=str(e))

        why, draft, today = reasons(job, answers, len(photos)), None, date.today()
        if job.id == "flooring" and not why and not pricing_blocks(c, today):
            try:
                draft = {**asdict(draft_flooring(c, answers, today)), "tax_note": c.flooring["tax_note"].strip(),
                         "markup_pct": str(c.flooring["markup_pct"])}
            except Stop as s:
                why.append(s.message)
        rid = await run_in_threadpool(store.add, c.id, job.id, answers, contact, why, draft, photos)
        seen.append(now)
        later.add_task(notify, rid)
        response = answer(200, ok=True)
        response.background = later
        return response

    @app.get("/r/{key}")
    def review(key: str):
        c, r = open_link(key)
        return HTMLResponse(pages.review(c, r, key))

    @app.get("/r/{key}/photo/{n}")
    def photo(key: str, n: int):
        _, r = open_link(key)
        if not 0 <= n < r["photos"]:
            raise HTTPException(404)
        path = store.photo(r["id"], n)
        with open(path, "rb") as f:
            kind = image_type(f.read(8))
        return FileResponse(path, media_type=kind)

    @app.post("/r/{key}/approve")
    async def approve(key: str, request: Request):
        c, r = open_link(key)
        if r["draft"] is None or r["status"] != "new":
            return RedirectResponse(f"/r/{key}", 303)
        sent = await request.form(max_files=0, max_fields=6, max_part_size=10_000)
        entered = {k: str(sent.get(k, "")).strip() for k in ("low", "high", "note")}
        low, high = (entered[k].replace(",", "").replace("$", "") for k in ("low", "high"))
        error = ""
        if sent.get("checked") != "yes":
            error = "Please tick the box to say you checked it."
        elif not (low.isdecimal() and high.isdecimal() and len(low) < 8 and len(high) < 8 and 0 < int(low) <= int(high)):
            error = "Enter whole dollars, with the low figure no higher than the high one."
        elif r["draft"]["valid_until"] < date.today().isoformat():
            error = "The prices behind this draft have expired. Reply by email instead."
        else:
            try:
                check_license(int(high), list(c.licenses))
            except Stop as s:
                error = s.message
        if error:
            return HTMLResponse(pages.review(c, r, key, error, entered), 400)
        low, high = int(low), int(high)
        outcome = {"low": low, "high": high, "note": entered["note"][:1000]}
        if store.move(r["id"], "new", "sending", outcome):
            subject, body = pages.price_email(c, r, low, high, outcome["note"])
            try:
                await run_in_threadpool(mailer.send, r["contact"]["email"], subject, body, c.email, c.name)
            except Exception as e:
                log.error("Price email for %s failed: %s", r["id"], type(e).__name__)
                store.move(r["id"], "sending", "new")
                return HTMLResponse(pages.review(c, r, key, "The email didn't go out. Please try again.", entered), 502)
            store.move(r["id"], "sending", "sent", outcome)
        return RedirectResponse(f"/r/{key}", 303)

    @app.post("/r/{key}/close")
    def close(key: str):
        _, r = open_link(key)
        store.move(r["id"], "new", "closed")
        return RedirectResponse(f"/r/{key}", 303)

    app.mount("/static", StaticFiles(directory=HERE / "static"))
    return app


def from_environment() -> FastAPI:
    env = os.environ.get
    data = Path(env("DATA_DIR", str(ROOT / "out/web")))
    mailer = Mailer(data / "outbox", env("SMTP_HOST", ""), int(env("SMTP_PORT", "587")), env("SMTP_USER", ""),
                    env("SMTP_PASSWORD", ""), env("MAIL_FROM", "requests@example.com"))
    base = env("BASE_URL", "http://localhost:8000")
    if base.startswith("https://") and not (mailer.host and env("MAIL_FROM")):
        raise ValueError("a public address needs SMTP_HOST and MAIL_FROM, or requests would go nowhere")
    return make_app(Path(env("CONTRACTORS_DIR", str(ROOT / "sample/contractors"))), data, base, mailer,
                    int(env("KEEP_DAYS", "180")), int(env("PROXIES", "0")))


def __getattr__(name: str):
    # Built on first use, so tests can import make_app without touching disk.
    if name == "app":
        globals()["app"] = from_environment()
        return globals()["app"]
    raise AttributeError(name)
