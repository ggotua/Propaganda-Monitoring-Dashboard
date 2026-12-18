"""Per-outlet politeness policy for the web walks (D-052).

The interactive default request delay (``BrowserFetcher.delay_s``, from ``--delay``) is fine for an
outlet that answers happily, but a SPEC-023 backfill hammers one host thousands of times in a row.
Rustavi 2 answered the 2026-12-06 backfill with HTTP 429 for roughly an hour of wall clock because the
walk kept the generic delay while the outlet wanted a much slower pace.

This module is the single place that says how hard each outlet may be pushed, so the CLI, the chain
runner and any future caller read one table instead of scattering numbers:

* ``OUTLET_DELAY_OVERRIDES`` — a per-outlet floor for the request delay. A caller passes its own
  default (``--delay``); an outlet in this table gets the larger of the two, so a manual override can
  still slow things down but never speeds a resting outlet back up.
* ``RATE_LIMIT_COOLDOWN`` — how long a 429/503 rests the outlet for the whole chain session. The
  backfill circuit breaker records the block on the cursor and refuses to spend a request on that
  outlet until the cooldown has passed (D-052).
"""

from __future__ import annotations

from datetime import timedelta

# Per-outlet request-delay floors, in seconds, keyed by source id. Rustavi 2 asked (via 429) for a pace
# well above the interactive default; six seconds is the interval that stopped the hammering.
OUTLET_DELAY_OVERRIDES: dict[str, float] = {
    "rustavi2": 6.0,
}

# How long a rate block (HTTP 429/503) rests an outlet before the chain may walk it again. Long enough to
# outlast the block seen on 2026-12-06 (first 429 20:57, still blocked an hour later) with margin.
RATE_LIMIT_COOLDOWN = timedelta(hours=6)


def delay_for(source_id: str, default: float) -> float:
    """Return the request delay (seconds) to use for an outlet.

    Args:
        source_id: Configured source key.
        default: The caller's own delay (``--delay``), used when the outlet has no override.

    Returns:
        The larger of ``default`` and the outlet's override, so a manual override only ever slows an
        outlet and never speeds a resting one back up.
    """
    override = OUTLET_DELAY_OVERRIDES.get(source_id)
    if override is None:
        return default
    return max(default, override)
