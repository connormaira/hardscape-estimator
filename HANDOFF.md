# Handoff

Updated 2026-12-31.

- **Works offline:** price list, patio quantities, all checks, reply drafting, approve/edit/reject, activity log, AI off switch, 20 inquiries.
- **Tested live:** all 25 live tests passed in one run on Claude Opus 5.6 (December 28, 2026, about $0.13). The two reply tests were run again after the wording rule for ballparks was added.
- **Added December 31, 2026, offline only:** the follow-up conversation (`conversation.py`, `chat.py`), 14 scripted conversations, and a page that plays back four of them (`demo/`). It has not been tested against the real model.
- **Next:** run the 14 paid conversation tests (`EST_LIVE=1 python -m pytest tests/test_live.py -k conversation -s`), then record a demo. Walkways are the next job type.
