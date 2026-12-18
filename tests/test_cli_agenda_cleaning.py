"""`gtaf agenda-cleaning` tests (SPEC-022 §22.3, FR-A4.1).

The command exists for one reason: George asked for twenty before/after pairs when he approved A4, and a cleaning
rule nobody can see is a rule nobody can check. These tests pin its two refusals and the file it writes.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from gtaf import cli
from gtaf.infrastructure.db import connect


def _insert_publication(db: Path, *, publication_id: str, title: str, published_at: str) -> None:
    """Store one publication row, as a collection run would."""
    conn = connect(db)
    try:
        conn.execute(
            "INSERT INTO publications (publication_id, source_id, url, title, published_at, "
            "body_chars, fetched_at) VALUES (?, 'imedi', ?, ?, ?, 10, ?)",
            [
                publication_id,
                f"https://imedi.ge/{publication_id}",
                title,
                datetime.fromisoformat(published_at),
                datetime(2026, 11, 2, 10, 0, 0),
            ],
        )
    finally:
        conn.close()


def test_an_invalid_date_is_a_configuration_error(tmp_path: Path) -> None:
    """Exit 2, not a traceback: the command is a reporting tool, not a script."""
    assert (
        cli.main(
            [
                "agenda-cleaning",
                "--db",
                str(tmp_path / "unused.duckdb"),
                "--start",
                "2026-13-01",
                "--end",
                "2026-11-30",
                "--out",
                str(tmp_path / "out.md"),
            ]
        )
        == cli.EXIT_CONFIG
    )


def test_an_empty_window_is_refused_rather_than_writing_an_empty_file(
    initialized_db: Path, tmp_path: Path
) -> None:
    """A file saying "nothing to clean" about a window with no publications would be a false statement."""
    out = tmp_path / "cleaning.md"
    assert (
        cli.main(
            [
                "agenda-cleaning",
                "--db",
                str(initialized_db),
                "--start",
                "2026-11-01",
                "--end",
                "2026-11-30",
                "--out",
                str(out),
            ]
        )
        == cli.EXIT_CONFIG
    )
    assert not out.exists()


def test_the_command_writes_the_before_after_pairs_it_was_asked_for(
    initialized_db: Path, tmp_path: Path, monkeypatch
) -> None:
    """FR-A4.1: the report names the outlet and shows what the cleaner took out."""
    bodies = tmp_path / "bodies"
    bodies.mkdir()
    monkeypatch.setattr(cli, "BODY_CACHE_ROOT", bodies)
    _insert_publication(
        initialized_db,
        publication_id="p1",
        title="ქირა გაიზარდა | Rustavi2",
        published_at="2026-11-05T09:00:00",
    )
    (bodies / "p1.txt").write_text("ბინის ფასი&nbsp;იზრდება #1TVSPORT", encoding="utf-8")

    out = tmp_path / "cleaning.md"
    code = cli.main(
        [
            "agenda-cleaning",
            "--db",
            str(initialized_db),
            "--start",
            "2026-11-01",
            "--end",
            "2026-11-30",
            "--limit",
            "20",
            "--out",
            str(out),
        ]
    )
    assert code == cli.EXIT_OK
    text = out.read_text(encoding="utf-8")
    assert "ქირა გაიზარდა | Rustavi2" in text, "the stored headline is shown as it was"
    assert "`Rustavi2`" in text, "and what was removed is named"
    after_title = text.split("**Title, after**", 1)[1].split("**Body, before**", 1)[0]
    assert "> ქირა გაიზარდა" in after_title, (
        "the outlet suffix is gone from the text the model reads"
    )
    assert "Rustavi2" not in after_title
