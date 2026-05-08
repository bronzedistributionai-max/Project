"""2026-04-24 — regression tests for AUDIT finding F-019.

F-019: the record form still hard-coded two named attachment pickers —
``receipts_certificates`` and ``ip_office_extract`` — for physical
columns that v24's canonical reset removed. When a user picks a file
in either picker and saves, the file is copied to disk but the
follow-up ``cases_db.update_case`` rejects the write because those
field names are no longer in the allowlist. Result: an orphan file on
disk and a "Save Completed With Warnings" dialog.

The fix removed both pickers from the canonical UI (user already
approved Option A reducing column_meta to the canonical 5). These
tests pin the fix:

1) Static guard — the form MUST NOT instantiate a picker for either
   legacy field. If a future refactor re-introduces them, the test
   catches it before the user does.

2) Service-layer guard — ``case_service.create_case`` with a FileSpec
   targeting either legacy field still returns a warning rather than
   silently committing the row; the test documents the invariant that
   any caller trying to write those fields is explicitly rejected by
   the data-layer allowlist. This also pins the post-v24 canonical
   allowlist shape.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


# ── Static guard: record_form source must not hard-code the pickers ──

def test_record_form_source_has_no_runtime_reference_to_legacy_attachment_fields():
    """F-019 regression — the source file must not re-introduce the
    legacy picker wiring for columns the canonical schema does not
    support. We parse the AST so documentation comments / docstrings
    that *mention* the removed fields (e.g. "F-019: removed ...") do
    not trigger false positives; only runtime string literals do.

    The audit flagged two specific field-name strings. If either
    appears as a runtime constant in record_form.py (dict key, function
    arg, assignment value, ...), the picker path has been re-introduced
    without also restoring the underlying columns/metadata — the exact
    F-019 failure mode.
    """
    import ast

    src_path = (
        Path(__file__).resolve().parents[1]
        / 'ui' / 'redesign' / 'record_form.py'
    )
    tree = ast.parse(src_path.read_text(encoding='utf-8'), filename=str(src_path))

    # Collect string nodes whose parent is NOT a module/class/function
    # docstring (those are the only string literals that do NOT
    # represent runtime values). ast.walk returns every node; we tag
    # docstring nodes upfront and exclude them from the runtime-literal
    # set.
    docstring_nodes: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.ClassDef,
                             ast.FunctionDef, ast.AsyncFunctionDef)):
            if (node.body
                    and isinstance(node.body[0], ast.Expr)
                    and isinstance(node.body[0].value, ast.Constant)
                    and isinstance(node.body[0].value.value, str)):
                docstring_nodes.add(id(node.body[0].value))

    offenders: list[str] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Constant):
            continue
        if not isinstance(node.value, str):
            continue
        if id(node) in docstring_nodes:
            continue
        for legacy in ('receipts_certificates', 'ip_office_extract'):
            if legacy == node.value:
                offenders.append(f'line {node.lineno}: "{legacy}"')

    assert not offenders, (
        'record_form.py contains runtime references to removed columns '
        '(F-019 regression):\n  ' + '\n  '.join(offenders) +
        '\nThe v24 canonical reset dropped these columns; restoring '
        'the picker requires also restoring schema + metadata + '
        'allowlist in the same change.'
    )


# ── Behaviour guard: post-v24 allowlist rejects the legacy fields ────

@pytest.fixture
def fresh_db():
    """Fresh, fully-migrated DB for each test — isolates state."""
    from modules import database
    tmp = Path(tempfile.mkdtemp()) / 'f019_attach.db'
    database.initialize(db_path=tmp)
    yield database
    try:
        database.close_all()
    except Exception:
        pass


def test_canonical_allowlist_excludes_legacy_attachment_fields(fresh_db):
    """The canonical allowlist must NOT include the legacy attachment
    fields. If it does, the record form could secretly still persist
    them — which would silently re-enable the broken picker path.
    """
    from modules import column_meta_db

    allowed = column_meta_db.get_allowed_fields()
    assert 'receipts_certificates' not in allowed, (
        f'Legacy column receipts_certificates is back in the '
        f'allowlist: {sorted(allowed)}. Restoring it silently '
        f'should not happen — F-019 expects the picker AND the '
        f'allowlist to change together.'
    )
    assert 'ip_office_extract' not in allowed, (
        f'Legacy column ip_office_extract is back in the '
        f'allowlist: {sorted(allowed)}'
    )


def test_case_service_rejects_filespec_for_legacy_field(fresh_db):
    """End-to-end guard: if ANY caller (UI, RPC, test) constructs a
    FileSpec targeting a legacy attachment field, the service-layer
    must surface a warning and NOT silently commit. This locks in the
    behaviour that rebroke F-019 if the UI ever re-introduces a picker
    without also restoring the schema/metadata.
    """
    from modules import case_service
    from modules.case_service import FileSpec

    # Source file that WOULD be copied if the write succeeded.
    src_dir = Path(tempfile.mkdtemp())
    src = src_dir / 'fake_receipt.pdf'
    src.write_bytes(b'%PDF-1.0 test')

    result = case_service.create_case(
        fields={
            'mark_text': 'F019-TEST',
            'app_no': 'APP-F019',
            'country': 'UAE',
            'exp_date': None,
            'exp_date_is_na': 1,
        },
        file_specs=[
            FileSpec(
                field_name='receipts_certificates',
                src_path=str(src),
                kind='attachment',
                subfolder='receipts_certificates',
            ),
        ],
    )

    # The case row itself is still inserted (insert_case does not
    # know about file specs), but the attachment write MUST have been
    # rejected with a visible warning.
    assert result.case_id > 0
    assert any(
        'Disallowed fields' in w and 'receipts_certificates' in w
        for w in result.file_warnings
    ), (
        f'Expected a "Disallowed fields" warning naming '
        f'receipts_certificates. Got: {result.file_warnings}'
    )
