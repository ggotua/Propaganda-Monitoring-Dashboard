"""Build the public pilot site pages in ``site/`` from the committed reports and tables."""

from __future__ import annotations

from pathlib import Path

from gtaf.presentation.pilot_site import build_pilot_site


def main() -> int:
    """Regenerate the landing pages, report copies, and rendered expert briefs."""
    root = Path(__file__).resolve().parents[1]
    written = build_pilot_site(root / "reports" / "pilot-2026-11", root / "site")
    for path in written:
        print(path.relative_to(root))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
