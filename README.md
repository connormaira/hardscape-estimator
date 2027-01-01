# hardscape-estimator

Turns a homeowner's message into a line-item hardscaping estimate, or a clear reason why there isn't one. Paver patios are the first job type.

A Claude model does two small jobs: it finds facts in the message and words the reply. Plain code checks its work and does all the pricing.

**Tested live:** on December 28, 2026, all 25 live tests passed in one run on Claude Opus 5.6: 20 invented inquiries, three sample messages and two replies. The messages were short and invented, so this doesn't measure accuracy on real customers.

The follow-up conversation was tested live on December 30, 2026, with 30 invented conversations. None showed a wrong price. The runs found two bugs, both fixed: it asked again about work the homeowner had already dropped, or had insisted on. One expected result was also corrected to match the hand-over rule. All 30 have now passed, though not in a single run, and some passed before the fixes were made.

## What it refuses to do

A price is shown only when every check passes, in this order:

| Check | Stops when |
|---|---|
| Reading | The model's answer is cut off, refused or the wrong shape |
| Scope | The message mentions work it can't price, such as gas, electrical or walls |
| Facts | A measurement is missing, unclear, not in whole or decimal feet, or not in the customer's own words |
| Settings | A contractor setting is missing or out of range |
| Price | A price is missing, expired, undated, unsourced or in the wrong unit |
| License | The total reaches a North Carolina limit the contractor isn't licensed for |

## The reply

The model writes an opening and a closing. Code writes everything between them: size, price, what's included and any questions. Wording that contains a figure, a promise or a link is rejected, and so is calling a ballpark an estimate. After two rejections, a plain fixed wording is used.

The contractor then types `approve`, `edit` or `reject`. Approving saves a text file. Nothing here can send a message.

**What it doesn't catch:** odd or wrong statements in the reply's ordinary words, a measurement the customer got wrong, or conditions only a site visit shows. Until the contractor records a site visit, the result is labeled a ballpark.

## The conversation

When something is missing, the tool asks, reads the answer and carries on:

- An answer to a question fills the gap.
- A changed size, or work the homeowner takes back, is repeated to them. There is no price until they say yes.
- Work it can't price, such as a fire pit, gets one question: price the patio without it? Walls, slopes and old slabs always go to the contractor.
- After two rounds of questions, or anything it can't place, the contractor takes over.

The model only reads each message. Code decides what it means, and a plain "yes" or "no" never goes to the model. The contractor approves every reply.

```bash
PYTHONPATH=src python -m estimator.chat sample/conversation.json
```

[Try the recorded demo](https://connormaira.github.io/hardscape-demo.html). It plays back four recorded conversations in your browser, from `demo/index.html`. The readings behind them were written by hand, and the page says so.

## On a contractor's website

A small web service puts a request form on any contractor's site, with one settings file per contractor and no AI. Flooring can have a draft price range that only the contractor sees. See [docs/web-service.md](docs/web-service.md).

## Run it

Needs Python 3.12.

```bash
pip install -r requirements.txt
python -m pytest -q
PYTHONPATH=src python -m estimator sample/inquiry_good.json
PYTHONPATH=src python -m estimator sample/inquiry_good.json --review
```

These use the sample readings, make no model calls and cost nothing. Add `--live` to use the Claude API, which costs money and needs `ant auth login` or `ANTHROPIC_API_KEY` ([ant CLI](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart)). Set `EST_AI_OFF=1` to block every model call.

Also try `inquiry_missing_size`, `inquiry_gas_line` and `inquiry_license_limit`.

With Docker:

```bash
docker build -t hardscape-estimator .
docker run --rm hardscape-estimator
docker run --rm hardscape-estimator python -m pytest -q
```

## Tests

`evals/inquiries.jsonl` holds 20 invented inquiries with known outcomes. The offline tests use readings written by hand, so they test the checks and not the model. `evals/conversations.jsonl` does the same for 14 conversations. `evals/messy_conversations.jsonl` holds 16 more in rougher wording, for the paid tests only. Set `EST_LIVE=1` to run the paid tests against the real model.

## Changing the page

The page is `demo/page.ts`, in plain TypeScript. After a change there or to the rules:

```bash
PYTHONPATH=src python -m estimator.record
cd demo && npm install && npm run build
```

A test fails if the page no longer matches what the code does.

## Adding a job type

Write one module in `src/estimator/jobs/` with its required measurements, settings and quantity formulas, then list it in `jobs/__init__.py`. The checks are shared.

## Data

The contractor, customers and prices are invented. License limits come from [G.S. 87-1](https://www.ncleg.gov/EnactedLegislation/Statutes/HTML/BySection/Chapter_87/GS_87-1.html) and [G.S. 89D](https://www.ncleg.gov/enactedlegislation/statutes/html/bychapter/chapter_89d.html), checked December 29, 2026. This is not legal advice.

## License

[MIT](LICENSE)
