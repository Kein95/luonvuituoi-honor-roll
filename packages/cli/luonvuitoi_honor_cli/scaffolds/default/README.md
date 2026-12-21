# {{ project_name }}

A student honor-roll portal scaffolded by `lvt-honor`

## Quickstart

```bash
pip install -r requirements.txt
lvt-honor import <your-results.csv> --competition demo-a --year 2027 --dry-run
lvt-honor import <your-results.csv> --competition demo-a --year 2027 --replace
lvt-honor dev
# Access at http://127.0.0.1:5000
```

The scaffolded `honor.config.json` ships archived 2025 editions plus upcoming 2027 editions (`"upcoming": true`), so the "coming soon" banner renders immediately. When results are published, set `"upcoming": false` (or remove the flag) for that edition. Rolling to a new season is config-only — see `docs/season-rollout.md` in the toolkit repo.

## Files

- `honor.config.json`: The whole portal config (competitions, medals, editions, display).
- `data/`: The SQLite store (`{{ project_slug }}.db`) is created on first import/seed and is **not committed** (`.gitignore` excludes `*.db`).
- `.env.example`: Copy to `.env`; set `ADMIN_PASSWORD` and a 32+ byte `SECRET_KEY` for production, or `admin.enabled: false`.
- `api/index.py`: Vercel serverless entrypoint.

## Data format

Each source row (CSV/Excel/JSON) maps via `data_mapping` in the config.
Minimal columns: `name`, `medal`. Optional: `candidate_no`, `school`, `rank`, `subject`, `percentile`.

## Deploy

- **Vercel**: Add a `buildCommand` that regenerates `data/{{ project_slug }}.db` from your committed source JSON (`lvt-honor import ... --replace`) before `vercel deploy` (uses `api/index.py`). Never commit the binary DB. Set `ADMIN_PASSWORD`, `SECRET_KEY` (32+ bytes), and `PUBLIC_BASE_URL` in the Vercel dashboard; production boot mode refuses insecure admin defaults.
- **Docker**: Build from the repo-root `Dockerfile`; pass `ADMIN_PASSWORD`, `SECRET_KEY`, and `HONOR_ENV=production`.
