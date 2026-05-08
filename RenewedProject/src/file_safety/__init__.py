"""Shared Foundation / File Safety primitive package skeleton.

Phase 0 placeholder. Implementation timing TBD (consumed by Services + Configuration + Database).

Source-of-Truth:
- `layers/00_FUTURE_OWNERSHIP_MANIFEST.md §4.6` — File Safety = Shared Foundation Horizontal.
- `layers/00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md §5.2` line 641:
  "File Safety IS an approved Shared Foundation Horizontal contract per Manifest §4.6
   ... narrowly scoped to path/name validation only ... distinct Shared Foundation
   contract package, NOT a sub-package of `shared_primitives/`."

Scope (path/name validation only — NOT atomic file ops):
- Filename sanitization (PATH-01).
- Path containment (M6).
- Reserved names rejection.
- Traversal / ADS / control chars protection.

NOT in scope:
- Atomic write / copy / move (owned by Services / Database / Configuration).
- SMB retry (owned by Reliability primitive).
- Upload staging orchestration (owned by Services & Jobs).

Implementation Phase: TBD (placeholder package per implicit inference II-PH0-04).
"""
