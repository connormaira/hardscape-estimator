"""One JSON line per step. The customer's message and the drafts are left out,
so the log can be kept or shown without exposing anyone."""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


class Log:
    def __init__(self, path: Path | None, run_id: str):
        self.path, self.run_id = path, run_id

    def add(self, step: str, **data) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        rec = {"time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
               "run": self.run_id, "step": step, **data}
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec) + "\n")
