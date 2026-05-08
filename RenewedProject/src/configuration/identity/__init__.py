"""Identity sub-package — ``IdentityContext`` + ``AuditContext`` + factories.

Per Configuration Architecture §6.4 + §7.4 + Blueprint §8 + §8a.

CRITICAL invariants:
- ``IdentityContext`` field name is ``actor`` (NOT ``user``) per Batch 7 /
  Database §12.1.8 audit alignment.
- ``correlation_id`` REQUIRED at construction.
- ``AuditContext.from_identity(identity_ctx, operation: str)`` is the ONLY
  canonical constructor. ``from_communication_context()`` and
  ``from_context_var()`` REMOVED per RCG-003 / F-013.
- ContextVars allowed ONLY at Communication boundary middleware + Logging
  correlation adapter. Database / Services / BL / UI MUST receive explicit
  ``IdentityContext`` / ``AuditContext`` parameter.
"""

from __future__ import annotations

from configuration.identity.actor_kind import ActorKind
from configuration.identity.audit_context import AuditContext
from configuration.identity.identity_context import IdentityContext
from configuration.identity.identity_context_provider import (
    DefaultIdentityContextProvider,
    IdentityContextProvider,
)
from configuration.identity.identity_source import IdentitySource

__all__ = [
    'ActorKind',
    'AuditContext',
    'DefaultIdentityContextProvider',
    'IdentityContext',
    'IdentityContextProvider',
    'IdentitySource',
]
