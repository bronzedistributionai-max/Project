# G18 — pandas (Optional)

## القَرار

**لا تَضَع pandas في baseline ابتدائياً.**

| العنصر | القيمة |
|---------|--------|
| الحالة | Optional — حسب الحاجَة |
| Pin (إذا اعتُمِد لاحِقاً) | `pandas = ">=2.2.3,<3.0"` |
| Trigger للإِضافَة | parser_service يَحتاج DataFrame inference |

## المصدر

المستخدم — رسالة 2026-05-07.

## التبرير الفني

- Services blueprint line 289 يَسمَح بـ pandas في `parser_service` ONLY.
- pandas dependency size كبيرة (~50MB compressed، ~150MB installed).
- openpyxl وحده يَكفي للـ basic Excel parsing.
- pandas 2.2.3+ يَدعَم Python 3.13.

## التَوصية النهائية

- ابدأ بـ **openpyxl only**.
- إن احتاج Phase 6 (Services & Jobs) إلى:
  - Type inference متقدم على Excel cells.
  - Multi-sheet Excel handling.
  - Data manipulation pipelines.
  - DataFrame-based validation.
- وقتها → أَضِف baseline file جَديد لـ pandas + توثيق finding.

## Use Cases بَديلة (بدون pandas)

- Type inference manual في `openpyxl data_only=True`.
- Single-sheet parsing عبر `ws.iter_rows()`.
- Validation عبر Pydantic models بَدَلاً من DataFrames.

## ما هو ممنوع (إذا أُضيفَت pandas لاحِقاً)

- ❌ pandas خارج `parser_service.py` (Services Blueprint line 289).
- ❌ `pandas.DataFrame` في BL / Database / Communication / UI.
- ❌ Pandas ↔ SQL direct (e.g., `pd.read_sql`) — must go through Repository.

---

> **التاريخ**: 2026-05-07.
> **الحالة**: Optional — مُؤَجَّل (يُضاف بـ new_finding).
