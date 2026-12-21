"""Import idempotency/count tests and demo-DB regeneration proof."""

from __future__ import annotations

import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from luonvuitoi_honor_cli.main import app
from typer.testing import CliRunner

runner = CliRunner()
_REPO = Path(__file__).resolve().parents[3]


def _scaffold(tmp_path: Path) -> tuple[Path, Path]:
    target = tmp_path / "roll"
    result = runner.invoke(
        app,
        [
            "init",
            str(target),
            "--name",
            "Idem Roll",
            "--slug",
            "idem-roll",
            "--locale",
            "vi",
            "--non-interactive",
        ],
    )
    assert result.exit_code == 0, result.stdout
    return target / "honor.config.json", target / "data" / "idem-roll.db"


def test_import_dry_run_and_replace_exact_counts(tmp_path: Path) -> None:
    cfg, db = _scaffold(tmp_path)
    source = tmp_path / "rows.json"
    rows = [
        {"name": "An", "school": "School", "subject": "MATH", "medal": "GOLD", "rank": "1"},
        {"name": "Bình", "school": "School", "subject": "ENGLISH", "medal": "SILVER", "rank": "5"},
        {"name": "", "medal": "GOLD"},  # skipped
    ]
    source.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")

    dry = runner.invoke(
        app,
        [
            "import",
            str(source),
            "--competition",
            "demo-a",
            "--year",
            "2027",
            "--config",
            str(cfg),
            "--db",
            str(db),
            "--replace",
            "--dry-run",
        ],
    )
    assert dry.exit_code == 0, dry.stdout
    assert "DRY-RUN" in dry.stdout
    assert "before=0 to_insert=2 skipped=1 after=2" in dry.stdout
    assert not db.exists(), "dry-run must not create the DB"

    first = runner.invoke(
        app,
        [
            "import",
            str(source),
            "--competition",
            "demo-a",
            "--year",
            "2027",
            "--config",
            str(cfg),
            "--db",
            str(db),
            "--replace",
        ],
    )
    assert first.exit_code == 0, first.stdout
    assert "before=0 deleted=0 inserted=2 skipped=1 after=2" in first.stdout

    second = runner.invoke(
        app,
        [
            "import",
            str(source),
            "--competition",
            "demo-a",
            "--year",
            "2027",
            "--config",
            str(cfg),
            "--db",
            str(db),
            "--replace",
        ],
    )
    assert second.exit_code == 0, second.stdout
    assert "before=2 deleted=2 inserted=2 skipped=1 after=2" in second.stdout

    with sqlite3.connect(db) as conn:
        count = conn.execute(
            "SELECT COUNT(*) FROM achievements WHERE competition_id = 'demo-a' AND year = 2027"
        ).fetchone()[0]
    assert count == 2


def test_import_teams_replace_exact_counts(tmp_path: Path) -> None:
    cfg, db = _scaffold(tmp_path)
    teams = [{"name": "Team An", "award": "CHAMPION", "members": [{"name": "An", "grade": "5"}]}]
    source = tmp_path / "teams.json"
    source.write_text(json.dumps(teams, ensure_ascii=False), encoding="utf-8")

    args = [
        "import-teams",
        str(source),
        "--competition",
        "demo-a",
        "--year",
        "2027",
        "--config",
        str(cfg),
        "--db",
        str(db),
        "--replace",
    ]
    first = runner.invoke(app, args)
    assert first.exit_code == 0, first.stdout
    assert "before=0 deleted=0 inserted=1 skipped=0 after=1" in first.stdout

    second = runner.invoke(app, args)
    assert second.exit_code == 0, second.stdout
    assert "before=1 deleted=1 inserted=1 skipped=0 after=1" in second.stdout


def test_prepare_demo_db_regenerates_missing_db_in_isolated_cwd(tmp_path: Path) -> None:
    script = _REPO / "scripts" / "prepare_demo_db.py"
    db = tmp_path / "isolated" / "nested" / "demo.db"

    dry = subprocess.run(
        [sys.executable, str(script), "--db", str(db), "--dry-run"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert dry.returncode == 0, dry.stderr + dry.stdout
    assert "DRY-RUN" in dry.stdout
    assert "to_insert=15" in dry.stdout
    assert not db.exists()

    built = subprocess.run(
        [sys.executable, str(script), "--db", str(db)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert built.returncode == 0, built.stderr + built.stdout
    assert "OK regenerated" in built.stdout
    assert db.exists()
    assert "achievements demo-a 2025: before=0 deleted=0 inserted=15 skipped=0 after=15" in built.stdout
    assert "teams demo-a 2025: before=0 deleted=0 inserted=4 skipped=0 after=4" in built.stdout

    again = subprocess.run(
        [sys.executable, str(script), "--db", str(db)],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=False,
    )
    assert again.returncode == 0, again.stderr + again.stdout
    assert "achievements demo-a 2025: before=15 deleted=15 inserted=15 skipped=0 after=15" in again.stdout
    assert "teams demo-a 2025: before=4 deleted=4 inserted=4 skipped=0 after=4" in again.stdout
