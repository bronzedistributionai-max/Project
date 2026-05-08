"""``lifecycle/`` — Database Startable/Stoppable composition surface.

Per Architecture §12.2.2 (Lifecycle owns initialize/dispose).
"""

from __future__ import annotations

from database.lifecycle.database_lifecycle import DatabaseLifecycle

__all__ = ['DatabaseLifecycle']
