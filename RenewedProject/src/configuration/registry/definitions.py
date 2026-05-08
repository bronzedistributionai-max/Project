"""First-impl ``SettingDefinition`` entries.

Per Configuration Blueprint §5.10:
- §5.10.1: DatePolicy entries (5 keys).
- §5.10.2: ReadinessGateConfig entries (3 keys).
- Plus: per-role required settings (database.* / server.* / client.*) and
  secret keys (auth.bearer_token / database.password / pairing.invite_token /
  logging.sentry_user_salt).

Adding a setting = single Registry entry per Blueprint §5.3.
"""

from __future__ import annotations

from configuration.registry.ownership import Ownership
from configuration.registry.setting_definition import (
    AuditPolicy,
    SettingDefinition,
    UiVisibility,
)
from configuration.registry.settings_registry import (
    SettingsDefinitionRegistry,
    register_definitions,
)
from configuration.registry.validators import (
    is_canonical_excel_epoch,
    is_int_in_range,
    is_known_format_identifier,
    is_non_empty_string,
    is_positive_int_long_seconds,
    is_positive_int_starting_seconds,
    is_tuple_of_non_empty_strings,
    is_well_formed_month_locale_tuple,
    rejects_raw_regex_metacharacters,
    rejects_secrets_and_credentials,
)

# ---------------------------------------------------------------------- #
# §5.10.1 DatePolicy entries (Batch 7 / Batch 6 follow-up — RCG-004 / F-018)
# ---------------------------------------------------------------------- #

DATE_FORMAT_PRIORITY_DEFAULT: tuple[str, ...] = (
    'DD/MM/YYYY',
    'DD-MM-YYYY',
    'YYYY-MM-DD',
    'DD MMM YYYY',
    'DD MMMM YYYY',
    'EXCEL_SERIAL',
)

DATE_INPUT_PREFIXES_DEFAULT: tuple[str, ...] = (
    'Due:',
    'NEW DEADLINE:',
    'Renewal Date:',
)

# locale_months default — placeholder (Phase 5 BL ships full English + Arabic
# month tuples per BL Blueprint §8.7). For Phase 2, register a minimal
# placeholder; BL Phase 5 registers the canonical default at its bootstrap.
DATE_LOCALE_MONTHS_DEFAULT: tuple[object, ...] = ()  # populated by BL Phase 5


_DATE_FORMAT_PRIORITY = SettingDefinition(
    key='date.format_priority',
    type=tuple,
    default=DATE_FORMAT_PRIORITY_DEFAULT,
    ownership=Ownership.SHARED,
    description=(
        'Ordered date-format priority for DD/MM-vs-MM/DD disambiguation. Per BL Blueprint §8.5.'
    ),
    validators=(is_known_format_identifier,),
    requires_restart=False,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
)

_DATE_EXCEL_EPOCH_BASE = SettingDefinition(
    key='date.excel_epoch_base',
    type=str,
    default='1899-12-30',
    ownership=Ownership.SHARED,
    description=(
        'Canonical Excel serial epoch base. Editing forbidden in first '
        'implementation per BL Blueprint §8.8 / RCG-005 / F-019.'
    ),
    validators=(is_canonical_excel_epoch,),
    range=frozenset({'1899-12-30'}),
    requires_restart=False,
    is_secret=False,
    ui_visibility=UiVisibility.READONLY,
    audit_policy=AuditPolicy.AUDIT,
)

_DATE_LOCALE_MONTHS = SettingDefinition(
    key='date.locale_months',
    type=tuple,
    default=DATE_LOCALE_MONTHS_DEFAULT,
    ownership=Ownership.SHARED,
    description=(
        'Locale-aware month name tuples consumed by BL date parser. Add a '
        'language by extending the tuple. Default populated by BL Phase 5.'
    ),
    validators=(is_well_formed_month_locale_tuple,),
    requires_restart=False,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
)

_DATE_TWO_DIGIT_YEAR_CUTOFF = SettingDefinition(
    key='date.two_digit_year_cutoff',
    type=int,
    default=2069,
    ownership=Ownership.SHARED,
    description=(
        'Two-digit year interpretation cutoff. 00..N → 20xx; '
        '(N+1)..99 → 19xx. Per BL Blueprint §8.9.'
    ),
    range=(1970, 2099),
    validators=(is_int_in_range(1970, 2099),),
    requires_restart=False,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
)

_DATE_INPUT_PREFIXES = SettingDefinition(
    key='date.input_prefixes',
    type=tuple,
    default=DATE_INPUT_PREFIXES_DEFAULT,
    ownership=Ownership.SHARED,
    description=(
        'Accepted incoming-deadline-text prefixes stripped before format '
        'parsing. Case-insensitive matching is BL parser behavior; '
        'configured values are data only. Trailing colon IS part of the '
        'prefix string. Arabic equivalents added by extending the tuple — '
        'does NOT require parser code change.'
    ),
    validators=(
        is_tuple_of_non_empty_strings,
        rejects_secrets_and_credentials,
        rejects_raw_regex_metacharacters,
    ),
    requires_restart=False,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
)

DATE_POLICY_DEFINITIONS: tuple[SettingDefinition, ...] = (
    _DATE_FORMAT_PRIORITY,
    _DATE_EXCEL_EPOCH_BASE,
    _DATE_LOCALE_MONTHS,
    _DATE_TWO_DIGIT_YEAR_CUTOFF,
    _DATE_INPUT_PREFIXES,
)


# ---------------------------------------------------------------------- #
# §5.10.2 ReadinessGateConfig entries (Batch 7 / Batch 3 follow-up)
# ---------------------------------------------------------------------- #

_READINESS_RETRY_AFTER_STARTING = SettingDefinition(
    key='readiness.retry_after_starting_seconds',
    type=int,
    default=5,
    ownership=Ownership.SHARED,
    description=(
        'Retry-After header value (seconds) for 503 SERVER_STARTING '
        'responses during startup phase progression. Zero FORBIDDEN.'
    ),
    range=(1, 300),
    validators=(is_positive_int_starting_seconds,),
    requires_restart=False,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
)

_READINESS_RETRY_AFTER_STOPPING = SettingDefinition(
    key='readiness.retry_after_stopping_seconds',
    type=int,
    default=30,
    ownership=Ownership.SHARED,
    description=(
        'Retry-After header value (seconds) for 503 SERVER_STOPPING '
        'responses during shutdown phase. Higher than starting since '
        'shutdown is terminal for this process.'
    ),
    range=(1, 600),
    validators=(is_positive_int_long_seconds,),
    requires_restart=False,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
)

_READINESS_RETRY_AFTER_NOT_READY = SettingDefinition(
    key='readiness.retry_after_not_ready_seconds',
    type=int,
    default=30,
    ownership=Ownership.SHARED,
    description=(
        'Retry-After header value (seconds) for 503 SERVER_NOT_READY '
        'responses (init_error / unrecoverable initialization failure — '
        'R6-13 / F-044 preserved).'
    ),
    range=(1, 600),
    validators=(is_positive_int_long_seconds,),
    requires_restart=False,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
)

READINESS_DEFINITIONS: tuple[SettingDefinition, ...] = (
    _READINESS_RETRY_AFTER_STARTING,
    _READINESS_RETRY_AFTER_STOPPING,
    _READINESS_RETRY_AFTER_NOT_READY,
)


# ---------------------------------------------------------------------- #
# Per-role required settings (Blueprint §9.2 / §9.3 / §9.4 + §6.1 LOCAL)
# ---------------------------------------------------------------------- #

_DATABASE_HOST = SettingDefinition(
    key='database.host',
    type=str,
    default='localhost',
    ownership=Ownership.LOCAL,
    description='Database host (PostgreSQL).',
    validators=(is_non_empty_string,),
    requires_restart=True,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
    required_for_roles=('standalone', 'server', 'client'),
)

_DATABASE_PORT = SettingDefinition(
    key='database.port',
    type=int,
    default=5432,
    ownership=Ownership.LOCAL,
    description='Database port (PostgreSQL).',
    range=(1, 65535),
    validators=(is_int_in_range(1, 65535),),
    requires_restart=True,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
    required_for_roles=('standalone', 'server', 'client'),
)

_DATABASE_DATABASE = SettingDefinition(
    key='database.database',
    type=str,
    default='trademark_monitor',
    ownership=Ownership.LOCAL,
    description='Database name.',
    validators=(is_non_empty_string,),
    requires_restart=True,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
    required_for_roles=('standalone', 'server', 'client'),
)

_DATABASE_USER = SettingDefinition(
    key='database.user',
    type=str,
    default='postgres',
    ownership=Ownership.LOCAL,
    description='Database user.',
    validators=(is_non_empty_string,),
    requires_restart=True,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
    required_for_roles=('standalone', 'server', 'client'),
)

_SERVER_BIND_HOST = SettingDefinition(
    key='server.bind_host',
    type=str,
    default='127.0.0.1',
    ownership=Ownership.LOCAL,
    description='Server bind host (server role only).',
    validators=(is_non_empty_string,),
    requires_restart=True,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
    required_for_roles=('server',),
)

_SERVER_BIND_PORT = SettingDefinition(
    key='server.bind_port',
    type=int,
    default=8765,
    ownership=Ownership.LOCAL,
    description='Server bind port (server role only).',
    range=(1, 65535),
    validators=(is_int_in_range(1, 65535),),
    requires_restart=True,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
    required_for_roles=('server',),
)

_CLIENT_SERVER_URL = SettingDefinition(
    key='client.server_url',
    type=str,
    default='',
    ownership=Ownership.LOCAL,
    description='Server URL for client mode (e.g. ``https://server.local:8765``).',
    validators=(is_non_empty_string,),
    requires_restart=True,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
    required_for_roles=('client',),
)

_CLIENT_FINGERPRINT = SettingDefinition(
    key='client.fingerprint',
    type=str,
    default='',
    ownership=Ownership.LOCAL,
    description='TLS certificate fingerprint for client pinning (e.g. ``sha256:abc...``).',
    validators=(is_non_empty_string,),
    requires_restart=True,
    is_secret=False,
    ui_visibility=UiVisibility.EDITABLE,
    audit_policy=AuditPolicy.AUDIT,
    required_for_roles=('client',),
)

ROLE_REQUIRED_DEFINITIONS: tuple[SettingDefinition, ...] = (
    _DATABASE_HOST,
    _DATABASE_PORT,
    _DATABASE_DATABASE,
    _DATABASE_USER,
    _SERVER_BIND_HOST,
    _SERVER_BIND_PORT,
    _CLIENT_SERVER_URL,
    _CLIENT_FINGERPRINT,
)


# ---------------------------------------------------------------------- #
# Secret keys (Blueprint §7.1 + §7.2 + §13)
# ---------------------------------------------------------------------- #

_AUTH_BEARER_TOKEN = SettingDefinition(
    key='auth.bearer_token',
    type=str,  # SecretStr at the typed-config layer; raw str at the registry layer
    default=None,
    ownership=Ownership.SECRET,
    description='Bearer token for RPC authentication (server + client roles).',
    requires_restart=True,
    is_secret=True,
    ui_visibility=UiVisibility.HIDDEN,
    audit_policy=AuditPolicy.AUDIT_MASKED,
    required_for_roles=('server', 'client'),
    is_required_for_role=True,  # plaintext PROHIBITED
)

_DATABASE_PASSWORD = SettingDefinition(
    key='database.password',
    type=str,  # SecretStr at typed layer; raw str at registry
    default=None,
    ownership=Ownership.SECRET,
    description='Database password (PostgreSQL).',
    requires_restart=True,
    is_secret=True,
    ui_visibility=UiVisibility.HIDDEN,
    audit_policy=AuditPolicy.AUDIT_MASKED,
    required_for_roles=('standalone', 'server', 'client'),
    is_required_for_role=True,  # plaintext PROHIBITED
)

_PAIRING_INVITE_TOKEN = SettingDefinition(
    key='pairing.invite_token',
    type=str,
    default=None,
    ownership=Ownership.SECRET,
    description='Pairing invite token (transient, server role only).',
    requires_restart=False,
    is_secret=True,
    ui_visibility=UiVisibility.HIDDEN,
    audit_policy=AuditPolicy.AUDIT_MASKED,
    required_for_roles=(),  # transient — generated on demand
    is_required_for_role=False,
)

_LOGGING_SENTRY_USER_SALT = SettingDefinition(
    key='logging.sentry_user_salt',
    type=str,
    default=None,
    ownership=Ownership.SECRET,
    description=(
        'Per-install salt for Sentry user identifier hashing (CFG-SEC-01 '
        'renamed from legacy F-008 per Batch 13 / F-026).'
    ),
    requires_restart=False,
    is_secret=True,
    ui_visibility=UiVisibility.HIDDEN,
    audit_policy=AuditPolicy.AUDIT_MASKED,
    required_for_roles=(),  # always optional per Manifest §4.4
    is_required_for_role=False,
)

SECRET_DEFINITIONS: tuple[SettingDefinition, ...] = (
    _AUTH_BEARER_TOKEN,
    _DATABASE_PASSWORD,
    _PAIRING_INVITE_TOKEN,
    _LOGGING_SENTRY_USER_SALT,
)


# ---------------------------------------------------------------------- #
# Convenience: all default definitions
# ---------------------------------------------------------------------- #

DEFAULT_DEFINITIONS: tuple[SettingDefinition, ...] = (
    *DATE_POLICY_DEFINITIONS,
    *READINESS_DEFINITIONS,
    *ROLE_REQUIRED_DEFINITIONS,
    *SECRET_DEFINITIONS,
)


def build_default_registry() -> SettingsDefinitionRegistry:
    """Build a fresh ``SettingsDefinitionRegistry`` populated with the
    first-impl entries.

    Used by ``get_default_settings_registry()`` for the lazy singleton; tests
    may call directly for isolation.
    """
    registry = SettingsDefinitionRegistry()
    register_definitions(registry, DEFAULT_DEFINITIONS)
    return registry
