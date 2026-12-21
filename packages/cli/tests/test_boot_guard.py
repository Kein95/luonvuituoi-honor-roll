"""Boot guard tests mirroring the sibling CERT production fail-fast pattern."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from luonvuitoi_honor_cli.server import build_app

_ISOLATED_ENV = (
    "HONOR_ENV",
    "VERCEL_ENV",
    "ADMIN_PASSWORD",
    "SECRET_KEY",
    "FLASK_DEBUG",
    "HONOR_DEBUG",
    "DEBUG",
)
_SAFE_SECRET = "s" * 40
_SAFE_PASSWORD = "strong-admin-password"


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _ISOLATED_ENV:
        monkeypatch.delenv(name, raising=False)


def _config_dict(*, admin_enabled: bool = True, allow_insecure_password: bool = False) -> dict:
    admin: dict = {"enabled": admin_enabled, "auth_mode": "password"}
    if allow_insecure_password:
        admin["allow_insecure_password"] = True
    return {
        "project": {
            "name": "Boot Guard Roll",
            "slug": "boot-guard-roll",
            "locale": "en",
            "tagline": "Boot guard",
            "tagline_en": "Boot guard",
        },
        "competitions": [
            {
                "id": "demo-a",
                "name": "Demo Olympiad A",
                "subjects": [{"code": "MATH", "name": "Mathematics"}],
                "medals": ["GOLD"],
            }
        ],
        "editions": [{"competition_id": "demo-a", "year": 2027, "label": "Demo A 2027", "upcoming": True}],
        "medals": {"GOLD": {"rank": 1, "label_en": "Gold", "label_vi": "Vàng"}},
        "admin": admin,
    }


def _write_config(
    tmp_path: Path, *, admin_enabled: bool = True, allow_insecure_password: bool = False
) -> Path:
    cfg = tmp_path / "honor.config.json"
    cfg.write_text(
        json.dumps(
            _config_dict(admin_enabled=admin_enabled, allow_insecure_password=allow_insecure_password)
        ),
        encoding="utf-8",
    )
    return cfg


def test_production_refuses_missing_admin_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    cfg = _write_config(tmp_path)
    with pytest.raises(RuntimeError) as exc:
        build_app(cfg, tmp_path)
    msg = str(exc.value)
    assert "Refusing to boot in production mode" in msg
    assert "ADMIN_PASSWORD is not set" in msg
    assert "SECRET_KEY is not set" in msg


@pytest.mark.parametrize("alias", ["production", "prod", "enforce"])
def test_production_aliases_fail_fast(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, alias: str) -> None:
    monkeypatch.setenv("HONOR_ENV", alias)
    cfg = _write_config(tmp_path)
    with pytest.raises(RuntimeError, match="Refusing to boot in production mode"):
        build_app(cfg, tmp_path)


def test_vercel_production_env_implies_production(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("VERCEL_ENV", "production")
    cfg = _write_config(tmp_path)
    with pytest.raises(RuntimeError, match="Refusing to boot in production mode"):
        build_app(cfg, tmp_path)


def test_production_rejects_placeholder_and_short_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    cfg = _write_config(tmp_path)

    monkeypatch.setenv("ADMIN_PASSWORD", "change-me-now")
    monkeypatch.setenv("SECRET_KEY", "change-me-now")
    with pytest.raises(RuntimeError) as exc:
        build_app(cfg, tmp_path)
    assert "placeholder" in str(exc.value)

    monkeypatch.setenv("ADMIN_PASSWORD", _SAFE_PASSWORD)
    monkeypatch.setenv("SECRET_KEY", "short-secret")
    with pytest.raises(RuntimeError) as short_exc:
        build_app(cfg, tmp_path)
    assert "SECRET_KEY is too short" in str(short_exc.value)


def test_production_refuses_debug_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    monkeypatch.setenv("ADMIN_PASSWORD", _SAFE_PASSWORD)
    monkeypatch.setenv("SECRET_KEY", _SAFE_SECRET)
    monkeypatch.setenv("FLASK_DEBUG", "1")
    cfg = _write_config(tmp_path)
    with pytest.raises(RuntimeError, match="debug mode is enabled"):
        build_app(cfg, tmp_path)


def test_production_boots_with_safe_admin_secrets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    monkeypatch.setenv("ADMIN_PASSWORD", _SAFE_PASSWORD)
    monkeypatch.setenv("SECRET_KEY", _SAFE_SECRET)
    cfg = _write_config(tmp_path)
    app = build_app(cfg, tmp_path)
    client = app.test_client()
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.get_json() == {"ok": True}


def test_development_logs_warning_and_still_boots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("HONOR_ENV", "development")
    cfg = _write_config(tmp_path)
    with caplog.at_level(logging.WARNING, logger="luonvuitoi_honor_cli.server.app"):
        app = build_app(cfg, tmp_path)
    assert "Insecure development default" in caplog.text
    assert "ADMIN_PASSWORD is not set" in caplog.text
    assert "SECRET_KEY is not set" in caplog.text
    assert app.test_client().get("/health").status_code == 200


def test_admin_disabled_skips_guard_in_production(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    cfg = _write_config(tmp_path, admin_enabled=False)
    app = build_app(cfg, tmp_path)
    assert app.test_client().get("/health").status_code == 200


def test_unknown_honor_env_fails_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HONOR_ENV", "staging")
    cfg = _write_config(tmp_path)
    with pytest.raises(RuntimeError, match="Invalid HONOR_ENV"):
        build_app(cfg, tmp_path)


def test_production_allow_insecure_password_boots_with_weak_password_and_warns(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin")
    monkeypatch.setenv("SECRET_KEY", _SAFE_SECRET)
    cfg = _write_config(tmp_path, allow_insecure_password=True)
    with caplog.at_level(logging.WARNING, logger="luonvuitoi_honor_cli.server.app"):
        app = build_app(cfg, tmp_path)
    assert "ADMIN password intentionally insecure (allow_insecure_password=true) — demo only" in caplog.text
    assert app.test_client().get("/health").status_code == 200


def test_production_allow_insecure_password_still_refuses_missing_admin_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    monkeypatch.setenv("SECRET_KEY", _SAFE_SECRET)
    cfg = _write_config(tmp_path, allow_insecure_password=True)
    with pytest.raises(RuntimeError) as exc:
        build_app(cfg, tmp_path)
    assert "ADMIN_PASSWORD is not set" in str(exc.value)


def test_production_allow_insecure_password_still_refuses_secret_key_problems(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin")
    cfg = _write_config(tmp_path, allow_insecure_password=True)
    with pytest.raises(RuntimeError) as missing_exc:
        build_app(cfg, tmp_path)
    assert "SECRET_KEY is not set" in str(missing_exc.value)

    monkeypatch.setenv("SECRET_KEY", "change-me-now")
    with pytest.raises(RuntimeError) as placeholder_exc:
        build_app(cfg, tmp_path)
    assert "SECRET_KEY is still a placeholder" in str(placeholder_exc.value)


def test_production_refuses_weak_admin_password_without_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    monkeypatch.setenv("ADMIN_PASSWORD", "admin")
    monkeypatch.setenv("SECRET_KEY", _SAFE_SECRET)
    cfg = _write_config(tmp_path)
    with pytest.raises(RuntimeError, match="placeholder") as exc:
        build_app(cfg, tmp_path)
    assert "ADMIN_PASSWORD" in str(exc.value)
