# Deploy on Vercel

The root of this repo deploys the synthetic demo portal through `api/index.py`, which Vercel's `@vercel/python` runtime mounts as the WSGI app. Scaffolded projects use the same `api/index.py` entrypoint.

## 1. Scaffold + import locally

```bash
lvt-honor init my-awards --non-interactive
cd my-awards
lvt-honor import results.json --competition demo-a --year 2027 --dry-run
lvt-honor import results.json --competition demo-a --year 2027 --replace
```

The scaffolded config ships a `2027` edition flagged `"upcoming": true` (alongside the archived 2025 editions). Keep the source rows (CSV/Excel/JSON) in the repo and regenerate `data/<slug>.db` whenever they change (commit the synthetic demo DB, or generate it in CI for real data); see [Season rollout](season-rollout.md).

## How the demo DB is generated (committed artifact)

`data/honor-demo.db` **is committed** and ships with the function through the `functions["api/index.py"].includeFiles` glob in `vercel.json` (`data/**`). `vercel.json` declares no `buildCommand`: the static build container has no ready toolkit environment, so Vercel does not run Python at build time and simply bundles the checked-in DB with the toolkit source. The synthetic JSON files (`examples/demo-honor/data/demo-2025.json` and `demo-teams-2025.json`) remain the source of truth: after changing them, regenerate the DB locally and commit the updated binary:

```bash
python scripts/prepare_demo_db.py   # or .venv/Scripts/python.exe on Windows
```

`scripts/prepare_demo_db.py` projects the committed synthetic JSON into `data/honor-demo.db` using replace semantics, then checks the exact before/deleted/inserted/after counts and exits non-zero on mismatch. `.gitignore` still ignores `data/*.db` and `**/data/*.db` for local and generated databases, so the tracked `data/honor-demo.db` is a deliberate force-added demo artifact; other DB files stay out of git.

- **Local proof**: `python scripts/prepare_demo_db.py` regenerates the tracked DB from JSON in a fresh checkout; `--dry-run` prints planned counts without writing. Commit the regenerated DB whenever the demo JSON changes.
- **No `.vercelignore`**: the repo relies on `.gitignore` for local DB files; `.vercelignore` is intentionally absent so the `data/**` `includeFiles` glob can pick up the committed `data/honor-demo.db`.
- **Scaffolded projects**: for real rollouts, either add a `buildCommand` (only when the Python environment is available) that runs `lvt-honor import <source.json> --competition <id> --year <year> --replace`, or generate the DB locally/in CI and ship it. Never commit a real-award DB; the committed demo DB is synthetic only. For large rollouts, swap SQLite for a hosted database: the query engine accepts a `db_path`, so a connection-pool adapter is a small change.

## 2. Deploy

Commit + push first; deploy from a clean pushed commit (never a stale zip or dirty working tree):

```bash
npm i -g vercel
vercel deploy
```

Set environment variables in the Vercel dashboard:

| Variable | Purpose |
|----------|---------|
| `PUBLIC_BASE_URL` | Your `https://<project>.vercel.app` origin |
| `FORCE_HSTS` | `1` (Vercel terminates TLS) |
| `ADMIN_PASSWORD` | Required while `admin.enabled: true`; unlocks `/login` |
| `SECRET_KEY` | Random session-cookie secret, at least 32 bytes |
| `HONOR_ENV` | Optional; `VERCEL_ENV=production` on Vercel already selects production boot mode |

**Boot guard**: when `HONOR_ENV=production` (or `VERCEL_ENV=production`, as on Vercel), the app refuses to boot if `admin.enabled` is true and `ADMIN_PASSWORD`/`SECRET_KEY` are missing, placeholder, or shorter than 32 bytes. Set both secrets, or set `admin.enabled: false`. Locally (development mode) the same issues are logged as startup warnings.

## 3. Verify

```bash
curl https://<project>.vercel.app/health
# → {"ok":true}
```

Then open `/` (you should see the 2027 "coming soon" banner from `upcoming_editions`), `/search`, `/hall-of-fame`, `/teams`, and `/login`.

## Notes

- **Admin surface**: `/login` gates `/admin` and `/api/admin/*` with built-in session auth (`ADMIN_PASSWORD` + signed cookie via `SECRET_KEY`), login rate limiting, CSRF tokens, and an audit log. The production boot guard stops deploys with insecure defaults. A reverse-proxy allowlist or Vercel deployment protection remains optional defence in depth; `admin.enabled: false` disables the write surface entirely.
- **Cold starts**: the first request after idle spins up the serverless function (~200ms). The `/health` endpoint is dependency-free for fast probes.
