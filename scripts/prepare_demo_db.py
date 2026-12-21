"""Regenerate the demo SQLite database from committed synthetic JSON.

The binary DB is never committed (see ``.gitignore`` / ``docs/deploy-vercel.md``).
Both local demos and Vercel's ``buildCommand`` run this script to build
``data/<slug>.db`` from ``examples/demo-honor/data/*.json``.

Run locally::

    python scripts/prepare_demo_db.py --dry-run
    python scripts/prepare_demo_db.py

Exit code is non-zero when the post-write counts do not match the planned counts.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
for _pkg in ("packages/core", "packages/cli"):
    _src = str(_REPO / _pkg)
    if _src not in sys.path:
        sys.path.insert(0, _src)

from luonvuitoi_honor.config import HonorConfig, load_config  # noqa: E402
from luonvuitoi_honor.ingest import (  # noqa: E402
    count_edition,
    count_teams_edition,
    ingest_rows,
    ingest_teams,
    plan_ingest,
    read_file,
    read_teams_file,
    replace_edition,
    replace_teams_edition,
)

_DEFAULT_CONFIG = _REPO / "honor.config.json"
_DEFAULT_DATA = _REPO / "examples" / "demo-honor" / "data"
_COMPETITION = "demo-a"
_YEAR = 2025


def _default_db(config: HonorConfig) -> Path:
    return _REPO / "data" / f"{config.project.slug}.db"


def prepare(
    config_path: Path,
    *,
    db_path: Path | None,
    source_path: Path,
    teams_path: Path,
    competition_id: str,
    year: int,
    dry_run: bool,
) -> int:
    config = load_config(config_path)
    out = db_path.expanduser().resolve() if db_path else _default_db(config)
    rows = read_file(source_path)
    teams = read_teams_file(teams_path)

    if dry_run:
        plan = plan_ingest(config, competition_id=competition_id, year=year, rows=rows)
        before = count_edition(out, competition_id=competition_id, year=year)
        teams_before = count_teams_edition(out, competition_id=competition_id, year=year)
        print(
            f"DRY-RUN {out}: achievements before={before} to_insert={plan.rows_inserted} "
            f"skipped={plan.rows_skipped} after={plan.rows_inserted}; "
            f"teams before={teams_before} to_insert={len(teams)} after={len(teams)}"
        )
        return 0

    ach_before = count_edition(out, competition_id=competition_id, year=year)
    deleted_ach = replace_edition(out, competition_id=competition_id, year=year)
    ach_result = ingest_rows(config, out, competition_id=competition_id, year=year, rows=rows)
    ach_after = count_edition(out, competition_id=competition_id, year=year)

    teams_before = count_teams_edition(out, competition_id=competition_id, year=year)
    deleted_teams = replace_teams_edition(out, competition_id=competition_id, year=year)
    teams_result = ingest_teams(config, out, competition_id=competition_id, year=year, teams=teams)
    teams_after = count_teams_edition(out, competition_id=competition_id, year=year)

    print(
        f"achievements {competition_id} {year}: before={ach_before} deleted={deleted_ach} "
        f"inserted={ach_result.rows_inserted} skipped={ach_result.rows_skipped} after={ach_after}"
    )
    print(
        f"teams {competition_id} {year}: before={teams_before} deleted={deleted_teams} "
        f"inserted={teams_result.rows_inserted} skipped={teams_result.rows_skipped} after={teams_after}"
    )
    print(f"OK regenerated {out} from JSON ({source_path.name}, {teams_path.name})")

    ok = (
        deleted_ach == ach_before
        and ach_after == ach_result.rows_inserted
        and deleted_teams == teams_before
        and teams_after == teams_result.rows_inserted
        and ach_after > 0
    )
    if not ok:
        print("ERR: regenerated DB counts do not match the source JSON", file=sys.stderr)
        return 4
    for warning in [*ach_result.warnings, *teams_result.warnings]:
        print(f"  ! {warning}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build the demo SQLite DB from committed synthetic JSON (idempotent replace)."
    )
    parser.add_argument("--config", type=Path, default=_DEFAULT_CONFIG, help="honor.config.json path.")
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        help="SQLite output path (default: data/<project.slug>.db).",
    )
    parser.add_argument("--source", type=Path, default=_DEFAULT_DATA / "demo-2025.json")
    parser.add_argument("--teams-source", type=Path, default=_DEFAULT_DATA / "demo-teams-2025.json")
    parser.add_argument("--competition", default=_COMPETITION)
    parser.add_argument("--year", type=int, default=_YEAR)
    parser.add_argument("--dry-run", action="store_true", help="Print planned counts without writing.")
    args = parser.parse_args(argv)
    return prepare(
        args.config,
        db_path=args.db,
        source_path=args.source,
        teams_path=args.teams_source,
        competition_id=args.competition,
        year=args.year,
        dry_run=args.dry_run,
    )


if __name__ == "__main__":
    raise SystemExit(main())
