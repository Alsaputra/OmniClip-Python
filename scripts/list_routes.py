"""GET /api/hunt-trends is not a route; find what the trends endpoints actually are."""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from omniclip.app import app  # noqa: E402

for route in app.routes:
    methods = ",".join(sorted(getattr(route, "methods", []) or []))
    print(f"{methods:18} {getattr(route, 'path', '?')}")
