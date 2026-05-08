# 15 — Repository: column_meta_db.py

> **النطاق**: إدارة metadata الأعمدة الديناميكية لكل workspace (scope).
> **الملف**: `modules/column_meta_db.py` — 1,155 سطر.
> **الـ table**: `column_meta` (scope-aware من v17).

---

## 1. ما يَفعَل

`column_meta` هو **single source of truth** لـ:
- ما الأعمدة الظاهرة في كل workspace tab.
- أسماؤها للـ display.
- أنواعها (text، date، number).
- روابطها بـ essential roles (trademark_name، deadline، إلخ).
- ترتيب العرض.
- الـ visibility.

---

## 2. Schema (v17)

```sql
CREATE TABLE column_meta (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    scope         TEXT NOT NULL DEFAULT 'trademarks',
    column_name   TEXT NOT NULL,
    display_name  TEXT NOT NULL,
    column_type   TEXT DEFAULT 'text',
    essential_role TEXT,
    sort_order    INTEGER DEFAULT 999,
    is_visible    INTEGER DEFAULT 1,
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(scope, column_name)
)

-- Partial unique index — one role per scope
CREATE UNIQUE INDEX idx_column_meta_role
ON column_meta(scope, essential_role)
WHERE essential_role IS NOT NULL
```

---

## 3. Essential Roles

```python
ESSENTIAL_ROLES = frozenset({
    'trademark_name', 'deadline', 'status', 'app_no', 'country',
})
```

كل role يَربط column ديناميكي بـ system feature:
- `trademark_name`: required field، duplicate detection، FTS search.
- `deadline`: notification system، deadline classification.
- `status`: status filtering، monitoring (دائماً `status_id`).
- `app_no`: duplicate detection.
- `country`: duplicate detection، filtering.

---

## 4. ESSENTIAL_ROLE_DEFAULTS (line 112)

```python
ESSENTIAL_ROLE_DEFAULTS: dict[str, str] = {
    'trademark_name': 'mark_text',
    'deadline': 'exp_date',
    'app_no': 'app_no',
    'country': 'country',
}
```

> **سياسة المشروع**: كل module يَحتاج essential role column **يَجب** أن يَستخدم هذه defaults — لا تَضع defaults محلية.

---

## 5. SYSTEM_COLUMNS (line 65)

```python
SYSTEM_COLUMNS = frozenset({
    'id', 'version', 'notified_today', 'last_notified',
    'exp_date_is_na', 'created_at', 'status_id',
    'scope',  # v16: workspace partition column
})
```

هذه أعمدة DB-managed — لا تَظهر في `column_meta` ولا تَكون user-editable.

---

## 6. Validation (M-7)

### 6.1 `_COL_NAME_PATTERN`

```python
_COL_NAME_PATTERN = re.compile(r'^[a-zA-Z_][a-zA-Z0-9_]*$')
```

أحرف، أرقام، underscores فقط. لا spaces، dashes، unicode.

### 6.2 `_SQL_RESERVED_WORDS`

130+ كلمة محجوزة (SELECT، WHERE، JOIN، إلخ). يُرفَض استخدامها كـ column name حتى لو quoted، لأنها تُسبّب confusing errors في user queries، تكسر FTS5 external content، إلخ.

### 6.3 `sanitize_column_name`

من `utils/column_names.py` — يُحوّل user input إلى valid column name (lowercase، underscores).

---

## 7. الـ Cache (Per-Scope)

```python
_cache_lock = threading.Lock()
_cached_columns: dict[str, list[dict]] = {}      # scope → columns
_cached_essential: dict[str, dict[str, str]] = {} # scope → {role: column_name}
_cache_generation: int = 0  # increments on invalidation
```

### 7.1 v17: per-scope caches
كل scope يُعالَج مستقلاً. Switch بين tabs لا يَستوجب round trip للـ DB لو الـ cache hot.

### 7.2 `_cache_generation`
counter للـ stale-detection في external consumers.

### 7.3 Invalidation
`_invalidate_cache(scope=None)`:
- لو `scope=None` → امسح كل الـ caches.
- لو `scope='trademarks'` → امسح هذا فقط.
- يَزيد `_cache_generation`.
- يُستَدعى تحت write_lock.

---

## 8. الـ APIs الرئيسية

```python
# Read
get_all(scope=None) -> list[dict]
get_essential_mapping(scope=None) -> dict[str, str]  # {role: column_name}
get_allowed_fields(scope=None) -> frozenset
get_column_for_role_safe(role, scope=None) -> str

# Write (each takes write_lock)
add_column(column_name, display_name, column_type='text', sort_order=999, scope=None) -> int
update_column(column_name, **fields, scope=None) -> bool
delete_column(column_name, scope=None) -> bool
set_essential_role(column_name, role, scope=None) -> None
clear_essential_role(role, scope=None) -> None
set_visibility(column_name, is_visible, scope=None) -> None
set_sort_order(column_name, sort_order, scope=None) -> None

# Lifecycle
ensure_default_columns_for_scope(scope) -> None
```

---

## 9. الـ ALTER TABLE side effect

عند `add_column(column_name, column_type, ...)`:
1. INSERT في `column_meta`.
2. **`ALTER TABLE cases ADD COLUMN <column_name> <type>`** — تَعديل schema الفعلي!

### 9.1 الـ implications

- الـ column الجديد يُضاف فعلاً إلى `cases` table.
- الـ migration logic لا تَعرَف عنه (CURRENT_SCHEMA_VERSION لا يَزيد).
- الـ rebuild ops (FTS، unique index) قد تَحتاج إعادة تشغيل.

### 9.2 الـ rebuilds التلقائية

عند `set_essential_role`:
- يُنادي `database.rebuild_dynamic_indexes()`.
- يُحَدِّث `idx_cases_unique`، FTS triggers، `idx_exp_date`، `idx_cases_status_deadline`.

---

## 10. الـ Scope-aware Lookups

كل دالة تَأخذ `scope: str | None = None`. لو `None`:
- يَستخدم `app_state.get_active_scope()`.
- لو فشل → `DEFAULT_SCOPE = 'trademarks'`.

> **الـ trade-off**: convenience (لا تَحتاج scope في كل call) مقابل clarity (الـ active_scope dependency).

---

## 11. ملاحظات على التصميم

### 11.1 column_meta = "schema as data"
بدلاً من schema fixed، الـ schema metadata هي data. user يُضيف/يحذف/يُعيد تسمية columns بدون code change.

### 11.2 تكلفة هذا
- الـ `ALTER TABLE` على `cases` يُمكنه أن يَكون costly على DBs كبيرة.
- الـ rebuilds (unique، FTS، composite) كل مرة.
- الـ validation معقَّدة.
- `_safe_col` mandatory في كل query interpolation.

### 11.3 Per-scope = خاصية قوية
نفس الـ physical column يُمكن أن يَظهر بـ display names مختلفة في workspaces مختلفة. مرونة عالية.

### 11.4 SQL reserved words check = M-7
استباق الـ confusing errors قبل أن يَحدُث.

---

## 12. الاعتمادات

- `modules.database.get_connection`.
- `utils.column_names.sanitize_column_name`.
- `utils.app_state.get_active_scope` (lazy).
- `utils.write_lock` (lazy in writes).
- `database.rebuild_dynamic_indexes` (lazy when role changes).

---

## 13. الخلاصة

- 1,155 سطر — ثاني أكبر repository.
- single source of truth لـ dynamic columns.
- v17: scope-aware (per-workspace independent).
- ALTER TABLE side effect عند add_column.
- 5 essential roles: trademark_name، deadline، status، app_no، country.
- Per-scope caches مع generation counter.
- SQL reserved words check (M-7).
- Centralized ESSENTIAL_ROLE_DEFAULTS — كل module يَستخدمها.
- الـ writes تُحَفّز rebuild_dynamic_indexes للحفاظ على consistency.
