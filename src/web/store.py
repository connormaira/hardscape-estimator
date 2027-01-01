"""Requests and photos on disk. Each page link holds a random key; only its
fingerprint is stored, and every new email replaces the old link."""
from __future__ import annotations

import hashlib
import json
import secrets
import shutil
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path

LINK_DAYS = 30
DAY = 86400


class Store:
    def __init__(self, folder: Path):
        self.folder = folder
        folder.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS requests (
                id TEXT PRIMARY KEY, contractor TEXT NOT NULL, created REAL NOT NULL,
                job TEXT NOT NULL, answers TEXT NOT NULL, contact TEXT NOT NULL,
                reasons TEXT NOT NULL, draft TEXT, photos INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'new', outcome TEXT,
                notified INTEGER NOT NULL DEFAULT 0, link TEXT, link_until REAL)""")

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.folder / "requests.db", timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def _row(row: sqlite3.Row | None) -> dict | None:
        if row is None:
            return None
        out = dict(row)
        for key in ("answers", "contact", "reasons", "draft", "outcome"):
            out[key] = json.loads(out[key]) if out[key] else None
        return out

    def add(self, contractor: str, job: str, answers: dict, contact: dict, reasons: list[str],
            draft: dict | None, photos: list[bytes]) -> str:
        rid = secrets.token_hex(8)
        if photos:
            place = self.folder / "photos" / rid
            place.mkdir(parents=True)
            for n, data in enumerate(photos):
                (place / str(n)).write_bytes(data)
        with self._db() as db:
            db.execute("INSERT INTO requests (id, contractor, created, job, answers, contact, reasons, draft, photos)"
                       " VALUES (?,?,?,?,?,?,?,?,?)",
                       (rid, contractor, time.time(), job, json.dumps(answers), json.dumps(contact),
                        json.dumps(reasons), json.dumps(draft) if draft else None, len(photos)))
        return rid

    def get(self, rid: str) -> dict | None:
        with self._db() as db:
            return self._row(db.execute("SELECT * FROM requests WHERE id=?", (rid,)).fetchone())

    def count_today(self, contractor: str) -> int:
        with self._db() as db:
            return db.execute("SELECT COUNT(*) FROM requests WHERE contractor=? AND created>?",
                              (contractor, time.time() - DAY)).fetchone()[0]

    def new_link(self, rid: str) -> str:
        key = secrets.token_urlsafe(32)
        with self._db() as db:
            db.execute("UPDATE requests SET link=?, link_until=? WHERE id=?",
                       (self._mark(key), time.time() + LINK_DAYS * DAY, rid))
        return key

    def by_link(self, key: str) -> dict | None:
        with self._db() as db:
            return self._row(db.execute("SELECT * FROM requests WHERE link=? AND link_until>?",
                                        (self._mark(key), time.time())).fetchone())

    @staticmethod
    def _mark(key: str) -> str:
        return hashlib.sha256(key.encode()).hexdigest()

    def notified(self, rid: str) -> None:
        with self._db() as db:
            db.execute("UPDATE requests SET notified=1 WHERE id=?", (rid,))

    def unsent(self) -> list[str]:
        with self._db() as db:
            return [r[0] for r in db.execute("SELECT id FROM requests WHERE notified=0 ORDER BY created")]

    def move(self, rid: str, old: str, new: str, outcome: dict | None = None) -> bool:
        """Change status only from `old`, so two clicks can't send twice."""
        with self._db() as db:
            return db.execute("UPDATE requests SET status=?, outcome=? WHERE id=? AND status=?",
                              (new, json.dumps(outcome) if outcome else None, rid, old)).rowcount == 1

    def photo(self, rid: str, n: int) -> Path:
        return self.folder / "photos" / rid / str(n)

    def delete_older_than(self, days: int) -> int:
        with self._db() as db:
            old = [r[0] for r in db.execute("SELECT id FROM requests WHERE created<?", (time.time() - days * DAY,))]
            db.executemany("DELETE FROM requests WHERE id=?", [(r,) for r in old])
        for rid in old:
            shutil.rmtree(self.folder / "photos" / rid, ignore_errors=True)
        return len(old)
