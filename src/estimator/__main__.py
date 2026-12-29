"""python -m estimator <inquiry.json> [options]

Exit codes: 0 estimate, 1 stopped or needs information, 2 bad input file.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import date
from pathlib import Path

from . import estimate, read_message, render, reply, review
from .log import Log
from .pricebook import PriceBook
from .stops import NeedsInfo, Stop


def _tokens(usage) -> dict:
    return {"tokens_in": usage.input_tokens, "tokens_out": usage.output_tokens}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="estimator")
    ap.add_argument("inquiry", type=Path)
    ap.add_argument("--profile", type=Path, default=Path("sample/profile.json"))
    ap.add_argument("--prices", type=Path, default=Path("sample/prices.csv"))
    ap.add_argument("--today", type=date.fromisoformat, default=date.today())
    ap.add_argument("--reply", action="store_true", help="also draft a reply to the customer")
    ap.add_argument("--review", action="store_true", help="draft a reply, then approve, edit or reject it")
    ap.add_argument("--live", action="store_true",
                    help="use the Claude API to read the message and word the reply (costs money)")
    ap.add_argument("--out", type=Path, default=Path("out"))
    a = ap.parse_args(argv)
    try:
        inquiry = json.loads(a.inquiry.read_text(encoding="utf-8"))
        profile = json.loads(a.profile.read_text(encoding="utf-8"))
        message, contractor = inquiry["message"], inquiry["contractor"]
        reading = None if a.live else inquiry["reading"]
    except (OSError, ValueError, KeyError) as e:
        print(f"Can't use the input: {e!r}", file=sys.stderr)
        return 2

    run_id = uuid.uuid4().hex[:12]
    log = Log(a.out / "log.jsonl" if a.review or a.live else None, run_id)
    client = None
    if a.live:
        import anthropic
        client = anthropic.Anthropic()
    try:
        if reading is None:
            reading, usage = read_message.read(message, profile["job_type"], client)
            log.add("read", **_tokens(usage))
        result = estimate.build(message, reading, contractor, profile,
                                PriceBook.load(a.prices), a.today)
        log.add("estimate", total=str(result.total))
        print(render.estimate(result), end="")
    except NeedsInfo as s:
        log.add("questions", count=len(s.questions))
        print(render.stop(s), end="")
        result = s
    except Stop as s:
        log.add("stop", check=s.gate)
        print(render.stop(s), end="")
        return 1

    code = 1 if isinstance(result, NeedsInfo) else 0
    if a.reply or a.review:
        try:
            d = reply.draft(message, result, client)
        except Stop as s:
            log.add("no_reply", check=s.gate)
            print(f"\nNo reply drafted: {s.message}.")
            return code
        for used in d.usage:
            log.add("word_reply", **_tokens(used))
        log.add("draft", written_by=d.written_by, rejected=len(d.rejected))
        if not a.review:
            print("\n--- Draft reply, not approved ---\n\n" + d.text, end="")
        elif review.decide(d):
            path = review.save(d, a.out, run_id)
            log.add("approved", written_by=d.written_by)
            print(f"Approved and saved to {path}. Nothing was sent.")
        else:
            log.add("not_approved")
            print("Not approved. Nothing was saved or sent.")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
