"""Flask app builder for the local dev server.

Deliberately minimal: each route reads params, calls the matching pure-function
handler in :mod:`luonvuitoi_honor`, and returns the result. Dev matches prod:
a per-request CSP nonce whitelists inline scripts, and security headers are
applied on every response.
"""

from __future__ import annotations

import hmac
import json
import logging
import os
import secrets
from collections.abc import Mapping
from dataclasses import asdict
from datetime import timedelta
from functools import lru_cache
from importlib import resources
from pathlib import Path
from urllib.parse import urlparse

from flask import Flask, Response, g, jsonify, make_response, redirect, request, session
from luonvuitoi_honor import api as honor_api
from luonvuitoi_honor.config import HonorConfig, load_config
from luonvuitoi_honor.locale import load_locale
from luonvuitoi_honor.ui import (
    render_admin_page,
    render_hall_of_fame_page,
    render_honor_roll_page,
    render_login_page,
    render_not_found_page,
    render_search_page,
    render_teams_page,
    set_public_base_url,
)

from .security import (
    FixedWindowRateLimiter,
    LoginRateLimiter,
    csrf_valid,
    ensure_csrf_token,
    record_activity,
)

MAX_BODY_BYTES = 32 * 1024
# App-wide Werkzeug request cap; JSON endpoints still enforce the tighter
# MAX_BODY_BYTES check in ``_json_body``.
MAX_CONTENT_LENGTH = 2 * 1024 * 1024
SESSION_LIFETIME = timedelta(hours=8)
LOGIN_POST_RATE_LIMIT = 10
LOGIN_POST_RATE_WINDOW_SECONDS = 60
LOGIN_POST_RATE_MAX_KEYS = 1024
_PRODUCTION_TRUSTED_HOSTS = ("honor-roll.luonvuituoi.work",)
# Flask session cookies are signed with SECRET_KEY; 32 bytes matches the sibling
# CERT toolkit's minimum signing-secret length. This non-sensitive name is used
# in runtime messages because CodeQL treats "secret"-named assignments as
# sensitive data sources.
MIN_SIGNING_BYTES = 32
_LOGGER = logging.getLogger(__name__)
_BOOT_PRODUCTION_ALIASES = frozenset({"production", "prod", "enforce"})
_BOOT_DEVELOPMENT_ALIASES = frozenset({"development", "dev", "test", "local"})
_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_DEBUG_ENV_VARS = ("FLASK_DEBUG", "HONOR_DEBUG", "DEBUG")
_DEMO_INSECURE_ADMIN_WARNING = (
    "ADMIN password intentionally insecure (allow_insecure_password=true) — demo only"
)
_DEMO_CONFIG_CREDENTIALS_WARNING = (
    "ADMIN credentials come from committed demo config — anyone can read them; demo only"
)
_PUBLIC_CONFIG_SIGNING_KEY_WARNING = (
    "SECRET_KEY comes from committed demo config while allow_insecure_password=true — "
    "admin sessions are signed with a key that is public in the repository, so anyone can forge an admin session"
)
_TRUST_PROXY_HEADERS_WARNING = (
    "TRUST_PROXY_HEADERS is unset in production — ProxyFix is off, so every visitor shares one "
    "rate-limit / lockout bucket and audit IPs record the proxy address; set TRUST_PROXY_HEADERS=1"
)


def _boot_mode(env: Mapping[str, str] | None = None) -> str:
    """Resolve boot mode from ``HONOR_ENV`` (fallback: Vercel env).

    ``production`` / ``prod`` / ``enforce`` map to production; ``development``
    / ``dev`` / ``test`` / ``local`` map to development. An unset ``HONOR_ENV``
    defaults to development locally and production when ``VERCEL_ENV=production``.
    Unknown values refuse to boot (fail closed).
    """
    source = os.environ if env is None else env
    raw = str(source.get("HONOR_ENV", "")).strip().lower()
    if not raw:
        if str(source.get("VERCEL_ENV", "")).strip().lower() == "production":
            return "production"
        return "development"
    if raw in _BOOT_PRODUCTION_ALIASES:
        return "production"
    if raw in _BOOT_DEVELOPMENT_ALIASES:
        return "development"
    raise RuntimeError(
        f"Invalid HONOR_ENV={raw!r}. Use 'production' (alias: prod, enforce) or "
        "'development' (alias: dev, test, local)."
    )


def _trusted_hosts(env: Mapping[str, str] | None = None, mode: str | None = None) -> list[str]:
    """Hosts accepted for the ``Host`` header.

    ``TRUSTED_HOSTS`` (comma-separated) wins when set. Otherwise local dev
    trusts localhost/127.0.0.1; production also trusts the deployed demo domain
    and any PUBLIC_BASE_URL / Vercel URL host.
    """
    source = os.environ if env is None else env
    raw = str(source.get("TRUSTED_HOSTS", "")).strip()
    if raw:
        return [host.strip().lower() for host in raw.split(",") if host.strip()]
    hosts = ["localhost", "127.0.0.1"]
    if (mode or _boot_mode(source)) == "production":
        hosts.extend(h for h in _PRODUCTION_TRUSTED_HOSTS if h not in hosts)
        for var in ("PUBLIC_BASE_URL", "VERCEL_PROJECT_PRODUCTION_URL", "VERCEL_URL"):
            value = str(source.get(var, "")).strip()
            if not value:
                continue
            parsed = urlparse(value if "://" in value else f"https://{value}")
            host = (parsed.hostname or "").lower()
            if host and host not in hosts:
                hosts.append(host)
    return hosts


def _is_placeholder_secret(value: str) -> bool:
    low = value.strip().lower()
    return (
        not low
        or low.startswith(("change-me", "changeme", "replace-me", "your-", "placeholder"))
        or low in {"password", "secret", "admin"}
    )


def _resolve_demo_credential(
    config: HonorConfig,
    env: Mapping[str, str] | None,
    *,
    env_name: str,
    config_value: str | None,
) -> tuple[str, str | None]:
    """Return ``(value, source)``; env wins, then config when the demo flag is on."""
    source = os.environ if env is None else env
    env_value = str(source.get(env_name, "")).strip()
    if env_value:
        return env_value, "env"
    if config.admin.allow_insecure_password and config_value is not None:
        demo_value = config_value.strip()
        if demo_value:
            return demo_value, "config"
    return "", None


def _resolve_admin_password(
    config: HonorConfig, env: Mapping[str, str] | None = None
) -> tuple[str, str | None]:
    return _resolve_demo_credential(
        config, env, env_name="ADMIN_PASSWORD", config_value=config.admin.password
    )


def _resolve_secret_key(config: HonorConfig, env: Mapping[str, str] | None = None) -> tuple[str, str | None]:
    return _resolve_demo_credential(config, env, env_name="SECRET_KEY", config_value=config.admin.secret_key)


def _boot_security_issues(config: HonorConfig, env: Mapping[str, str] | None = None) -> list[str]:
    """List insecure admin/boot defaults, one human-readable line each."""
    source = os.environ if env is None else env
    issues: list[str] = []
    if config.admin.enabled:
        admin_password, admin_password_source = _resolve_admin_password(config, source)
        if not admin_password:
            issues.append(
                "ADMIN_PASSWORD is not set while admin.enabled=true "
                "(admin login stays locked; set a strong password or set admin.enabled=false)"
            )
        elif (
            admin_password_source == "env"
            and _is_placeholder_secret(admin_password)
            and not config.admin.allow_insecure_password
        ):
            issues.append("ADMIN_PASSWORD is still a placeholder value (change-me...)")
        secret_key, secret_key_source = _resolve_secret_key(config, source)
        if not secret_key:
            issues.append(
                "SECRET_KEY is not set (a random ephemeral key is generated; "
                f"set a random secret of at least {MIN_SIGNING_BYTES} bytes)"
            )
        elif secret_key_source == "env":
            if _is_placeholder_secret(secret_key):
                issues.append("SECRET_KEY is still a placeholder value (change-me...)")
            elif len(secret_key.encode("utf-8")) < MIN_SIGNING_BYTES:
                # Never interpolate secret-derived data (even its byte length) into logs.
                issues.append(f"SECRET_KEY is too short (needs at least {MIN_SIGNING_BYTES} bytes)")
    debug_vars = [
        name for name in _DEBUG_ENV_VARS if str(source.get(name, "")).strip().lower() in _TRUE_VALUES
    ]
    if debug_vars:
        issues.append(f"debug mode is enabled via {', '.join(debug_vars)} (must be off in production)")
    return issues


def _boot_security_warnings(config: HonorConfig, env: Mapping[str, str] | None = None) -> list[str]:
    """List suppressed demo-only security violations and production-only risks that deserve a warning."""
    source = os.environ if env is None else env
    warnings: list[str] = []
    admin_password, admin_password_source = _resolve_admin_password(config, source)
    _, secret_key_source = _resolve_secret_key(config, source)
    if config.admin.enabled and config.admin.allow_insecure_password:
        if admin_password_source == "env" and admin_password and _is_placeholder_secret(admin_password):
            warnings.append(_DEMO_INSECURE_ADMIN_WARNING)
        if "config" in (admin_password_source, secret_key_source):
            warnings.append(_DEMO_CONFIG_CREDENTIALS_WARNING)
    if _boot_mode(source) == "production":
        if config.admin.enabled and secret_key_source == "config":
            warnings.append(_PUBLIC_CONFIG_SIGNING_KEY_WARNING)
        if str(source.get("TRUST_PROXY_HEADERS", "")).strip().lower() not in _TRUE_VALUES:
            warnings.append(_TRUST_PROXY_HEADERS_WARNING)
    return warnings


def _assert_boot_security(config: HonorConfig, env: Mapping[str, str] | None = None) -> None:
    """Fail fast on insecure admin defaults in production; warn in development."""
    mode = _boot_mode(env)
    for warning in _boot_security_warnings(config, env):
        _LOGGER.warning(warning)
    issues = _boot_security_issues(config, env)
    if not issues:
        return
    if mode == "production":
        details = "\n".join(f"  - {issue}" for issue in issues)
        raise RuntimeError(
            "Refusing to boot in production mode with insecure admin defaults:\n"
            f"{details}\n"
            "Fix these settings (see .env.example / docs/admin-auth.md) or set "
            "HONOR_ENV=development for local work."
        )
    for issue in issues:
        _LOGGER.warning("Insecure development default (allowed only in development): %s", issue)


@lru_cache(maxsize=1)
def _builtin_favicon() -> bytes:
    """Read the bundled SVG icon once; it serves both /favicon.svg and /favicon.ico."""
    return resources.files("luonvuitoi_honor").joinpath("static", "favicon.svg").read_bytes()


def _json_body() -> dict:
    raw = request.get_data(cache=False) or b""
    if len(raw) > MAX_BODY_BYTES:
        raise honor_api.ApiError("request body too large")
    if not raw:
        return {}
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as e:
        raise honor_api.ApiError(f"invalid JSON body: {e.msg}") from e
    if not isinstance(parsed, dict):
        raise honor_api.ApiError("request body must be a JSON object")
    return parsed


def build_app(config_path: Path, project_root: Path) -> Flask:
    config = load_config(config_path)
    _assert_boot_security(config)
    db_path = project_root / "data" / f"{config.project.slug}.db"
    db_path.parent.mkdir(parents=True, exist_ok=True)

    app = Flask(__name__, static_folder=None)
    mode = _boot_mode()
    app.config.update(
        MAX_CONTENT_LENGTH=MAX_CONTENT_LENGTH,
        HONOR_DB_PATH=str(db_path),  # exposed for tooling/tests (e.g. audit reads)
        SESSION_COOKIE_SECURE=(mode == "production"),
        SESSION_COOKIE_SAMESITE="Lax",
        SESSION_COOKIE_HTTPONLY=True,
        PERMANENT_SESSION_LIFETIME=SESSION_LIFETIME,
        TRUSTED_HOSTS=_trusted_hosts(mode=mode),
    )
    # Signed-cookie sessions for admin auth. SECRET_KEY persists logins across
    # restarts; an ephemeral key is fine for dev but logs everyone out on reboot.
    # Config-embedded demo credentials are honored only with allow_insecure_password.
    secret_key, _ = _resolve_secret_key(config)
    app.secret_key = secret_key or secrets.token_hex(32)
    admin_password, _ = _resolve_admin_password(config)

    # Brute-force guard for the login form. Per-IP, per-process (see security.py).
    login_limiter = LoginRateLimiter(
        max_attempts=_int_env("ADMIN_LOGIN_MAX_ATTEMPTS", 5),
        lockout_seconds=_int_env("ADMIN_LOGIN_LOCKOUT_SECONDS", 60),
    )
    login_post_limiter = FixedWindowRateLimiter(
        limit=LOGIN_POST_RATE_LIMIT,
        window_seconds=LOGIN_POST_RATE_WINDOW_SECONDS,
        max_keys=LOGIN_POST_RATE_MAX_KEYS,
    )

    # Deploy hardening knobs (read from env so docker-compose / Vercel can set them).
    force_hsts = _flag("FORCE_HSTS")
    allowed_origins = [o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()]
    set_public_base_url(os.environ.get("PUBLIC_BASE_URL", ""))
    if _flag("TRUST_PROXY_HEADERS"):
        from werkzeug.middleware.proxy_fix import ProxyFix

        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)  # type: ignore[method-assign]

    def _authed() -> bool:
        return bool(session.get("admin"))

    @app.before_request
    def _nonce() -> None:
        g.csp_nonce = secrets.token_urlsafe(16)
        g.lang = _resolve_lang(config)
        g.locale = load_locale(g.lang)

    @app.context_processor
    def _inject_nonce():
        return {"csp_nonce": g.csp_nonce}

    @app.errorhandler(honor_api.ApiError)
    def _api_err(e):
        return jsonify({"error": str(e)}), 400

    @app.errorhandler(404)
    def _not_found(e):
        if request.path.startswith("/api/"):
            return jsonify({"error": "not found"}), 404
        html = render_not_found_page(
            config=config,
            locale=g.locale,
            csp_nonce=g.csp_nonce,
            admin_authed=_authed(),
            lang=g.lang,
        )
        return Response(html, status=404, mimetype="text/html")

    @app.errorhandler(500)
    def _internal_error(e):
        # Generic error surface: never echo exception messages or tracebacks.
        # Server-side logging keeps the original cause available to operators.
        original = getattr(e, "original_exception", None)
        _LOGGER.error("Unhandled server error on %s %s", request.method, request.path, exc_info=original or e)
        if request.path.startswith("/api/"):
            return jsonify({"error": "internal server error"}), 500
        return Response(
            '<!doctype html><html lang="en"><head><meta charset="utf-8">'
            "<title>Internal Server Error</title></head><body>"
            "<h1>Internal Server Error</h1><p>An unexpected error occurred.</p>"
            "</body></html>",
            status=500,
            mimetype="text/html",
        )

    @app.get("/health")
    def _health():
        return jsonify({"ok": True}), 200

    @app.get("/favicon.svg")
    @app.get("/favicon.ico")
    def _favicon():
        return Response(_builtin_favicon(), mimetype="image/svg+xml")

    @app.get("/")
    def _roll():
        return render_honor_roll_page(
            config=config,
            locale=g.locale,
            db_path=db_path,
            csp_nonce=g.csp_nonce,
            competition_id=request.args.get("competition") or None,
            year=_int_or_none(request.args.get("year")),
            medal=request.args.get("medal") or None,
            subject_code=request.args.get("subject") or None,
            school=request.args.get("school") or None,
            admin_authed=_authed(),
            lang=g.lang,
        )

    @app.get("/search")
    def _search():
        return render_search_page(
            config=config,
            locale=g.locale,
            db_path=db_path,
            csp_nonce=g.csp_nonce,
            name_query=request.args.get("q") or None,
            admin_authed=_authed(),
            lang=g.lang,
        )

    @app.get("/hall-of-fame")
    def _hall():
        return render_hall_of_fame_page(
            config=config,
            locale=g.locale,
            db_path=db_path,
            csp_nonce=g.csp_nonce,
            admin_authed=_authed(),
            lang=g.lang,
        )

    @app.get("/teams")
    def _teams():
        return render_teams_page(
            config=config,
            locale=g.locale,
            db_path=db_path,
            csp_nonce=g.csp_nonce,
            admin_authed=_authed(),
            lang=g.lang,
        )

    @app.get("/login")
    def _login_form():
        if not config.admin.enabled:
            return ("admin disabled", 404)
        if _authed():
            return redirect("/admin")
        return render_login_page(
            config=config,
            locale=g.locale,
            csp_nonce=g.csp_nonce,
            configured=bool(admin_password),
            csrf_token=ensure_csrf_token(session),
            lang=g.lang,
        )

    @app.post("/login")
    def _login():
        if not config.admin.enabled:
            return ("admin disabled", 404)
        ip = _client_ip()
        if not admin_password:
            return (
                render_login_page(
                    config=config, locale=g.locale, csp_nonce=g.csp_nonce, configured=False, lang=g.lang
                ),
                503,
            )
        # Fixed-window cap counts every POST from this IP, including malformed
        # or CSRF-rejected attempts, so brute-force volume is bounded.
        wait = login_post_limiter.check(ip)
        if wait > 0:
            record_activity(db_path, "login.rate_limit", ip=ip, detail=f"retry_after={wait}s")
            resp = make_response(
                render_login_page(
                    config=config,
                    locale=g.locale,
                    csp_nonce=g.csp_nonce,
                    locked_out=True,
                    retry_after=wait,
                    csrf_token=ensure_csrf_token(session),
                    lang=g.lang,
                ),
                429,
            )
            resp.headers["Retry-After"] = str(wait)
            return resp
        # CSRF: the token is minted on GET /login and echoed back in a hidden field.
        if not csrf_valid(session, request.form.get("csrf_token")):
            record_activity(db_path, "login.csrf_reject", ip=ip)
            return (
                render_login_page(
                    config=config,
                    locale=g.locale,
                    csp_nonce=g.csp_nonce,
                    error=True,
                    csrf_token=ensure_csrf_token(session),
                    lang=g.lang,
                ),
                400,
            )
        # Brute-force lockout takes precedence over checking the password.
        wait = login_limiter.retry_after(ip)
        if wait > 0:
            record_activity(db_path, "login.lockout", ip=ip, detail=f"retry_after={wait}s")
            resp = make_response(
                render_login_page(
                    config=config,
                    locale=g.locale,
                    csp_nonce=g.csp_nonce,
                    locked_out=True,
                    retry_after=wait,
                    csrf_token=ensure_csrf_token(session),
                    lang=g.lang,
                ),
                429,
            )
            resp.headers["Retry-After"] = str(wait)
            return resp
        supplied = request.form.get("password") or ""
        if hmac.compare_digest(supplied, admin_password):
            login_limiter.reset(ip)
            session.permanent = True
            session["admin"] = True
            session.pop("csrf_token", None)  # rotate the token on privilege change
            record_activity(db_path, "login.success", ip=ip)
            return redirect("/admin")
        login_limiter.record_failure(ip)
        record_activity(db_path, "login.failure", ip=ip)
        return (
            render_login_page(
                config=config,
                locale=g.locale,
                csp_nonce=g.csp_nonce,
                error=True,
                csrf_token=ensure_csrf_token(session),
                lang=g.lang,
            ),
            401,
        )

    @app.post("/logout")
    def _logout():
        if not csrf_valid(session, request.form.get("csrf_token")):
            return ("invalid CSRF token", 400)
        if session.get("admin"):
            record_activity(db_path, "logout", ip=_client_ip())
        session.pop("admin", None)
        session.pop("csrf_token", None)
        return redirect("/")

    @app.get("/admin")
    def _admin():
        if not config.admin.enabled:
            return ("admin disabled", 404)
        if not _authed():
            return redirect("/login")
        return render_admin_page(
            config=config,
            locale=g.locale,
            db_path=db_path,
            csp_nonce=g.csp_nonce,
            admin_authed=True,
            csrf_token=ensure_csrf_token(session),
            lang=g.lang,
        )

    @app.post("/api/admin/achievements")
    def _add():
        if not config.admin.enabled:
            return jsonify({"error": "admin disabled"}), 404
        if not _authed():
            return jsonify({"error": "authentication required"}), 401
        if not csrf_valid(session, request.headers.get("X-CSRF-Token")):
            return jsonify({"error": "invalid CSRF token"}), 403
        created = honor_api.add_achievement(config=config, db_path=db_path, payload=_json_body())
        record_activity(db_path, "admin.add", ip=_client_ip(), target=created.id)
        return jsonify(asdict(created)), 201

    @app.delete("/api/admin/achievements/<int:achievement_id>")
    def _delete(achievement_id: int):
        if not config.admin.enabled:
            return jsonify({"error": "admin disabled"}), 404
        if not _authed():
            return jsonify({"error": "authentication required"}), 401
        if not csrf_valid(session, request.headers.get("X-CSRF-Token")):
            return jsonify({"error": "invalid CSRF token"}), 403
        removed = honor_api.delete_achievement(db_path, achievement_id=achievement_id)
        record_activity(db_path, "admin.delete", ip=_client_ip(), target=achievement_id)
        return jsonify({"deleted": removed, "id": achievement_id})

    @app.get("/api/stats")
    def _stats_api():
        from luonvuitoi_honor.honorroll import stats

        return jsonify(stats(config, db_path))

    @app.get("/api/search")
    def _search_api():
        from dataclasses import asdict as _asdict

        from luonvuitoi_honor.honorroll import search_student

        q = request.args.get("q") or ""
        if not q.strip():
            return jsonify({"results": [], "query": ""})
        rows = search_student(db_path, name_query=q)
        return jsonify({"query": q, "results": [{**_asdict(r)} for r in rows]})

    @app.after_request
    def _headers(response: Response) -> Response:
        # One helper applies the full header set to every response (HTML, JSON,
        # files, errors). Every inline script/style carries the per-request nonce.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; "
            f"script-src 'self' 'nonce-{g.csp_nonce}'; "
            f"style-src 'self' 'nonce-{g.csp_nonce}'; "
            "img-src 'self' data:; "
            "frame-ancestors 'none'; "
            "base-uri 'none'; "
            "form-action 'self'; "
            "object-src 'none'"
        )
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if force_hsts:
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        if allowed_origins and request.path.startswith("/api/"):
            origin = request.headers.get("Origin")
            if origin and ("*" in allowed_origins or origin in allowed_origins):
                response.headers["Access-Control-Allow-Origin"] = "*" if "*" in allowed_origins else origin
                response.headers.setdefault("Vary", "Origin")
        # Remember an explicit language choice so it sticks across pages.
        if request.args.get("lang") in ("en", "vi"):
            response.set_cookie(
                "lang",
                request.args["lang"],
                max_age=31536000,
                samesite="Lax",
                httponly=True,
                secure=(mode == "production"),
            )
        return response

    return app


def _flag(name: str) -> bool:
    """Truthy check for an env flag (1/true/yes/on)."""
    return os.environ.get(name, "").strip().lower() in ("1", "true", "yes", "on")


def _int_env(name: str, default: int) -> int:
    """Read a positive integer env var, falling back to ``default`` if unset/invalid."""
    try:
        value = int(os.environ.get(name, ""))
    except ValueError:
        return default
    return value if value >= 1 else default


def _client_ip() -> str:
    """Best-effort client IP. ProxyFix rewrites remote_addr from X-Forwarded-For
    when TRUST_PROXY_HEADERS is set, so this is correct behind a trusted proxy."""
    return request.remote_addr or "unknown"


def _resolve_lang(config: HonorConfig) -> str:
    """Pick UI language: ?lang= override -> saved cookie -> Accept-Language -> config default."""
    lang = request.args.get("lang")
    if lang not in ("en", "vi"):
        lang = request.cookies.get("lang")
    if lang not in ("en", "vi"):
        lang = request.accept_languages.best_match(["vi", "en"]) or config.project.locale
    return lang


def _int_or_none(v: str | None) -> int | None:
    if not v:
        return None
    try:
        return int(v)
    except ValueError:
        return None
