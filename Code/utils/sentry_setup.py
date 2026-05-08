"""utils/sentry_setup.py
============================================================================
Patch 1 (#23): optional Sentry error reporting.

Initialization is explicit and opt-in — the user must set
``error_reporting_enabled: true`` and a non-empty ``sentry_dsn`` in
app_config.json. Without both, this module is a no-op.

Scrubbing rules:
    - Case text fields, trademark names, client names are NEVER sent.
    - The ``X-Caller-User`` header is replaced by a salted hash so
      support can correlate reports per user without knowing the name.
    - Request bodies are dropped entirely (may contain case payloads).
"""

from __future__ import annotations

import hashlib
import logging
import os
from typing import Any

logger = logging.getLogger(__name__)

_enabled: bool = False
_release: str = "unknown"


# Fields that MUST be redacted before upload. These are case-level
# payload keys that may carry client-identifying information.
_SENSITIVE_KEYS = frozenset({
    'mark_text', 'trademark_name', 'trademark_ar', 'trademark_en',
    'client_name', 'client_name_ar', 'client_name_en',
    'applicant', 'owner', 'owner_name', 'agent_name', 'address',
    'app_no', 'reg_no', 'file_contents', 'attachment_bytes',
    'row', 'case', 'case_dict', 'payload',  # container hints
})

# Batch 05 / Snake.md 7.14: free-text scrubber for exception messages
# and log records. Sentry's structured fields only catch values keyed
# by ``_SENSITIVE_KEYS``; a string like
# ``"cannot save case for 'Al-Rashid Holdings'"`` bypasses every
# structured filter. We regex-strip anything in single/double quotes
# inside error messages (client names, mark text are quoted by
# convention) and replace it with ``'[redacted]'``. Conservative —
# over-redacts rather than leak. Operators who want the raw message
# can still read rpc.log server-side keyed by the correlation id.
import re as _re

_QUOTED_PAYLOAD_PATTERN = _re.compile(
    r"""(['"])([^'"\n]{0,256})\1"""
)


def _scrub_free_text(value: str) -> str:
    """Replace quoted substrings with ``'[redacted]'``. Bounded at
    256 chars per quoted run so an adversarial message cannot
    catastrophically blow up the regex."""
    if not isinstance(value, str) or not value:
        return value
    return _QUOTED_PAYLOAD_PATTERN.sub(r"\1[redacted]\1", value)


def _scrub_event_core(event: dict, hint: dict) -> dict | None:
    """Actual scrubber body. Wrapped by ``_scrub_event`` which is
    defensive against bugs in this function."""
    # Drop any request body — may contain a full case payload.
    req = event.get('request') or {}
    req.pop('data', None)
    req.pop('query_string', None)

    # Redact known sensitive extras.
    extra = event.get('extra') or {}
    for k in list(extra.keys()):
        if k in _SENSITIVE_KEYS:
            extra[k] = '[redacted]'

    # Redact sensitive keys from breadcrumbs.
    for bc in event.get('breadcrumbs', {}).get('values', []) or []:
        data = bc.get('data') or {}
        for k in list(data.keys()):
            if k in _SENSITIVE_KEYS:
                data[k] = '[redacted]'
        # Batch 05 / Snake.md 7.14: breadcrumb messages are free text
        # (log records routed through LoggingIntegration) — scrub
        # quoted substrings.
        if 'message' in bc and isinstance(bc['message'], str):
            bc['message'] = _scrub_free_text(bc['message'])

    # Batch 05 / Snake.md 7.14: scrub the exception ``value`` (what
    # the user sees as ``str(exc)``) AND the logentry message. These
    # are the top PII leak vectors — exceptions frequently interpolate
    # user input verbatim.
    # MAIN-13 FIX (2026-04-17): scrub BOTH event['exception'] and
    # event['threads'] stacktrace frames. The previous implementation
    # only stripped locals from the exception branch — a legacy SDK
    # version attaching a thread dump would have leaked frame locals
    # (row dicts, mark_text etc.) past the scrubber.
    def _scrub_frames(frames_container) -> None:
        for frame in frames_container or []:
            if 'vars' in frame:
                frame['vars'] = {'_': '[redacted by batch 05]'}

    for exc_entry in event.get('exception', {}).get('values', []) or []:
        if 'value' in exc_entry and isinstance(exc_entry['value'], str):
            exc_entry['value'] = _scrub_free_text(exc_entry['value'])
        _scrub_frames(exc_entry.get('stacktrace', {}).get('frames', []))

    # MAIN-13: the previously-missing threads branch.
    for thread_entry in event.get('threads', {}).get('values', []) or []:
        _scrub_frames(thread_entry.get('stacktrace', {}).get('frames', []))

    logentry = event.get('logentry') or {}
    if 'message' in logentry and isinstance(logentry['message'], str):
        logentry['message'] = _scrub_free_text(logentry['message'])

    return event


def _scrub_event(event: dict, hint: dict) -> dict | None:
    """Batch 05 / Snake.md 7.15: defensive wrapper around the real
    scrubber. If anything inside ``_scrub_event_core`` raises, Sentry
    SDK's documented behaviour is to DROP the event entirely — which
    means the very crash we wanted to capture is invisible. We
    swallow the bug, log it once, and return a minimal placeholder
    event so the report still reaches Sentry (with a tag noting the
    scrubber failed) instead of being lost.
    """
    try:
        return _scrub_event_core(event, hint)
    except Exception as scrubber_exc:
        logger.warning(
            'sentry_setup._scrub_event: scrubber crashed (%s) — '
            'returning minimal event',
            scrubber_exc, exc_info=True,
        )
        # Return a stripped-down event so the report is still visible
        # in Sentry. We drop fields that might contain PII and tag
        # the event so operators know to investigate the scrubber.
        safe: dict = {
            'level': event.get('level', 'error'),
            'platform': event.get('platform', 'python'),
            'tags': {'scrubber_failed': 'true'},
            'message': 'Sentry scrubber failed — see server logs',
        }
        return safe


# F-008 (audit fix): per-install salt key in local_settings.json. Stored
# per-machine (NOT in app_config.json which can be shared across PCs via
# the wizard / invite flow) so the salt is unique to this install. The
# value is generated lazily on first use via secrets.token_hex(32) — 256
# bits of entropy means the resulting hash is not dictionary-recoverable
# even if Sentry data is later exfiltrated.
_SENTRY_SALT_LOCAL_SETTING_KEY = 'sentry_user_salt'


def _resolve_user_salt() -> str | None:
    """Resolve the per-install salt for the Sentry user-id hash.

    F-008 (audit fix): pre-fix this function defaulted to the public
    literal ``'trademarkmonitor-v1'`` whenever ``TRADEM_SENTRY_SALT``
    was unset. Because no audited code provisioned that env var, every
    install used the same salt and every user.id was a deterministic,
    dictionary-recoverable digest of the local username — anyone with
    Sentry access could correlate the same user across deployments OR
    recompute the digest for candidate usernames offline.

    Resolution order (any failure returns None — the caller MUST skip
    set_user rather than emit a weak pseudonym):

      1. ``TRADEM_SENTRY_SALT`` env var, when present and at least 16
         chars. Lets ops teams centralise salt management without
         touching the on-disk config.
      2. ``sentry_user_salt`` in ``local_settings.json``, generated
         on first use as ``secrets.token_hex(32)`` (256 bits). This
         is the production happy path — operators do not need to do
         anything. The salt is per-machine (local_settings.json is
         per-machine by design) so user.id values are NOT correlatable
         across deployments.
      3. Anything else → return None. Caller skips ``set_user``. The
         ``TRADEM_SENTRY_SALT`` lookup is preserved as the deliberate
         override channel; the public-literal fallback is GONE.
    """
    env_salt = os.environ.get('TRADEM_SENTRY_SALT', '').strip()
    if env_salt and len(env_salt) >= 16:
        return env_salt

    # Try the per-install salt from local_settings. This is the
    # production happy path. Both the read and the generate-then-write
    # are wrapped in defensive try/except so a corrupt local_settings
    # file cannot DoS Sentry initialisation — we just return None and
    # the caller skips set_user.
    try:
        from utils import local_settings
        existing = local_settings.get(_SENTRY_SALT_LOCAL_SETTING_KEY)
        if isinstance(existing, str) and len(existing) >= 16:
            return existing

        # Generate a fresh per-install salt and persist it. 256 bits
        # of entropy makes dictionary recovery infeasible.
        import secrets
        new_salt = secrets.token_hex(32)
        try:
            local_settings.set(_SENTRY_SALT_LOCAL_SETTING_KEY, new_salt)
        except Exception as write_exc:
            # If we cannot persist, return None instead of returning
            # the unstable salt — a salt that changes every launch
            # makes user.id values non-correlatable across runs and
            # is no better than skipping set_user entirely. Better
            # to skip explicitly so support sees no user.id rather
            # than a misleading per-launch random one.
            logger.warning(
                'sentry_setup: could not persist per-install salt '
                '(%s) — set_user will be skipped to preserve the '
                'F-008 invariant.', write_exc,
            )
            return None
        return new_salt
    except Exception as read_exc:
        logger.warning(
            'sentry_setup: could not access local_settings for '
            'sentry_user_salt (%s) — set_user will be skipped.',
            read_exc,
        )
        return None


def _hash_user(raw: str) -> str | None:
    """Deterministic per-install hash for user correlation.

    Returns the 16-hex-char digest when a per-install salt is
    available; returns ``None`` (NOT the legacy public-salt fallback)
    when no salt can be resolved. Callers MUST treat None as "skip
    set_user" — see F-008 audit note in :func:`_resolve_user_salt`.
    """
    salt = _resolve_user_salt()
    if salt is None:
        return None
    return hashlib.sha256(f"{salt}:{raw}".encode('utf-8')).hexdigest()[:16]


def initialize(*, dsn: str, release: str, environment: str,
               user_identifier: str | None = None) -> None:
    """Wire Sentry. Safe no-op when ``dsn`` is empty.

    Args:
        dsn:           Sentry DSN (from app_config.json).
        release:       APP_VERSION.
        environment:   "production" or "development".
        user_identifier: raw username to hash for correlation.
    """
    global _enabled, _release
    if not dsn:
        logger.info('sentry_setup: DSN empty — error reporting disabled')
        return

    try:
        import sentry_sdk
        from sentry_sdk.integrations.logging import LoggingIntegration
    except ImportError:
        logger.warning('sentry_setup: sentry-sdk not installed — skipping')
        return

    logging_integration = LoggingIntegration(
        level=logging.INFO,        # breadcrumbs from INFO+
        event_level=logging.ERROR, # events from ERROR+
    )

    # Batch 05 / Snake.md 7.14: ``include_local_variables=False`` stops
    # the SDK from capturing stack-frame locals. Without this a crash
    # inside e.g. ``import_writer._write_new_batch`` would ship every
    # local dict (``row`` = full case fields including mark_text,
    # owner_name) to Sentry — bypassing the ``_SENSITIVE_KEYS`` scrub
    # which only sees top-level ``extra``. Combined with the
    # exception-message scrub and the defensive ``_scrub_event``
    # wrapper, this closes the known PII leak paths for Sentry.
    _init_kwargs: dict[str, Any] = dict(
        dsn=dsn,
        release=release,
        environment=environment,
        integrations=[logging_integration],
        traces_sample_rate=0.1,
        send_default_pii=False,    # never send PII
        before_send=_scrub_event,
        max_breadcrumbs=30,
    )
    # ``include_local_variables`` was added in sentry-sdk 1.13; guard
    # against older versions present in legacy environments.
    try:
        sentry_sdk.init(**_init_kwargs, include_local_variables=False)
    except TypeError:
        sentry_sdk.init(**_init_kwargs)
        logger.warning(
            'sentry_setup: installed sentry-sdk does not support '
            'include_local_variables — frame-local scrubbing in '
            '_scrub_event is the only defence.'
        )

    if user_identifier:
        # F-008 (audit fix): _hash_user returns None when no per-install
        # salt is available. In that state we MUST NOT call set_user at
        # all — the pre-fix behaviour fell back to a public-literal salt
        # that produced dictionary-recoverable digests correlatable
        # across every install. Skipping set_user costs us per-user
        # crash correlation in support tickets (operator can still
        # cross-reference by timestamp + machine + release) but
        # preserves the privacy contract the module's docstring
        # advertises.
        _user_id = _hash_user(user_identifier)
        if _user_id:
            sentry_sdk.set_user({'id': _user_id})
        else:
            logger.info(
                'sentry_setup: per-install user-salt unavailable; '
                'omitting set_user() rather than emitting a weakly '
                'pseudonymised id (F-008).',
            )

    _enabled = True
    _release = release
    logger.info('sentry_setup: initialized release=%s env=%s',
                release, environment)


def is_enabled() -> bool:
    return _enabled


def capture_exception(exc: BaseException, **context: Any) -> None:
    """Report a caught exception without re-raising.

    Use when an error is recoverable but worth knowing about.
    """
    if not _enabled:
        return
    try:
        import sentry_sdk
        with sentry_sdk.push_scope() as scope:
            for k, v in context.items():
                scope.set_extra(k, v)
            sentry_sdk.capture_exception(exc)
    except Exception as scope_exc:  # pragma: no cover — Sentry shouldn't crash us
        logger.warning('sentry_setup.capture_exception failed: %s', scope_exc)
