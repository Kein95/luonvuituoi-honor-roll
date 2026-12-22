# Changelog

All notable changes to LUONVUITUOI-HONOR ROLL. Format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/); project uses [SemVer](https://semver.org/).

## [Unreleased]

### Fixed

- **Built-in favicon**: the portal serves a bundled SVG medal icon at `/favicon.svg` (and `/favicon.ico`) and declares it in the base template whenever `branding.logo_url` is unset, so first visits no longer hit a 404 icon request; a configured `logo_url` still replaces it.
- **Keyboard-accessible board table**: the public honor-roll table wrapper (`.tbl-wrap`) is now a focusable `region` (`tabindex="0"`, `role="region"`, localized EN/VI `aria-label`) with the standard focus outline, so keyboard users can scroll it on narrow viewports (fixes axe-core `scrollable-region-focusable`).
- **Branded 404 page**: unknown URLs now render a localized 404 page in the shared site layout with links home and to search instead of Werkzeug's default plain page; unknown `/api/*` paths still return JSON.

## [0.3.0] - 2026-12-22

- **Docs match the committed demo DB**: `data/honor-demo.db` is a committed, force-added synthetic demo artifact regenerated locally from `examples/demo-honor` JSON by `scripts/prepare_demo_db.py`; `vercel.json` declares no `buildCommand`. `docs/season-rollout.md` and README now describe that and add a precondition list to clear before loading a real cohort.
- **Demo-only deployment warnings**: new "Demo-only deployment" section in `docs/deploy-vercel.md` (EN/VI) with pointers from the security and admin-auth docs; covers repo-path static exposure (verified 200 for `/honor.config.json` and `/data/honor-demo.db`), the public config signing key, the read-only Vercel filesystem (no audit rows, 500 on admin writes), per-instance login limits, and `TRUST_PROXY_HEADERS`. Also corrected the stale 2027 "coming soon" banner expectation.
- **Boot warnings (demo still boots)**: production mode now logs a warning when the signing key comes from committed config (`allow_insecure_password`) and names the public-key/forged-session risk, and when `TRUST_PROXY_HEADERS` is unset.
- **POST-only logout**: `/logout` accepts POST only; the nav logout control is a form carrying the session CSRF token. GET returns 405 and POST without a valid token returns 400.
- **Docker hardening**: multi-stage build keeps `build-essential` and `curl` out of the runtime image, the `python:3.11-slim` base image is pinned by digest, `gunicorn` is pinned to `23.0.0`, and the health probes use Python instead of curl.
- **CI supply-chain hardening**: least-privilege workflow permissions, SHA-pinned actions, gitleaks secret scan, dependency-review, and a push/PR + weekly `pip-audit` gate.
- **Security hardening**: CSP nonce headers with every inline `<script>`/`<style>` nonce'd (no `unsafe-inline`), cookie hardening (`Secure`/`HttpOnly`/`SameSite=Lax`), `TRUSTED_HOSTS` enforcement, 2 MB request body cap, generic 500 handlers, fixed-window login rate limiting (10/min/IP, bounded state), and Flask 3.1.3 / Werkzeug 3.1.9 dependency bumps.

### Added

- **Neobrutalist portal UI redesign**: shared token system and components across gallery, search, hall of fame, teams, login, and admin pages (system font stacks; the Google Fonts link and CSP `font-src` entry are removed). PNG card fixes: fonts are awaited before drawing, vector medal shapes replace emoji, Vietnamese names wrap via `fillText` width limits, and filenames are NFC-normalised with a Windows reserved-name guard.
- **Opt-in Claymorphism theme**: a header theme switch (persisted in `localStorage`, synced across tabs, with a pre-paint script to avoid a flash) selects a `clay` theme with softer radii, layered shadows, and a pastel palette; the default stays the neobrutalist theme and PNG card colours are pinned to the classic palette so downloads are identical across themes.
- **Medal-tier colours**: both palettes gain tiered medal colours, and medal/team award codes are mapped to semantic tiers carried through the gallery, hall, search, teams, modal, and admin views.
- **VIP hall of fame**: a plaque-style hero and a top-3 podium ahead of the existing tier-band card grid, in both themes.
- **Demo credentials in config**: new `admin.password` and `admin.secret_key` fields (default null), resolved env-first and used for the session and `/login` only when the new `admin.allow_insecure_password` flag (default false) is set. With that flag the production boot guard logs a demo-only warning for a placeholder password instead of refusing; a missing password and all `SECRET_KEY` checks remain hard failures.
- **Admin on the live demo**: the root demo config re-enables admin using the committed demo credentials.

### Changed

- **Demo DB shipping reversed**: the 0.2.0 decision to regenerate the demo DB at Vercel build time (via `requirements.txt`, then a toolkit pip install, then `uv run`) was replaced by committing `data/honor-demo.db` and dropping the Vercel `buildCommand`; admin was briefly disabled on the demo deploy in between.
- **Demo 2027 banner retired**: the root demo 2027 editions are no longer marked `upcoming`, so the "coming soon" banner is gone while the editions and year facet stay.## [0.2.0] - 2026-12-21

### Added

- **Login brute-force rate limiting**: Per-IP guard locks the login form after `ADMIN_LOGIN_MAX_ATTEMPTS` (default 5) failed attempts for `ADMIN_LOGIN_LOCKOUT_SECONDS` (default 60); returns HTTP 429 + `Retry-After` while locked. In-process (single-instance) by design.
- **CSRF protection on admin writes**: Per-session token, hidden field on the login form and `X-CSRF-Token` header on the admin write API; missing/invalid token returns 403 (API) or 400 (login form). Token rotates on login and logout.
- **Audit logging**: Login success/failure/lockout and admin add/delete are appended to an `admin_activity` SQLite table (timestamp, action, IP, target).
- **Docs parity with LUONVUITUOI-CERT**: All docs now bilingual (EN + VI); new guides include user guide, admin auth, operations, security, and troubleshooting.
- **2027 season rollover (config-only)**: Root `honor.config.json`, `examples/demo-honor/honor.config.json`, and the `lvt-honor init` scaffold template declare 2027 editions with `"upcoming": true` alongside the existing 2025/2026 editions; the public UI shows them in the "coming soon" banner and year facets. New `docs/season-rollout.md` (VI) checklist added to the MkDocs nav.
- **Production boot guard**: `HONOR_ENV=production` (aliases `prod`, `enforce`; implied by `VERCEL_ENV=production`) refuses to start while `admin.enabled: true` and `ADMIN_PASSWORD`/`SECRET_KEY` are missing, placeholder, or shorter than 32 bytes, or when debug env flags are on; development mode logs loud warnings. Unknown `HONOR_ENV` fails closed.
- **Idempotent import counts + dry-run**: `lvt-honor import --dry-run` validates and prints planned counts without creating the DB; `import` and `import-teams` print exact `before/deleted/inserted/skipped/after` counts and exit non-zero on mismatch. New `count_edition`, `count_teams_edition`, and `plan_ingest` engine helpers.
- **Demo DB regeneration script**: `scripts/prepare_demo_db.py` rebuilds `data/honor-demo.db` from committed synthetic JSON with replace semantics and exact-count checks; root `vercel.json` runs it as `buildCommand`.

### Changed

- **No binary DB in git**: The committed `data/honor-demo.db` is removed; Vercel regenerates it from JSON at build time and bundles `data/**` via `includeFiles`. `docs/deploy-vercel.md` (EN/VI), README, and scaffold docs describe the build-time regeneration and production boot guard.
- **Docs drift fixed**: `docs/config-reference.md` (EN/VI) now describes built-in session authentication instead of claiming none; `docs/security.md` (EN/VI) corrects admin/CORS claims; quickstart, README, operations queries, and scaffold README show the 2027 upcoming edition; `.env.example` files document `HONOR_ENV` and 32-byte `SECRET_KEY`.
- **Copyright + versions**: bumped core, CLI, and workspace versions to 0.2.0 (`luonvuitoi-honor>=0.2.0` dependency floor); LICENSE and MkDocs copyright updated to 2027.

## [0.1.0] - 2026-06-15

Initial public release. Config-driven student honor-roll toolkit. This is the publishing sibling of [LUONVUITUOI-CERT](https://github.com/Kein95/luonvuituoi-cert).

### Added

- **Config-driven honor-roll engine** (`packages/core/luonvuitoi_honor`): Pydantic `HonorConfig` models with cross-field validation (editions reference declared competitions, medals are registered, IDs/codes/ranks unique), JSON loader with readable error messages, and an exported `honor.schema.json` for editor autocomplete.
- **SQLite store**: A single flat `achievements` table (one row per award) with filter indexes. The natural unit for an honor roll is that a student with three medals produces three rows, and every public listing is a single indexed SELECT rather than a fan-out across per-edition tables.
- **Ingest layer**: CSV / Excel / JSON readers with a projection orchestrator that normalizes medals to uppercase, skips rows without a name or recognized medal, and supports `--replace` for idempotent per-edition re-imports.
- **Query engine**: Medal-ranked listing (most prestigious first) with competition/year/medal/subject/school filters and facets, case-insensitive student name search across all editions, dashboard stats (totals plus per-medal plus top schools), and an admin listing.
- **Public surfaces**: Animated, responsive honor roll (`/`) with cards, table, stat dashboard, and competition/year/medal/subject/school filters; student search (`/search`); all-time **Hall of Fame** (`/hall-of-fame`); **All-Star Teams** (`/teams`); and a password-gated admin (`/login` → `/admin`, add/delete via `/api/admin/*`). Student cards open a detail popup with per-student and whole-board PNG export.
- **Student records** carry an optional grade and photo (shown as a round avatar). Upcoming editions render a "coming soon" banner, and team/group awards have their own configurable registry.
- **Admin authentication**: Password login (`ADMIN_PASSWORD`) over a signed-cookie session (`SECRET_KEY`, `SameSite=Lax`); `/admin` and the write API redirect/401 until authenticated. Registry codes are validated to safe identifiers (no SQL-injection path).
- **Deploy hardening (env-driven)**: `FORCE_HSTS` (HSTS header), `TRUST_PROXY_HEADERS` (ProxyFix), `ALLOWED_ORIGINS` (CORS allow-list for `/api/*`), `PUBLIC_BASE_URL` (canonical and og:url).
- **Multi-competition / multi-year**: One config declares every competition (Demo Olympiad A, Demo Olympiad B, and so on), their subjects, and editions (competition and year). A global medal registry (rank, EN/VI label, color, icon) keeps badges consistent across competitions.
- **Bilingual UI (VI / EN)**: Auto-detects the browser language (`Accept-Language`), with a manual VI|EN toggle remembered via cookie and English fallback for missing keys. Medal, subject, and competition labels and taglines all localize.
- **CLI** (`lvt-honor`): `init` (atomic scaffold with validation round-trip), `import` (CSV/Excel/JSON achievements, `--replace`), `import-teams` (team awards), `seed` (fake data), `dev` (Flask server with per-request CSP nonce and security headers).
- **Reference demo** (`examples/demo-honor/`) with synthetic, anonymized placeholder data generated by `prepare_demo.py` (achievements and teams). No real personal data is included.
- **Deploy-ready**: Vercel serverless (`api/index.py`) and Docker (`wsgi.py`, `Dockerfile`, `docker-compose.yml`, non-root user, `/health` probe).
- **CI/CD**: GitHub Actions `test.yml` (py 3.11 and 3.12 matrix, scaffold round-trip smoke), `lint.yml` (ruff and mypy), `publish-docs.yml` (MkDocs Material to GitHub Pages). Dependabot for pip, github-actions, and docker.
- **Test suite**: 98 tests covering config models (positive and negative cases for every invariant, including unsafe-code rejection), loader, ingest (readers, orchestrator, teams), queries (filtering, ranking, search, stats, hall-of-fame, teams), API (add/delete/grade/photo validation), UI renderers, locale, schema sync, CLI smoke, and E2E tests hitting the full Flask surface (auth, HSTS/CORS, language switch).
- **Docs**: MkDocs Material site with EN and VI, covering quickstart, configuration reference, architecture, and deploy guides.
- **Governance**: `SECURITY.md` (threat model and hardening checklist), `CONTRIBUTING.md`, and this changelog.

[Unreleased]: https://github.com/Kein95/luonvuituoi-honor-roll/compare/v0.3.0...HEAD
[0.3.0]: https://github.com/Kein95/luonvuituoi-honor-roll/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Kein95/luonvuituoi-honor-roll/compare/6c1e23e...v0.2.0
[0.1.0]: https://github.com/Kein95/luonvuituoi-honor-roll/compare/6c1e23e
