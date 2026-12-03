# AGENTS.md

GTAF — Georgian TV Agenda & Framing. A pipeline that collects Georgian TV captions + web
publications, cuts them into segments, analyses them (topics/actors/networks/stance), and renders
reports. The authoritative spec lives in `docs/`, not in code comments.

## Read first (they are the real source of truth)

- `docs/steering/principles.md` — non-negotiable rules. **Never weaken an assertion, CHECK or
  threshold to make a test pass**; "never guess a classification" (use `NULL`/`unknown`).
- `docs/steering/conventions.md` — naming, layering, error/exit-code, SQL, logging, test, commit rules.
- `docs/steering/decisions.md` — append-only ADRs (`D-###`). Decisions bind; never reverse one quietly.
- `APP-OVERVIEW.md`, `docs/STATUS.md` — architecture and current state (STATUS.md is dated and partly stale).
- Specs in `docs/specs/SPEC-*.md` carry a rigor tag (`[SW]`/`[DA]`/`[ML]`) that selects the gate set.

## Workflow gate: `.status` files authorise work

A document that "looks finished" is **not** approved. Only the sibling `.status` file containing
`approved` (e.g. `docs/specs/SPEC-018.status`) authorises implementation. Check it before building
against a spec.

Earlier delegation of approvals ended with D-047. Only George sets a `.status` file to `approved`.

## Commands

- Environment: **use `uv`, never `pip`** (pip's networking hangs on this machine). Install with
  `uv pip install --python .venv\Scripts\python.exe -r requirements.lock`. Regenerate the lock with
  `uv pip freeze --python .venv\Scripts\python.exe`. `python -m venv` fails here — use `--without-pip`.
- Entry point: `gtaf <subcommand>` (or `python -m gtaf`). Run `gtaf --help` for the full list
  (`collect`, `segment`, `topics`, `report`, `stance`, `validate`, `ingest-web`, `report-public`, …).
- Tests: `pytest`. In the sandboxed shell add `--basetemp=.tmp\pytest` (the workspace root denies
  pytest its temp-dir deletes; recreate `.tmp` when poisoned). `pythonpath = ["src"]` is already set.
  Single test: `pytest tests/test_cli.py::<name>`.
- Lint/format/type: `ruff check .`, `ruff format .` (line length 100), `mypy` (strict, `src/` only).
  Run `ruff -> mypy -> pytest` in that order.

## Architecture (not obvious from filenames)

- Layered modular monolith: `domain/` (stdlib only — importing duckdb/pydantic there is a design
  error), `application/` (depends on protocols it declares), `infrastructure/` (adapters),
  `presentation/` (talk to use cases, never SQL), `cli.py` = the single composition root.
- **One DuckDB writer** (`data/gtaf.duckdb`). Collection is *exclusive*: nothing else may open the
  DB while `gtaf collect` runs. Readers open `read_only=True`. A lock collision fails loudly (exit 4).
- Schema is version-gated; migrations are append-only in `src/gtaf/infrastructure/migrations/`.
- Segments exist in two methods (`fixed` control + `drift` active) distinguished by `seg_method`.
  **Every query touching `segments` must filter by method** or it silently doubles the corpus.
  The single switch is `ACTIVE_SEG_METHOD` in `src/gtaf/application/methods.py`.

## Gotchas that cost time

- DuckDB 2.0 enforces FK constraints: no `INSERT … ON CONFLICT DO UPDATE` on a referenced table
  (delete-then-insert breaks the constraint); commit a child delete before updating the parent.
- Migration SQL files use **full-line comments only** (the runner drops comment lines before splitting on `;`).
- Secrets live only in `.env` (gitignored + denied by `settings.json`). `.env.example` must stay
  **empty** — `tests/test_env_template.py` fails otherwise. Never log a secret, caption body, or full prompt.
- Log event names are dotted and stable (`db.created`, `config.invalid`) — treat as an API.
- Exit codes are a contract: `0` ok, `1` error, `2` config invalid, `3` schema version, `4` locked, `5` YouTube-blocked.
- Time: instants are UTC-naive `TIMESTAMP`; local dates are a separate `DATE` column. Tbilisi is a
  fixed `UTC+4` constant — do not scatter offsets or rely on `zoneinfo`.
- YouTube: collector runs only from a residential IP (datacenter IPs are blocked); **always pass
  `playlistend`** to yt-dlp or channel listing paginates the entire upload history.
- HuggingFace: set `HF_HOME` inside the workspace (this machine refuses `%USERPROFILE%\.cache\huggingface`);
  `umap-learn` imports as `umap`, not `umap_learn`.

## Commit style

`type(scope): summary [SPEC-00N]` or `[D-00N]` — e.g. `feat(foundation): … [SPEC-001]`,
`docs(decisions): … [D-00N]`. One logical change per commit; a bug fix ships its regression test
in the same commit.

# Specification-Driven Development Rules

## Methodology

- For software development, follow `docs/methodology/SDD.md`.
- For data analysis, follow `docs/methodology/SDD-DA.md`.
- Read the relevant methodology before starting a task.
- Read the project steering files and approved specification.
- Respect the selected rigor level.

## Human authority

- Never make architectural or methodological decisions reserved for the human.
- Never modify approved requirements without permission.
- Never approve a specification on behalf of the human.
- Respect Always / Ask First / Never boundaries.

## Autonomous execution

When executing an approved specification:

1. Verify its approval status.
2. Generate bounded implementation tasks in dependency order.
3. Execute tasks sequentially without waiting for routine human confirmation.
4. Follow the methodology's IMPLEMENTER RULES.
5. Write and run the required tests.
6. Correct implementation failures within the approved scope.
7. Perform the required verification and quality gates.
8. Update documentation.
9. Produce a final evidence report.

## Stop conditions

Stop and ask the human if:

- The specification is ambiguous.
- An architectural conflict is discovered.
- An Ask First boundary is encountered.
- A methodological decision is required.
- Three attempts to resolve the same failure have failed.

Never bypass tests or weaken acceptance criteria to achieve completion.

Report actual verification results, not assumptions.
