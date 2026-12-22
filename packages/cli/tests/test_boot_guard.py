"""Boot guard tests mirroring the sibling CERT production fail-fast pattern."""

from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest
from luonvuitoi_honor.storage import init_db
from luonvuitoi_honor_cli.server import build_app

_ISOLATED_ENV = (
    "HONOR_ENV",
    "VERCEL_ENV",
    "ADMIN_PASSWORD",
    "SECRET_KEY",
    "FLASK_DEBUG",
    "HONOR_DEBUG",
    "DEBUG",
    "TRUST_PROXY_HEADERS",
)
_SAFE_SECRET = "s" * 40
_SAFE_PASSWORD = "strong-admin-password"
_DEMO_CONFIG_CREDENTIALS_WARNING = (
    "ADMIN credentials come from committed demo config — anyone can read them; demo only"
)


@pytest.fixture(autouse=True)
def _isolate_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _ISOLATED_ENV:
        monkeypatch.delenv(name, raising=False)


def _config_dict(
    *,
    admin_enabled: bool = True,
    allow_insecure_password: bool = False,
    password: str | None = None,
    secret_key: str | None = None,
) -> dict:
    admin: dict = {"enabled": admin_enabled, "auth_mode": "password"}
    if allow_insecure_password:
        admin["allow_insecure_password"] = True
    if password is not None:
        admin["password"] = password
    if secret_key is not None:
        admin["secret_key"] = secret_key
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
    tmp_path: Path,
    *,
    admin_enabled: bool = True,
    allow_insecure_password: bool = False,
    password: str | None = None,
    secret_key: str | None = None,
) -> Path:
    cfg = tmp_path / "honor.config.json"
    cfg.write_text(
        json.dumps(
            _config_dict(
                admin_enabled=admin_enabled,
                allow_insecure_password=allow_insecure_password,
                password=password,
                secret_key=secret_key,
            )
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


def test_production_config_demo_credentials_boot_with_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    cfg = _write_config(tmp_path, allow_insecure_password=True, password="admin", secret_key="demo-secret")
    with caplog.at_level(logging.WARNING, logger="luonvuitoi_honor_cli.server.app"):
        app = build_app(cfg, tmp_path)
    assert _DEMO_CONFIG_CREDENTIALS_WARNING in caplog.text
    assert app.test_client().get("/health").status_code == 200


def test_production_config_sourced_signing_key_warns_about_public_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    monkeypatch.setenv("ADMIN_PASSWORD", _SAFE_PASSWORD)
    cfg = _write_config(tmp_path, allow_insecure_password=True, password="admin", secret_key="demo-secret")
    with caplog.at_level(logging.WARNING, logger="luonvuitoi_honor_cli.server.app"):
        app = build_app(cfg, tmp_path)
    assert "key that is public in the repository" in caplog.text
    assert "forge an admin session" in caplog.text
    assert app.secret_key == "demo-secret"
    assert app.test_client().get("/health").status_code == 200


def test_production_warns_when_trust_proxy_headers_unset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    monkeypatch.setenv("ADMIN_PASSWORD", _SAFE_PASSWORD)
    monkeypatch.setenv("SECRET_KEY", _SAFE_SECRET)
    cfg = _write_config(tmp_path)
    with caplog.at_level(logging.WARNING, logger="luonvuitoi_honor_cli.server.app"):
        build_app(cfg, tmp_path)
    assert "TRUST_PROXY_HEADERS is unset in production" in caplog.text

    caplog.clear()
    monkeypatch.setenv("TRUST_PROXY_HEADERS", "1")
    with caplog.at_level(logging.WARNING, logger="luonvuitoi_honor_cli.server.app"):
        app = build_app(cfg, tmp_path)
    assert "TRUST_PROXY_HEADERS is unset in production" not in caplog.text
    assert app.test_client().get("/health").status_code == 200


def test_production_env_overrides_config_demo_credentials(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    monkeypatch.setenv("ADMIN_PASSWORD", _SAFE_PASSWORD)
    monkeypatch.setenv("SECRET_KEY", _SAFE_SECRET)
    cfg = _write_config(tmp_path, allow_insecure_password=True, password="admin", secret_key="demo-secret")
    with caplog.at_level(logging.WARNING, logger="luonvuitoi_honor_cli.server.app"):
        app = build_app(cfg, tmp_path)
    assert _DEMO_CONFIG_CREDENTIALS_WARNING not in caplog.text
    assert app.secret_key == _SAFE_SECRET
    client = app.test_client()
    client.get("/login")
    with client.session_transaction() as sess:
        token = sess.get("csrf_token")
    assert client.post("/login", data={"password": "admin", "csrf_token": token}).status_code == 401
    ok = client.post("/login", data={"password": _SAFE_PASSWORD, "csrf_token": token})
    assert ok.status_code in (302, 303)


def test_production_refuses_config_credentials_without_demo_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    cfg = _write_config(tmp_path, password="admin", secret_key="demo-secret")
    with pytest.raises(RuntimeError) as exc:
        build_app(cfg, tmp_path)
    msg = str(exc.value)
    assert "ADMIN_PASSWORD is not set" in msg
    assert "SECRET_KEY is not set" in msg


def test_production_refuses_when_no_credentials_anywhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    cfg = _write_config(tmp_path, allow_insecure_password=True)
    with pytest.raises(RuntimeError) as exc:
        build_app(cfg, tmp_path)
    msg = str(exc.value)
    assert "ADMIN_PASSWORD is not set" in msg
    assert "SECRET_KEY is not set" in msg


def test_development_warning_never_logs_secret_values_or_lengths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    short_value = "".join(("short", "-value-", "12345"))
    placeholder_value = "".join(("change-me", "-SUPER-", "ADMIN"))
    monkeypatch.setenv("HONOR_ENV", "development")
    monkeypatch.setenv("SECRET_KEY", short_value)
    monkeypatch.setenv("ADMIN_PASSWORD", placeholder_value)
    cfg = _write_config(tmp_path)
    caplog.set_level(logging.DEBUG, logger="luonvuitoi_honor_cli.server.app")

    app = build_app(cfg, tmp_path)
    assert app.secret_key == short_value
    logged = caplog.text
    assert short_value not in logged
    assert placeholder_value not in logged
    assert f"{len(short_value.encode('utf-8'))} bytes" not in logged
    assert "SECRET_KEY is too short" in logged


def test_production_config_demo_credentials_login_works(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HONOR_ENV", "production")
    cfg = _write_config(tmp_path, allow_insecure_password=True, password="admin", secret_key="demo-secret")
    app = build_app(cfg, tmp_path)
    assert app.secret_key == "demo-secret"
    init_db(str(tmp_path / "data" / "boot-guard-roll.db"))
    client = app.test_client()
    client.get("/login")
    with client.session_transaction() as sess:
        token = sess.get("csrf_token")
    bad = client.post("/login", data={"password": "wrong", "csrf_token": token})
    assert bad.status_code == 401
    ok = client.post("/login", data={"password": "admin", "csrf_token": token})
    assert ok.status_code in (302, 303)
    assert "/admin" in ok.headers.get("Location", "")
    with client.session_transaction() as sess:
        assert sess.get("admin") is True
    assert client.get("/admin").status_code == 200
