# Requests from contractors' websites

One service for every contractor. Each one gets a settings file and one line to paste into their site. The homeowner fills in a form; the contractor gets an email with a private link. No AI is used.

## Try it

```bash
pip install -r requirements.txt
uvicorn web.app:app --app-dir src --no-access-log
```

Open http://localhost:8000/c/sample-floors and send a request. With no mail server set, emails are saved as text files in `out/web/outbox`. Open the private link from there.

## Put it on a site

```html
<script src="https://YOUR-HOST/static/embed.js" data-contractor="sample-floors"></script>
```

- **Google Sites:** Insert, then Embed, then Embed code. Paste the line, and drag the box tall enough for the form.
- **Anywhere that blocks code:** link a button to `https://YOUR-HOST/c/sample-floors`.

## Add a contractor

Copy a file from `sample/contractors/` into your private folder, change it, and restart. `jobs` can hold `flooring`, `walls_closets`, `tile`, `vanity`, `shower`, `bathroom`, `kitchen` and `other`. A file with a mistake is refused and named in the log; the others keep working. Keep real files out of git (`private/` is ignored).

## Flooring prices

Only flooring has a price, for vinyl plank and laminate. The contractor sees a low and a high figure, can change both, and nothing reaches the homeowner until they approve. Prices stay off until the file has:

1. `"on": true`, a `tax_note`, and current prices with a source and dates.
2. At least three different finished flooring jobs, each with its real price inside the range the tool works out.

To see why prices are off, open any flooring request on the private page.

A price is also withheld when the homeowner reports water, moving walls or pipes, old vinyl, a house built before 1978, a floor that dips, or "not sure" on any of these, and when there are no photos.

## Settings for hosting

| Name | What it is |
|---|---|
| `BASE_URL` | The public address, starting with https:// |
| `CONTRACTORS_DIR` | Folder of settings files |
| `DATA_DIR` | Folder for requests and photos; must survive restarts |
| `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM` | Mail server; required for an https address |
| `KEEP_DAYS` | Requests and photos are deleted after this many days (180) |
| `PROXIES` | How many trusted proxies sit in front, so visitor limits work (0) |

Run one copy only: visitor limits are kept in memory. Limits are 5 requests an hour per visitor and 50 a day per contractor.

```bash
docker build -f Dockerfile.web -t contractor-requests .
docker run --rm -p 8000:8000 contractor-requests
```

## What it doesn't do

- It can't tell whether an address, a size or a photo is real.
- It sends nothing to the homeowner except an approved price.
- Anyone holding a private link can open that request, so links stop working after 30 days.
