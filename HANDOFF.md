# Handoff

Updated 2026-12-31.

- **Works offline:** price list, patio quantities, all checks, reply drafting, approve/edit/reject, activity log, AI off switch, 20 inquiries.
- **Tested live:** all 25 live tests passed in one run on Claude Opus 5.6 (December 28, 2026, about $0.13). The two reply tests were run again after the wording rule for ballparks was added.
- **Added December 30, 2026:** the follow-up conversation (`conversation.py`, `chat.py`), 14 scripted conversations, and a page that plays back four of them (`demo/`).
- **Conversations tested live:** 30 invented ones on Claude Opus 5.6, with no wrong price. Two bugs were found and fixed. All 30 have passed, but not in a single run, and some before the fixes. The 25 earlier live tests were not run again.
- **Added January 1, 2027:** a request form for contractors' sites and a flooring price range (`src/web/`, `docs/web-service.md`). Not hosted, and no real email has been sent.
- **Next:** record a demo. Walkways are the next job type.
