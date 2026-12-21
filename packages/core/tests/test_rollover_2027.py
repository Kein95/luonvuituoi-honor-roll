"""2027 season rollover and upcoming-edition rendering tests."""

from __future__ import annotations

from pathlib import Path

from luonvuitoi_honor.config import load_config
from luonvuitoi_honor.locale import load_locale
from luonvuitoi_honor.storage import init_db
from luonvuitoi_honor.ui import render_honor_roll_page

_REPO_ROOT = Path(__file__).resolve().parents[3]


def test_repo_configs_declare_2027_upcoming_and_keep_history() -> None:
    root = load_config(_REPO_ROOT / "honor.config.json")
    root_2027 = [e for e in root.editions if e.year == 2027]
    assert root_2027, "root config must declare a 2027 edition"
    assert all(e.upcoming for e in root_2027)
    assert all(e.label.startswith("Năm học 2026-2027") for e in root_2027)
    assert {e.year for e in root.editions} >= {2025, 2027}
    assert any(e.year == 2025 and not e.upcoming for e in root.editions)

    demo = load_config(_REPO_ROOT / "examples" / "demo-honor" / "honor.config.json")
    assert any(e.year == 2025 and not e.upcoming for e in demo.editions)
    assert any(e.year == 2026 for e in demo.editions), "existing 2026 edition must be preserved"
    demo_2027 = [e for e in demo.editions if e.year == 2027]
    assert demo_2027 and all(e.upcoming for e in demo_2027)


def test_root_2027_edition_renders_upcoming_banner_and_year_facet(tmp_path: Path) -> None:
    config = load_config(_REPO_ROOT / "honor.config.json")
    db = tmp_path / "empty.db"
    init_db(str(db))

    html = render_honor_roll_page(
        config=config,
        locale=load_locale("vi"),
        db_path=db,
        csp_nonce="n",
    )

    assert "Năm học 2026-2027 - Demo Olympiad A" in html
    assert "Năm học 2026-2027 - Demo Olympiad B" in html
    assert "Sắp diễn ra" in html
    assert 'value="2027"' in html
