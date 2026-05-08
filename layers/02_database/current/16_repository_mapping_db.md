# 16 — Repository: mapping_db.py

> **النطاق**: حفظ + استرجاع mapping الأعمدة من Excel إلى cases fields.
> **الملف**: `modules/mapping_db.py` — 102 سطر (الأصغر مطلقاً).
> **الـ table**: `column_mappings (excel_column TEXT PK, app_field TEXT)`.

---

## 1. ما يَفعَل

عند import Excel، user يَرى dropdowns تَربط كل Excel column بـ app field. عند الـ open التالي، الـ dropdowns تَكون مَملوءة تلقائياً من آخر mapping.

---

## 2. الـ APIs

```python
save_mapping(excel_column: str, app_field: str) -> None  # single
save_all(mapping: dict[str, str]) -> None                # batch (clears + inserts)
load_mapping() -> dict[str, str]
clear_mapping() -> None
```

---

## 3. `save_all(mapping)` (line 58)

```python
def save_all(mapping: dict[str, str]) -> None:
    with write_lock:
        conn = get_connection()
        conn.execute('BEGIN IMMEDIATE')
        conn.execute('DELETE FROM column_mappings')  # delete all
        for excel_col, app_field in mapping.items():
            if app_field:  # skip empty
                conn.execute(
                    'INSERT INTO column_mappings (excel_column, app_field) VALUES (?, ?)',
                    (excel_col, app_field)
                )
        conn.commit()
```

### 3.1 الـ "delete all then insert" pattern

السبب: ملف Excel جديد قد يَحوي أعمدة مختلفة تماماً عن الـ previous file. الـ mappings القديمة لا تَنطبق → امسحها.

### 3.2 atomic عبر BEGIN IMMEDIATE

DELETE + INSERTs كلها في transaction واحدة. لو كرَّش في المنتصف → rollback → mappings قديمة محفوظة.

### 3.3 Skip empty values

```python
if app_field:  # not None, not empty string
    conn.execute('INSERT ...')
```

empty mapping = user تَجاهل العمود عمداً → لا حاجة لحفظ.

---

## 4. `save_mapping(excel_column, app_field)` (line 19)

```python
conn.execute(
    'INSERT OR REPLACE INTO column_mappings (excel_column, app_field) VALUES (?, ?)',
    (excel_column, app_field)
)
```

`INSERT OR REPLACE`: لو الـ excel_column موجود، يَستبدل قيمته. مفيد لـ updates incremental.

---

## 5. كل الـ writes تَأخذ write_lock (Batch 04 / Snake.md 2.5)

نفس الـ pattern من repos أخرى. consistency.

---

## 6. ما لا يَفعَله

- لا scope-aware (الـ mapping global لكل المستخدم).
- لا OCC.
- لا event publishing.
- لا cache.

---

## 7. الخلاصة

- 102 سطر — الـ repository الأبسط.
- 1 table، 4 APIs بسيطة.
- يَستخدم `INSERT OR REPLACE` و `BEGIN IMMEDIATE` للـ atomicity.
- write_lock في كل write.
- استخدام: import flow في `ui/redesign/import_window.py`.
- لا تَعقيدات تاريخية موثقة (لا `F-NNN` markers في الكود).
