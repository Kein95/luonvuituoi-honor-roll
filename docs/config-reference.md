# Configuration reference

`honor.config.json` constitutes the entire portal. Every key is validated by Pydantic models (`extra="forbid"`), causing typos to fail at load time. The committed [`honor.schema.json`](https://github.com/Kein95/luonvuituoi-honor-roll/blob/main/honor.schema.json) provides editors with autocomplete capability; point your file to it:

```jsonc
{
  "$schema": "https://raw.githubusercontent.com/Kein95/luonvuituoi-honor-roll/main/honor.schema.json",
  "project": { /* … */ }
}
```

## Top-level keys

| Key | Type | Required | Description |
|-----|------|----------|-------------|
| `project` | object | ✓ | Display name, slug, locale, tagline, branding. |
| `competitions` | array | ✓ (≥1) | The competitions you publish (Demo Olympiad A, Demo Olympiad B, …). |
| `editions` | array | ✓ (≥1) | competition + year pairs you've run. |
| `medals` | object | ✓ (≥1) | Global medal registry: code → definition. |
| `data_mapping` | object | | Column-name mapping for ingest. |
| `display` | object | | UI layout + defaults. |
| `admin` | object | | Admin surface toggle + auth mode. |

## `project`

```json
"project": {
  "name": "LUONVUITUOI HONOR ROLL",
  "slug": "demo-honor",
  "locale": "vi",
  "tagline": "Vinh danh học sinh Việt Nam",
  "branding": { "primary_color": "#667eea", "accent_color": "#764ba2", "logo_url": null }
}
```

- `slug` must be lowercase kebab-case; it names the SQLite file (`data/<slug>.db`).
- `locale` is `"en"` or `"vi"`; selects the UI strings.
- `branding.logo_url` must start with `/`, `http://`, `https://`, or `data:image/` (XSS sink closed). When it is unset, pages declare the built-in SVG icon at `/favicon.svg`; setting `logo_url` replaces that icon link.

## `competitions[]`

```json
{
  "id": "demo-a",
  "name": "Demo Olympiad A",
  "name_vi": "Demo Olympiad A",
  "candidate_field": "sbd",
  "subjects": [
    { "code": "MATH", "name": "Mathematics", "name_vi": "Toán học" }
  ],
  "medals": ["GOLD", "SILVER", "BRONZE", "MERIT"]
}
```

- `id` is a URL-safe identifier `[A-Za-z0-9_-]+`.
- `medals` is uppercased + deduped on load; every entry **must** exist in the top-level `medals` registry (validated cross-field).

## `editions[]`

```json
{ "competition_id": "demo-a", "year": 2025, "label": "Demo Olympiad A 2025" },
{ "competition_id": "demo-a", "year": 2027, "label": "Năm học 2026-2027 - Demo Olympiad A", "upcoming": true }
```

- `competition_id` must reference a declared competition (validated cross-field).
- `(competition_id, year)` pairs must be unique, with one edition per competition per year.
- Editions accumulate across seasons; rolling to a new year is config-only (no code changes). Set `"upcoming": true` for a declared edition with no data yet — the UI lists its `label` in a "coming soon" banner and includes the year in the filter facets. Clear the flag once results are published. See [Season rollout](season-rollout.md).

## `medals`

```json
"medals": {
  "GOLD":   { "rank": 1, "label_en": "Gold Medal",   "label_vi": "Huy chương Vàng", "color": "#FFD700", "icon": "🥇" },
  "SILVER": { "rank": 2, "label_en": "Silver Medal", "label_vi": "Huy chương Bạc",  "color": "#C0C0C0", "icon": "🥈" }
}
```

- `rank` determines sort order (lower = more prestigious; ranks must be unique).
- `color` is a hex string used for the medal badge background.

## `data_mapping`

Maps your source file's headers to the logical fields. Defaults assume `candidate_no`, `name`, `grade`, `photo`, `school`, `rank`, `medal`, `subject` columns. `photo` is a URL (https, a site-relative `/path`, or a `data:` URI) shown as the student's avatar:

```json
"data_mapping": {
  "candidate_no_col": "candidate_no",
  "name_col": "name",
  "grade_col": "grade",
  "photo_col": "photo",
  "school_col": "school",
  "rank_col": "rank",
  "medal_col": "medal",
  "subject_col": "subject",
  "percentile_col": null
}
```

Set any optional column to `null` (or omit it) when your source doesn't have it.

## `display`

```json
"display": {
  "layout": "both",
  "show_rank": true,
  "show_percentile": false,
  "cards_per_row": 4,
  "default_competition": null,
  "default_year": null
}
```

- `layout`: `"cards"`, `"table"`, or `"both"`.
- `cards_per_row`: 1–8 (responsive grid collapses on mobile regardless).

## `admin`

```json
"admin": {
  "enabled": true,
  "auth_mode": "password",
  "allow_insecure_password": false,
  "password": null,
  "secret_key": null
}
```

| Field | Type | Default | Description |
|-------|------|---------|-------------|
| `allow_insecure_password` | boolean | `false` | Demo-only escape hatch: allow a weak/placeholder admin password and config-embedded demo credentials in production while `admin.enabled: true`. |
| `password` | string \| null | `null` | Demo-only admin password baked into committed config; used only when `allow_insecure_password: true` and `ADMIN_PASSWORD` env is unset. |
| `secret_key` | string \| null | `null` | Demo-only session-signing secret baked into committed config; used only when `allow_insecure_password: true` and `SECRET_KEY` env is unset. |

`allow_insecure_password` is a demo-only escape hatch for public synthetic-data demos (e.g. `ADMIN_PASSWORD=admin`). When `true`, the production boot guard downgrades the placeholder-password refusal into a loud warning (`ADMIN password intentionally insecure (allow_insecure_password=true) — demo only`) instead of refusing to boot, and honors `admin.password` / `admin.secret_key` from the config. Resolution precedence is **environment first, committed config second**: `ADMIN_PASSWORD` env beats `admin.password`, and `SECRET_KEY` env beats `admin.secret_key`. Config-embedded values are ignored unless `allow_insecure_password: true` (no silent fallback); when they are used, boot logs a loud warning: `ADMIN credentials come from committed demo config — anyone can read them; demo only`. Production still hard-refuses to boot when neither source provides a password or secret, and every env `SECRET_KEY` check (missing, placeholder, too short) is unchanged. **Never enable this or commit `password`/`secret_key` for real seasons or real student data** — leave `allow_insecure_password` `false` (the default) and provide real credentials via environment variables only.

!!! warning "Admin auth scope"
    The admin surface (`/admin` + `/api/admin/*`) is protected by **built-in session authentication**: `/login` verifies `ADMIN_PASSWORD`, sets a signed session cookie (`SECRET_KEY`, at least 32 bytes in production), and enforces CSRF tokens, per-IP login rate limiting, and an audit log. In production mode (`HONOR_ENV=production`, or `VERCEL_ENV=production` on Vercel) the app refuses to boot while `enabled: true` and `ADMIN_PASSWORD`/`SECRET_KEY` are missing, placeholder, or weak; in development it logs warnings. See [Admin auth](admin-auth.md) and [Season rollout](season-rollout.md). Set `enabled: false` to disable the write surface entirely.
