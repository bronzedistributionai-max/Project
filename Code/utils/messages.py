"""utils/messages.py
============================================================================
R4-3: tiny per-app message catalog for user-facing errors.

NOT a full i18n framework. Just a dict mapping internal error keys to
Arabic messages so the UI never shows raw English exception strings.

Usage:
    from utils.messages import msg
    raise OptimisticLockError(msg('occ_conflict'))
    show_error(msg('rpc_version_mismatch', client='1.0.0', server='1.0.1'))

The api_client error handler converts known exception types into msg(...)
calls before raising. The English exception class names remain (for logs,
for developer use); only the user-presented message is localized.
"""

from __future__ import annotations

from typing import Any

MESSAGES: dict[str, str] = {
    # ── RPC connectivity ────────────────────────────────────────────────
    'rpc_unreachable': 'الخادم غير متصل. تحقق من اتصال الشبكة وحاول مرة أخرى.',
    'rpc_timeout': 'انتهت مهلة الانتظار. الخادم بطيء أو الشبكة ضعيفة.',
    'rpc_auth_failed': 'فشل التحقق من الهوية. راجع إعدادات الاتصال.',
    'rpc_version_mismatch': (
        'إصدار العميل ({client}) لا يطابق إصدار الخادم ({server}). '
        'يرجى تحديث هذا الجهاز.'
    ),
    'rpc_disabled': 'تم تعطيل الاتصال بالخادم بسبب عدم تطابق الإصدار.',

    # ── Optimistic concurrency / race conditions ───────────────────────
    'occ_conflict': 'تم تعديل هذا السجل من جهاز آخر. يرجى تحديث الصفحة قبل إعادة المحاولة.',
    'occ_conflict_with_actor': (
        'تم تعديل هذا السجل بواسطة {user} في {time}. '
        'يرجى تحديث الصفحة قبل إعادة المحاولة.'
    ),
    'occ_conflict_after_network_error': (
        'انقطع الاتصال أثناء الحفظ. قد تكون المحاولة السابقة قد نجحت بالفعل — '
        'يرجى التحقق قبل المحاولة مجدداً.'
    ),
    'record_deleted': 'تم حذف هذا السجل من جهاز آخر. يرجى إغلاق النافذة.',

    # ── Staging / file share ───────────────────────────────────────────
    'staging_failed': 'فشل تجهيز الملف للرفع. تحقق من صلاحيات الوصول للمجلد المشترك.',
    'staging_permission_denied': 'لا يمكن الكتابة على المجلد المشترك. اتصل بمدير النظام.',

    # ── Import wizard ──────────────────────────────────────────────────
    'import_cancelled': 'تم إلغاء عملية الاستيراد.',
    'import_in_progress': 'عملية استيراد قيد التنفيذ — يرجى المحاولة بعد قليل.',
    'concurrent_import_rejected': (
        'عملية استيراد أخرى قيد التشغيل. يرجى الانتظار حتى تنتهي.'
    ),

    # ── DB lifecycle ───────────────────────────────────────────────────
    'db_initializing': 'يرجى الانتظار — جاري تهيئة قاعدة البيانات.',
    'db_init_failed': 'فشل تهيئة قاعدة البيانات: {reason}',
    'server_not_ready': 'الخادم غير جاهز: {reason}',

    # ── Configuration ──────────────────────────────────────────────────
    'invalid_role': (
        'الدور المحدد في app_config.json غير صالح: {role}. '
        'يجب أن يكون أحد: standalone أو server أو client.'
    ),
    'config_missing_field': 'حقل مطلوب مفقود في app_config.json: {field}',
    'config_malformed': 'ملف الإعدادات app_config.json تالف: {reason}',

    # ── Generic ────────────────────────────────────────────────────────
    'unknown_error': 'حدث خطأ غير متوقع: {message}',
    'save_failed': 'فشل حفظ التغييرات: {reason}',
}


def msg(key: str, **kwargs: Any) -> str:
    """Return a localized message by key, with optional format substitution.

    Falls back to the key itself if not found, so a missing translation
    surfaces as the developer-readable identifier rather than crashing.
    """
    template = MESSAGES.get(key, key)
    if not kwargs:
        return template
    try:
        return template.format(**kwargs)
    except (KeyError, IndexError, ValueError):
        return template


def has_key(key: str) -> bool:
    return key in MESSAGES


def all_keys() -> list[str]:
    return sorted(MESSAGES.keys())
