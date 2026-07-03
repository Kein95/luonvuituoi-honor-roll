"""Vercel serverless entrypoint (single-folder deploy).

``@vercel/python`` mounts this as the WSGI app. Unlike a scaffolded portal that
vendors the toolkit, this deploys straight from the monorepo: the real packages
live under ``packages/{core,cli}`` and are put on ``sys.path`` here, so there is
one source of truth and no vendored copies to drift. ``honor.config.json`` +
``data/`` sit at the repo root and travel with the deployed code (see
``vercel.json`` ``includeFiles``).
"""

import os
import sys
from pathlib import Path

_ROOT = Path(os.environ.get("PROJECT_ROOT", str(Path(__file__).resolve().parent.parent))).resolve()
for _pkg in ("packages/core", "packages/cli"):
    _p = str(_ROOT / _pkg)
    if _p not in sys.path:
        sys.path.insert(0, _p)

from luonvuitoi_honor_cli.server import build_app  # noqa: E402

app = build_app(_ROOT / "honor.config.json", _ROOT)
