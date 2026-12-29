from __future__ import annotations

from .estimate import Estimate
from .facts import CUSTOMER, label
from .stops import NeedsInfo, Stop


def estimate(e: Estimate) -> str:
    kind = "Estimate" if e.site_visited else "Ballpark, before a site visit"
    out = [f"# {e.job_type.replace('_', ' ').capitalize()}: {kind}", "",
           "For the contractor's review. Not a bid, and not sent to anyone.", "",
           "| Line | Quantity | Unit price | Cost | How the quantity was worked out | Price source |",
           "| --- | ---: | ---: | ---: | --- | --- |"]
    for x in e.lines:
        p = x.price
        out.append(f"| {p.description} | {x.amount:,} {p.unit} | ${p.unit_price:,.2f} | "
                   f"${x.cost:,.2f} | {x.working} | {p.source}, {p.priced_on} |")
    out += [f"| Subtotal | | | ${e.subtotal:,.2f} | | |",
            f"| Markup | | {e.markup_pct}% | ${e.markup:,.2f} | | Contractor setting |",
            f"| **Total** | | | **${e.total:,.2f}** | | |", "",
            f"Prices hold until {e.valid_until}.", "", "Measurements used:", ""]
    for f in e.facts.values():
        where = f'customer wrote "{f.quote}"' if f.source == CUSTOMER else "entered by contractor"
        out.append(f"- {label(f.field).capitalize()}: {f.value} ft ({where})")
    if e.excluded:
        out += ["", "Not included: " + ", ".join(x.replace("_", " ") for x in e.excluded) + "."]
    return "\n".join(out) + "\n"


def stop(s: Stop) -> str:
    if isinstance(s, NeedsInfo):
        return "# No estimate yet\n\nAsk first:\n\n" + "".join(f"- {q}\n" for q in s.questions)
    return f"# No estimate\n\nStopped by the {s.gate} check: {s.message}.\n"
