"""Identity context for Application Services (Phase 6 Step 2).

Per Services & Jobs Implementation Blueprint §28 Step 2 + Architecture §3.

This sub-package re-exports a thin scope-shaped ``ServiceIdentityContext``
used as a parameter into Application Service methods. The full Phase 2
``configuration.identity.IdentityContext`` is still the canonical
identity / audit type; ``ServiceIdentityContext`` is a service-level
projection that carries only the fields services need (workspace_id,
user_id, correlation_id) plus optional propagated audit context.
"""

from __future__ import annotations

from services.identity.context_models import (
    ServiceIdentityContext,
    from_phase2_identity,
)

__all__ = [
    'ServiceIdentityContext',
    'from_phase2_identity',
]
