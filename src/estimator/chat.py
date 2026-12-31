"""python -m estimator.chat <conversation.json> [options]

Shows a saved conversation: each message, what the tool decided and the drafted
reply. With --say, adds the homeowner's next message and saves it to the file.

The file holds the customer's words, so keep real ones out of git (use private/).
Exit codes: 0 estimate, 1 anything else, 2 bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid
from datetime import date
from pathlib import Path

from . import read_message, render, reply, review
from .conversation import Conversation, Turn
from .log import Log
from .pricebook import PriceBook
from .stops import Stop


def draft(c: Conversation, turn: Turn, client=None) -> reply.Draft:
    """The reply for the contractor to approve."""
    if turn.kind == "handover":
        return reply.Draft(*reply.HANDOVER, "handover", "plain wording")
    return reply.draft(c.messages[turn.message], turn.result, client, follow_up=turn.message > 0)


def show(c: Conversation, turn: Turn, d: reply.Draft) -> str:
    out = [f"## Message {turn.message + 1}", "", "Homeowner: " + c.messages[turn.message], ""]
    out += [f"Note for the contractor: {x}\n" for x in turn.notes]
    if turn.kind == "handover":
        return "\n".join(out + [f"Over to you. Stopped by the {turn.result.gate} check: "
                                f"{turn.result.message}.", "",
                                "Suggested reply, not approved:", "", d.text])
    if turn.kind == "estimate":
        out.append(render.estimate(turn.result))
    return "\n".join(out + ["Draft reply, not approved:", "", d.text])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="estimator.chat")
    ap.add_argument("conversation", type=Path)
    ap.add_argument("--say", help="the homeowner's next message")
    ap.add_argument("--profile", type=Path, default=Path("sample/profile.json"))
    ap.add_argument("--prices", type=Path, default=Path("sample/prices.csv"))
    ap.add_argument("--today", type=date.fromisoformat, default=date.today())
    ap.add_argument("--review", action="store_true", help="approve, edit or reject the last reply")
    ap.add_argument("--live", action="store_true",
                    help="use the Claude API for the new message (costs money)")
    ap.add_argument("--out", type=Path, default=Path("out"))
    a = ap.parse_args(argv)
    try:
        saved = json.loads(a.conversation.read_text(encoding="utf-8"))
        profile = json.loads(a.profile.read_text(encoding="utf-8"))
        c = Conversation(saved["contractor"], profile, PriceBook.load(a.prices), a.today)
        messages = [(m["text"], m.get("reading")) for m in saved["messages"]]
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f"Can't use the input: {e!r}", file=sys.stderr)
        return 2
    except Stop as s:
        print(render.stop(s), end="")
        return 1
    if not messages and a.say is None:
        print("Can't use the input: there are no messages", file=sys.stderr)
        return 2

    run_id = uuid.uuid4().hex[:12]
    log = Log(a.out / "log.jsonl" if a.review or a.live else None, run_id)
    client = None
    if a.live:
        import anthropic
        client = anthropic.Anthropic()
    try:
        for i, (text, reading) in enumerate(messages):
            turn = c.add(text, reading)
            if a.say is not None or i < len(messages) - 1:
                print(show(c, turn, draft(c, turn)))
    except ValueError as e:
        print(f"Can't use the input: {e}", file=sys.stderr)
        return 2
    if a.say is not None:
        if c.closed:
            print("A person has taken over this conversation, so nothing was added.", file=sys.stderr)
            return 1
        reading = None
        if c.needs_reading(a.say):
            if client is None:
                print("Reading a new message needs --live. Only a plain yes or no doesn't.",
                      file=sys.stderr)
                return 2
            try:
                reading, usage = read_message.read_turn(a.say, c.asked, c.job.NAME, client)
                log.add("read", tokens_in=usage.input_tokens, tokens_out=usage.output_tokens)
            except Stop as s:
                log.add("stop", check=s.gate)
                print(render.stop(s) + "Nothing was added to the conversation.")
                return 1
        turn = c.add(a.say, reading)
        saved["messages"].append({"text": a.say, "reading": reading})
        a.conversation.write_text(json.dumps(saved, indent=2, ensure_ascii=False) + "\n",
                                  encoding="utf-8")
    d = draft(c, turn, client)
    log.add(turn.kind, message=turn.message + 1,
            **({"check": turn.result.gate} if turn.kind == "handover" else {}))
    for used in d.usage:
        log.add("word_reply", tokens_in=used.input_tokens, tokens_out=used.output_tokens)
    print(show(c, turn, d))
    if a.review:
        if review.decide(d):
            print(f"Approved and saved to {review.save(d, a.out, run_id)}. Nothing was sent.")
            log.add("approved", written_by=d.written_by)
        else:
            print("Not approved. Nothing was saved or sent.")
            log.add("not_approved")
    return 0 if turn.kind == "estimate" else 1


if __name__ == "__main__":
    raise SystemExit(main())
