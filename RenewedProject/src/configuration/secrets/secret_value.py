"""``SecretValue`` — opaque wrapper for secret material.

Per Configuration Blueprint §3.15 + §7.13 + §13.11.

CRITICAL: ``repr()`` and ``str()`` always return ``'**********'``;
direct value access only via ``get_secret_value()`` (audit-tagged for
review by Logging redaction policy per Manifest §4.1).

Pydantic ships ``SecretStr`` / ``SecretBytes`` natively. This module
re-exports a Configuration-owned alias so consumers import from a stable
path that's independent of any future Pydantic API change.
"""

from __future__ import annotations

from pydantic import SecretBytes, SecretStr

# Public alias — typed config models use ``SecretValue`` (= Pydantic ``SecretStr``).
SecretValue = SecretStr
SecretBytesValue = SecretBytes

__all__ = [
    'SecretBytesValue',
    'SecretValue',
]
