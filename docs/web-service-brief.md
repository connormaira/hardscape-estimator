# Build brief: requests from contractors' websites

1. **Context.** The estimator runs in a terminal and prices one rectangular paver patio. Its checks assume hardscaping. The first real contractor is a remodeler.
2. **Goal.** A homeowner fills in a short form on any contractor's site. The contractor gets an email, reviews the request, and decides what the homeowner hears. Flooring can have a draft price range that only the contractor sees.
3. **Done when** the tests show that:
   - one snippet loads the form inside another site;
   - a second contractor works by adding only a settings file;
   - no price reaches the homeowner's browser, or any email to them, before approval;
   - flooring prices stay off until three finished jobs land inside the tool's range;
   - a request is kept, and its email retried, when sending fails.
4. **Boundaries.** No AI calls, payments, accounts or texts. Real settings files stay out of git. The form collects contact details and photos, so they are deleted after a set number of days.
5. **Autonomy.** Everything runs locally with invented contractors. Hosting, sending real email and changing a real site each need the owner's yes.
6. **Verification.** `pytest`, plus the form and snippet in a real browser.
7. **Ship artifact.** `src/web/`, `Dockerfile.web`, and `docs/web-service.md`.
8. **Handoff.** `HANDOFF.md`.
