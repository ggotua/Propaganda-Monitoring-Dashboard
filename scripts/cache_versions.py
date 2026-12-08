"""Read-only: body-cache extractor-version distribution and the stale count.

A ``--bodies`` pass refuses to run (mixed versions) when any cached body is not at the
current ``EXTRACTOR_VERSION``. The unattended chain (``scripts/run_body_backfill_chain.ps1``)
reads ``stale=`` here and aborts before the backfill if it is non-zero. Writes nothing.
"""

from __future__ import annotations

from pathlib import Path

from gtaf.domain.web import EXTRACTOR_VERSION
from gtaf.infrastructure.web_body_cache import WebBodyCache


def main() -> int:
    distribution = WebBodyCache(Path("data/web-body")).versions()
    stale = sum(c for v, c in distribution.items() if v != str(EXTRACTOR_VERSION))
    print(f"stale={stale}")
    print(f"current={EXTRACTOR_VERSION}")
    print(f"dist={distribution}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
