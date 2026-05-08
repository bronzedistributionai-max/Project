"""``migrations/`` — Alembic environment + revision scripts.

Per A5 baseline + Blueprint §5 + §13.

- ``env.py`` — Alembic env (online + offline modes).
- ``script.py.mako`` — revision template.
- ``versions/`` — revision scripts (linear, forward-only per A5 line 41).
- ``alembic.ini`` lives at the project root (next to ``pyproject.toml``).
"""

from __future__ import annotations
