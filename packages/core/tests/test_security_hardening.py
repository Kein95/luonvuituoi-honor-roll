"""Runtime security hardening tests for the HONOR ROLL Flask portal."""

from __future__ import annotations

import json
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from luonvuitoi_honor_cli.server import build_app

_ENV_VARS = (
    "HONOR_ENV",
    "VERCEL_ENV",
    "ADMIN_PASSWORD",
    "SECRET_KEY",
    "FLASK_DEBUG",
    "HONOR_DEBUG",
    "DEBUG",
    "TRUSTED_HOSTS",
    "PUBLIC_BASE_URL",
    "VERCEL_PROJECT_PRODUCTION_URL",
    "VERCEL_URL",
    "FORCE_HSTS",
    "ALLOWED_ORIGINS",
    "TRUST_PROXY_HEADERS",
)
_SAFE_PASSWORD = "strong-admin-password"
_SAFE_SECRET = "s" * 40
_APP_CAP = 2 * 1024 * 1024


@pytest.fixture(autouse=True)
def _clean_security_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _ENV_VARS:
        monkeypatch.delenv(name, raising=False)


def _make_app(
    tmp_path: Path,
    populated_db: Path,
    config_dict: dict,
    monkeypatch: pytest.MonkeyPatch,
    *,
    production: bool = False,
    admin_password: str = "test-secret",
    secret_key: str = "test-secret-key",
):  # type: ignore[no-untyped-def]
    monkeypatch.setenv("ADMIN_PASSWORD", admin_password)
    monkeypatch.setenv("SECRET_KEY", secret_key)
    if production:
        monkeypatch.setenv("HONOR_ENV", "production")
    else:
        monkeypatch.delenv("HONOR_ENV", raising=False)
        monkeypatch.delenv("VERCEL_ENV", raising=False)
    config = dict(config_dict)
    config["admin"] = {"enabled": True, "auth_mode": "password"}
    cfg_file = tmp_path / "honor.config.json"
    cfg_file.write_text(json.dumps(config), encoding="utf-8")
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    (data_dir / f"{config['project']['slug']}.db").write_bytes(populated_db.read_bytes())
    return build_app(cfg_file, tmp_path)


class _TagAudit(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=False)
        self.script_styles: list[tuple[str, str | None]] = []
        self.inline_styles: list[tuple[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value for name, value in attrs}
        if tag in {"script", "style"}:
            self.script_styles.append((tag, values.get("nonce")))
        if "style" in values:
            self.inline_styles.append((tag, values["style"] or ""))

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.handle_starttag(tag, attrs)


def _nonce(csp: str) -> str:
    match = re.search(r"'nonce-([^']+)'", csp)
    assert match, csp
    return match.group(1)


def _expected_csp(nonce: str) -> str:
    return (
        "default-src 'self'; "
        f"script-src 'self' 'nonce-{nonce}'; "
        f"style-src 'self' 'nonce-{nonce}'; "
        "img-src 'self' data:; "
        "frame-ancestors 'none'; "
        "base-uri 'none'; "
        "form-action 'self'; "
        "object-src 'none'"
    )


def _assert_security_headers(response) -> str:  # type: ignore[no-untyped-def]
    csp = response.headers.get("Content-Security-Policy", "")
    nonce = _nonce(csp)
    assert csp == _expected_csp(nonce)
    assert "unsafe-inline" not in csp
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("Referrer-Policy") == "strict-origin-when-cross-origin"
    assert response.headers.get("Permissions-Policy") == "camera=(), microphone=(), geolocation=()"
    assert response.headers.get("X-Frame-Options") == "DENY"
    assert response.headers.get("Cross-Origin-Opener-Policy") == "same-origin"
    return nonce


def _login(client, password: str = "test-secret"):  # type: ignore[no-untyped-def]
    client.get("/login")
    with client.session_transaction() as sess:
        token = sess.get("csrf_token")
    return client.post("/login", data={"password": password, "csrf_token": token})


def test_html_pages_csp_nonce_and_headers(
    tmp_path: Path,
    populated_db: Path,
    config_dict: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _make_app(tmp_path, populated_db, config_dict, monkeypatch)
    client = app.test_client()
    nonces: list[str] = []

    def audit_path(path: str) -> None:
        response = client.get(path)
        assert response.status_code == 200, path
        nonce = _assert_security_headers(response)
        audit = _TagAudit()
        audit.feed(response.get_data(as_text=True))
        assert audit.script_styles, path
        assert all(tag_nonce == nonce for _, tag_nonce in audit.script_styles), audit.script_styles
        assert not audit.inline_styles, (path, audit.inline_styles)
        nonces.append(nonce)

    audit_path("/")
    audit_path("/login")
    resp = _login(client)
    assert resp.status_code in (302, 303)
    for path in ("/search?q=Alice", "/hall-of-fame", "/admin"):
        audit_path(path)
    assert len(set(nonces)) == len(nonces)

    health = client.get("/health")
    assert health.status_code == 200
    _assert_security_headers(health)
    assert app.config["MAX_CONTENT_LENGTH"] == _APP_CAP
    # Existing HSTS flag behavior remains available when explicitly enabled.
    monkeypatch.setenv("FORCE_HSTS", "1")
    hsts_app = _make_app(tmp_path, populated_db, config_dict, monkeypatch)
    hsts_resp = hsts_app.test_client().get("/health")
    assert hsts_resp.headers.get("Strict-Transport-Security") == "max-age=31536000; includeSubDomains"


def test_cookie_flags_production_mode(
    tmp_path: Path,
    populated_db: Path,
    config_dict: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dev_app = _make_app(tmp_path, populated_db, config_dict, monkeypatch)
    assert dev_app.config["SESSION_COOKIE_SECURE"] is False
    assert dev_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert dev_app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert dev_app.config["PERMANENT_SESSION_LIFETIME"].total_seconds() == 8 * 3600

    prod_app = _make_app(
        tmp_path,
        populated_db,
        config_dict,
        monkeypatch,
        production=True,
        admin_password=_SAFE_PASSWORD,
        secret_key=_SAFE_SECRET,
    )
    assert prod_app.config["SESSION_COOKIE_SECURE"] is True
    assert prod_app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert prod_app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert prod_app.config["PERMANENT_SESSION_LIFETIME"].total_seconds() == 8 * 3600

    client = prod_app.test_client()
    response = _login(client, _SAFE_PASSWORD)
    assert response.status_code in (302, 303)
    cookie = response.headers.get("Set-Cookie", "")
    assert "Secure" in cookie
    assert "HttpOnly" in cookie
    assert "SameSite=Lax" in cookie
    assert "Max-Age=28800" in cookie or "Expires=" in cookie


def test_trusted_hosts_defaults_and_override(
    tmp_path: Path,
    populated_db: Path,
    config_dict: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dev_app = _make_app(tmp_path, populated_db, config_dict, monkeypatch)
    assert dev_app.config["TRUSTED_HOSTS"] == ["localhost", "127.0.0.1"]
    dev_client = dev_app.test_client()
    bad = dev_client.get("/health", headers={"Host": "evil.example"})
    assert bad.status_code == 400
    assert "Content-Security-Policy" in bad.headers
    assert dev_client.get("/health", headers={"Host": "localhost:5002"}).status_code == 200

    prod_app = _make_app(
        tmp_path,
        populated_db,
        config_dict,
        monkeypatch,
        production=True,
        admin_password=_SAFE_PASSWORD,
        secret_key=_SAFE_SECRET,
    )
    assert prod_app.config["TRUSTED_HOSTS"] == [
        "localhost",
        "127.0.0.1",
        "honor-roll.luonvuituoi.work",
    ]
    prod_client = prod_app.test_client()
    assert prod_client.get("/health", headers={"Host": "honor-roll.luonvuituoi.work"}).status_code == 200
    assert prod_client.get("/health", headers={"Host": "evil.example"}).status_code == 400

    monkeypatch.setenv("TRUSTED_HOSTS", "allowed.test")
    override_app = _make_app(tmp_path, populated_db, config_dict, monkeypatch)
    assert override_app.config["TRUSTED_HOSTS"] == ["allowed.test"]
    override_client = override_app.test_client()
    assert override_client.get("/health", headers={"Host": "allowed.test"}).status_code == 200
    assert override_client.get("/health", headers={"Host": "localhost"}).status_code == 400


def test_login_rate_limit_returns_429_after_ten_posts(
    tmp_path: Path,
    populated_db: Path,
    config_dict: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _make_app(tmp_path, populated_db, config_dict, monkeypatch)
    client = app.test_client()
    client.get("/login")

    for _ in range(10):
        resp = client.post("/login", data={"password": "wrong", "csrf_token": "bad"})
        assert resp.status_code == 400
    blocked = client.post("/login", data={"password": "wrong", "csrf_token": "bad"})
    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0
    _assert_security_headers(blocked)

    other_ip = client.post(
        "/login",
        data={"password": "wrong", "csrf_token": "bad"},
        environ_base={"REMOTE_ADDR": "203.0.113.9"},
    )
    assert other_ip.status_code == 400


def test_500_handler_never_leaks_traceback(
    tmp_path: Path,
    populated_db: Path,
    config_dict: dict,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    app = _make_app(
        tmp_path,
        populated_db,
        config_dict,
        monkeypatch,
        production=True,
        admin_password=_SAFE_PASSWORD,
        secret_key=_SAFE_SECRET,
    )
    assert app.debug is False

    @app.get("/__boom")
    def _boom():  # type: ignore[no-untyped-def]
        raise RuntimeError("top-secret-value")

    @app.get("/api/__boom")
    def _api_boom():  # type: ignore[no-untyped-def]
        raise RuntimeError("top-secret-value")

    client = app.test_client()
    html_resp = client.get("/__boom")
    assert html_resp.status_code == 500
    body = html_resp.get_data(as_text=True)
    assert "An unexpected error occurred." in body
    assert "top-secret-value" not in body
    assert "Traceback" not in body
    assert "RuntimeError" not in body
    _assert_security_headers(html_resp)

    api_resp = client.get("/api/__boom")
    assert api_resp.status_code == 500
    assert api_resp.get_json() == {"error": "internal server error"}
    _assert_security_headers(api_resp)
