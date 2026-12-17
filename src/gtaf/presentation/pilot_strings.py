"""Re-export of the pilot report's bilingual string table (SPEC-025 FR-11).

The table lives in :mod:`gtaf.application.pilot_strings` so the use case can check its ``ka``
completeness and hash it for FR-11a without importing the presentation layer; this module keeps the
presentation-side import path stable.
"""

from __future__ import annotations

from gtaf.application.pilot_strings import (
    STRING_TABLE,
    STRING_TABLE_EN,
    STRING_TABLE_KA,
    missing_ka_keys,
)

__all__ = ["STRING_TABLE", "STRING_TABLE_EN", "STRING_TABLE_KA", "missing_ka_keys"]
