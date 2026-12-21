"""``lvt-honor import``: load achievements from a CSV/Excel/JSON source file.

Reads ``honor.config.json``, reads the source file, projects rows through the
config's ``data_mapping``, and writes them into ``data/<slug>.db`` for the given
``--competition`` + ``--year`` edition. ``--replace`` first deletes that
edition's existing rows so re-imports are idempotent.
"""

from __future__ import annotations

from pathlib import Path

import typer
from rich.console import Console

app = typer.Typer(help="Import achievements from CSV/Excel/JSON.")
console = Console()


@app.callback(invoke_without_command=True)
def import_data(
    source: Path = typer.Argument(..., help="Source file (.csv / .xlsx / .json)."),
    competition: str = typer.Option(..., "--competition", "-C", help="competition_id from config."),
    year: int = typer.Option(..., "--year", "-y", help="Edition year."),
    config_path: Path = typer.Option(Path("honor.config.json"), "--config", "-c"),
    db_path: Path | None = typer.Option(None, "--db", help="SQLite path (default: data/<slug>.db)."),
    replace: bool = typer.Option(False, "--replace", help="Delete existing rows for this edition first."),
    dry_run: bool = typer.Option(
        False, "--dry-run", help="Validate and report planned counts without writing the DB."
    ),
    header_row: int = typer.Option(0, "--header-row", help="0-indexed header row (CSV/Excel)."),
) -> None:
    from luonvuitoi_honor.config import load_config
    from luonvuitoi_honor.ingest import (
        count_edition,
        ingest_rows,
        plan_ingest,
        read_file,
        replace_edition,
    )

    try:
        config = load_config(config_path)
    except Exception as e:  # noqa: BLE001
        console.print(f"[red]ERR[/] can't load config {config_path}: {e}")
        raise typer.Exit(code=1) from e

    if not any(c.id == competition for c in config.competitions):
        console.print(
            f"[red]ERR[/] --competition {competition!r} not in config "
            f"(available: {[c.id for c in config.competitions]})"
        )
        raise typer.Exit(code=2)

    source = source.expanduser().resolve()
    if not source.exists():
        console.print(f"[red]ERR[/] source file not found: {source}")
        raise typer.Exit(code=1)

    out = (db_path or Path("data") / f"{config.project.slug}.db").expanduser().resolve()
    try:
        rows = read_file(source, header_row=header_row)
    except Exception as e:  # noqa: BLE001
        console.print(f"[red]ERR[/] failed to read {source}: {e}")
        raise typer.Exit(code=3) from e

    before = count_edition(out, competition_id=competition, year=year)
    if dry_run:
        plan = plan_ingest(config, competition_id=competition, year=year, rows=rows)
        planned_after = plan.rows_inserted if replace else before + plan.rows_inserted
        console.print(
            f"[green]DRY-RUN[/] edition {competition} {year}: "
            f"before={before} to_insert={plan.rows_inserted} skipped={plan.rows_skipped} "
            f"after={planned_after} (replace={str(replace).lower()}) -> {out}"
        )
        if plan.warnings:
            for w in plan.warnings[:8]:
                console.print(f"  [yellow]![/] {w}")
            if len(plan.warnings) > 8:
                console.print(f"  [dim]…and {len(plan.warnings) - 8} more warnings[/]")
        return

    deleted = 0
    if replace:
        deleted = replace_edition(out, competition_id=competition, year=year)
        console.print(f"[dim]replaced {deleted} existing rows for {competition} {year}[/]")

    result = ingest_rows(config, out, competition_id=competition, year=year, rows=rows)
    after = count_edition(out, competition_id=competition, year=year)
    expected_after = result.rows_inserted if replace else before + result.rows_inserted
    console.print(
        f"[green]OK[/] imported {result.rows_inserted} achievements "
        f"(skipped {result.rows_skipped}) for {competition} {year} -> {out}"
    )
    console.print(
        f"[dim]edition {competition} {year}: before={before} deleted={deleted} "
        f"inserted={result.rows_inserted} skipped={result.rows_skipped} after={after}[/]"
    )
    if (replace and deleted != before) or after != expected_after:
        console.print(
            f"[red]ERR[/] edition count mismatch: expected after={expected_after}, "
            f"deleted {'must equal' if replace else 'unused;'} before={before}"
        )
        raise typer.Exit(code=4)
    if result.warnings:
        for w in result.warnings[:8]:
            console.print(f"  [yellow]![/] {w}")
        if len(result.warnings) > 8:
            console.print(f"  [dim]…and {len(result.warnings) - 8} more warnings[/]")
