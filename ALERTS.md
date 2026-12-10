# Alerts

Operational alerts, oldest first. Written by the scheduled daily web collection (SPEC-024 FR-10) and
by nothing else; a human reads this file, not a mail client. The live state is
`data/collection-health.json` and the marker `data/COLLECTION-ALERT.txt`; this file is the history.

An `alert:` block is appended when a threshold is crossed. A `cleared:` block is appended by the first
clean run after it, and the banner at the top of `docs/STATUS.md` is removed at the same moment.
