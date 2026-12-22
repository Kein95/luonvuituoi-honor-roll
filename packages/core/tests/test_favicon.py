"""Tests for the built-in favicon routes and the base-template icon link."""

from __future__ import annotations

import copy
import json
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

import pytest
from luonvuitoi_honor_cli.server import build_app

_SVG_NS = "{http://www.w3.org/2000/svg}"
_ENV_VARS = (
    "HONOR_ENV",
    "VERCEL_ENV",
    "ADMIN_PASSWORD",
    "SECRET_KEY",
    "TRUSTED_HOSTS",
    "PUBLIC_BASE_URL",
    "FORCE_HSTS",
    "TRUST_PROXY_HEADERS",
    "ALLOWED_ORIGINS",
)


class _IconLinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.icon_links: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        if tag == "link" and values.get("rel") == "icon":
            self.icon_links.append(values)


def _icon_links(html: str) -> list[dict[str, str | None]]:
    parser = _IconLinkParser()
    parser.feed(html)
    parser.close()
    return parser.icon_links


class _TableRegionParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.regions: list[dict[str, str | None]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        classes = (values.get("class") or "").split()
        if "tbl-wrap" in classes:
            self.regions.append(values)


def _table_regions(html: str) -> list[dict[str, str | None]]:
    parser = _TableRegionParser()
    parser.feed(html)
    parser.close()
    return parser.regions


def _client_with_logo(
    config_dict: dict,
    populated_db: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    logo_url: str | None,
):  # type: ignore[no-untyped-def]
    for name in _ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ADMIN_PASSWORD", "test-secret")
    monkeypatch.setenv("SECRET_KEY", "test-secret-key")
    config = copy.deepcopy(config_dict)
    config["project"]["branding"] = {"logo_url": logo_url}
    cfg_file = tmp_path / "honor.config.json"
    cfg_file.write_text(json.dumps(config), encoding="utf-8")
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    (data_dir / f"{config['project']['slug']}.db").write_bytes(populated_db.read_bytes())
    app = build_app(cfg_file, tmp_path)
    app.testing = True
    return app.test_client()


def test_favicon_svg_is_served_as_svg(app_client) -> None:  # type: ignore[no-untyped-def]
    resp = app_client.get("/favicon.svg")
    assert resp.status_code == 200
    assert resp.mimetype == "image/svg+xml"
    root = ET.fromstring(resp.data)
    assert root.tag == f"{_SVG_NS}svg"
    assert len(root) > 0


def test_favicon_ico_is_served(app_client) -> None:  # type: ignore[no-untyped-def]
    resp = app_client.get("/favicon.ico")
    assert resp.status_code == 200
    body = resp.data
    assert body.lstrip().startswith(b"<svg") or body[:4] == b"\x00\x00\x01\x00"


def test_home_declares_builtin_icon_when_logo_url_unset(app_client) -> None:  # type: ignore[no-untyped-def]
    resp = app_client.get("/")
    assert resp.status_code == 200
    assert _icon_links(resp.get_data(as_text=True)) == [
        {"rel": "icon", "type": "image/svg+xml", "href": "/favicon.svg"}
    ]


def test_home_keeps_logo_url_icon_when_set(config_dict, populated_db, tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    client = _client_with_logo(config_dict, populated_db, tmp_path, monkeypatch, logo_url="/brand/logo.png")
    resp = client.get("/")
    assert resp.status_code == 200
    assert _icon_links(resp.get_data(as_text=True)) == [{"rel": "icon", "href": "/brand/logo.png"}]


def test_home_table_wrapper_is_focusable_region(app_client) -> None:  # type: ignore[no-untyped-def]
    resp = app_client.get("/")
    assert resp.status_code == 200
    regions = _table_regions(resp.get_data(as_text=True))
    assert len(regions) == 1
    region = regions[0]
    assert region["tabindex"] == "0"
    assert region["role"] == "region"
    assert region["aria-label"] and region["aria-label"].strip()


def test_unknown_path_returns_branded_404(app_client) -> None:  # type: ignore[no-untyped-def]
    resp = app_client.get("/this-page-does-not-exist")
    assert resp.status_code == 404
    html = resp.get_data(as_text=True)
    assert "Test Roll" in html  # shared site header brand
    assert "Page not found" in html  # localized 404 heading
    assert 'href="/"' in html and 'href="/search"' in html
    assert "Werkzeug" not in html
    vi = app_client.get("/this-page-does-not-exist?lang=vi")
    assert vi.status_code == 404
    assert "Không tìm thấy trang" in vi.get_data(as_text=True)
