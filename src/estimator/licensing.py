"""North Carolina license limits for hardscape work. Checked 2026-12-29.

Landscape contractor, G.S. 89D-12 and 89D-13. The law names patios, walks and
retaining walls. A license is needed unless all contracts at one job site stay
under $30,000 over any 12 months. A general contractor with a building,
residential or public utilities classification is exempt.

General contractor, G.S. 87-1. A license is needed when the job costs $40,000
or more. A licensed landscape contractor is exempt for landscape work.

So with neither license, $30,000 is the limit that matters for hardscape.
"""
from __future__ import annotations

from decimal import Decimal

from .stops import Stop

LANDSCAPE_LIMIT = Decimal("30000")
GENERAL_LIMIT = Decimal("40000")
EXEMPT_GC_CLASSES = {"building", "residential", "public_utilities"}
LICENSES = {"landscape", "gc_building", "gc_residential", "gc_public_utilities",
            "gc_other"}


def check(job_total: Decimal, prior_12mo: Decimal, licenses: list[str]) -> None:
    unknown = sorted(set(licenses) - LICENSES)
    if unknown:
        raise Stop("license", f"unknown license: {unknown}")
    if prior_12mo < 0:
        raise Stop("license", "earlier work at this site can't be below zero")
    landscape = "landscape" in licenses
    gc = any(x.startswith("gc_") for x in licenses)
    exempt_gc = any(x.removeprefix("gc_") in EXEMPT_GC_CLASSES for x in licenses)

    if job_total + prior_12mo >= LANDSCAPE_LIMIT and not (landscape or exempt_gc):
        raise Stop("license", "work at this site reaches $30,000 within 12 months, "
                              "which needs a landscape contractor license (G.S. 89D)")
    if job_total >= GENERAL_LIMIT and not (gc or landscape):
        raise Stop("license", "this job reaches $40,000, which needs a general "
                              "contractor license (G.S. 87-1)")
