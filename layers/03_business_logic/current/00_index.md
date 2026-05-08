# 00 — فهرس تقارير طبقة Business Logic (الوضع الحالي)

> **حالة هذا المجلد**: توثيق طبقة Business Logic كما هي مكتوبة الآن في المشروع.
> **المصدر الأول**: الكود الحالي (`modules/logic.py` + `utils/deadline_status.py` + `utils/date_utils.py` + `utils/colors.py`).
> **المنهج**: تركيز على السلوك والقواعد والضمانات — لا شرح الكود حرفياً.
> **القاعدة**: لا تخمين، لا افتراضات، لا future design.

---

## 1. نطاق الدراسة (Scope)

### 1.1 الملفات المؤكدة في الطبقة

| الملف | الأسطر | الدور المختصر |
|------|--------|----------------|
| `modules/logic.py` | 1,029 | "heart" — تَحديد cases المُسْتَحَقَّة + تسليم queue + threshold cache + dead-letter |
| `utils/deadline_status.py` | 139 | pure function `classify` + `DeadlineStatus` enum |
| `utils/date_utils.py` | 811 | parsing تواريخ defensive + UTC/local conventions + julianday |
| `utils/colors.py` | 194 | per-status color cache للـ table rendering (cosmetic-but-business-adjacent) |

**الإجمالي**: 2,173 سطر.

### 1.2 ملاحظة على المَواقع

- `modules/logic.py` في `modules/` — مَوقع تاريخي.
- `utils/deadline_status.py` و `utils/date_utils.py` و `utils/colors.py` في `utils/` — مَوقع تاريخي. **سلوكياً تَنتمي إلى Business Logic** لأنها تُحَدِّد قواعد العمل (تصنيف، حساب أيام، parsing rules).

### 1.3 ما يخرج عن الطبقة لكنه مرتبط بها

- `utils/circuit_breaker.py` (257 سطر) — حماية cycle من فشل متَتالٍ. ينتمي مفهومياً لـ Communication/Reliability، لكنه يَتَفاعَل مع `logic.run_check_cycle`.
- `cases_db.atomic_reset_notified` — orchestration؛ لكن يُستَدعى من `logic` (cycle lock acquisition).
- thresholds settings (`ALERT_THRESHOLD`، `DANGER_THRESHOLD`، `NOTIFY_EXPIRED`، `REPEAT_NOTIFICATIONS`) في `settings_db` — البيانات، ليست المنطق.

### 1.4 ما تَستهلك Business Logic مباشرة

- `modules/scheduler.py` — يَستدعي `run_check_cycle` على schedule.
- `modules/cases_db._build_enriched_cases` — يَستدعي `classify` لكل row + يَقرأ thresholds من `_get_thresholds`.
- `ui/redesign/main_window.py` — يَستهلك `colors.get_row_color` للـ table tinting.
- `ui/redesign/table_widget.py` — يَستهلك `DeadlineStatus` enum للـ sort order.
- `ui/redesign/record_form.py` — يَستهلك `to_date`، `validate_deadline_value`.
- `modules/import_validator.py` + `modules/import_writer.py` — يَستهلكان `clean_deadline`، `to_date`، `normalize_deadline_field`.
- `cases_db._validate_case_fields` + `_normalize_deadline_fields` — يَستهلكان date_utils.

---

## 2. خريطة التقارير

### القسم أ — الـ Pure Logic + Enum

| التقرير | المحتوى |
|---------|---------|
| [01_overview.md](01_overview.md) | نظرة كلية + هيكل + لماذا هذه الطبقة |
| [02_deadline_classify.md](02_deadline_classify.md) | `classify()` + `DeadlineStatus` enum + check ordering + clamp policy |

### القسم ب — Logic Module (الـ heart)

| التقرير | المحتوى |
|---------|---------|
| [03_check_cycle_orchestration.md](03_check_cycle_orchestration.md) | `run_check_cycle` + `get_cases_to_notify` + `_run_cycle_locked` + `_should_notify` |
| [04_threshold_caching.md](04_threshold_caching.md) | M-01 + L-2 + L-4 + generation snapshot + self-healing |
| [05_dead_letter_management.md](05_dead_letter_management.md) | in-memory + persisted (v22) + LGC-01 + CLI-06 |

### القسم ج — Date Utilities (الـ shared kernel)

| التقرير | المحتوى |
|---------|---------|
| [06_date_parsing.md](06_date_parsing.md) | `to_date`، `clean_deadline`، `days_remaining`، normalization، DD/MM ambiguity |
| [07_time_conventions.md](07_time_conventions.md) | UTC vs local vs julianday — Batch 03 / Snake.md 2.12، 6.2 |

### القسم د — Color Mapping (cosmetic-business-adjacent)

| التقرير | المحتوى |
|---------|---------|
| [08_colors_cache.md](08_colors_cache.md) | per-status colors + Double-Check Locking + SETTINGS_CHANGED subscription |

### القسم هـ — Cross-cutting

| التقرير | المحتوى |
|---------|---------|
| [09_consumers.md](09_consumers.md) | من يَستهلك BL: scheduler، cases_db enrichment، UI، import pipeline |
| [10_boundary_violations.md](10_boundary_violations.md) | logic ← cases_db, settings_db؛ UI ← deadline_status؛ ميزة tradeoffs |

### القسم و — Issues + Summary

| التقرير | المحتوى |
|---------|---------|
| [11_known_issues_active.md](11_known_issues_active.md) | KNOWN LIMITATIONs، tripwires، gaps |
| [12_known_issues_fixed.md](12_known_issues_fixed.md) | bugs تاريخية: F-01 dead-letter، CR-4 clamp، L-2/L-3/L-4، CLI-06/07، LGC-01، HI-1/2/3، إلخ |
| [13_strengths.md](13_strengths.md) | نقاط القوة |
| [14_weaknesses.md](14_weaknesses.md) | نقاط الضعف |
| [15_business_logic_current_preservation_summary.md](15_business_logic_current_preservation_summary.md) | **Preservation Summary + Closure Note** |

---

## 3. ترتيب القراءة المقترح

### للقارئ الذي يريد فهماً كاملاً
01 → 15 بالترتيب.

### للقارئ الذي يبحث عن مشكلة محددة
- **"كيف يُصَنَّف case؟"** → 02.
- **"لماذا dead-letter موجود؟"** → 05 + 12.
- **"كيف يَتَزامَن threshold cache؟"** → 04.
- **"DD/MM vs MM/DD ambiguity؟"** → 06.
- **"UTC أم local؟"** → 07.
- **"ما الـ check cycle flow؟"** → 03.

### للقارئ الذي يَكتب `future/`
**ابدأ بـ 15** (Preservation Summary + Closure).
ثم: 14 (weaknesses) → 13 (strengths) → 10 (boundary violations) → 03-05 (core behaviors) → 02 (pure classify).

---

## 4. اصطلاحات التوثيق

- روابط للكود: `logic.py:457` (clickable).
- أسماء حرفية: `code style` للـ classes/functions/events.
- Markers الموجودة في الكود:
  - `F-NN` / `F-NNN` — Fix marker.
  - `M-NN` / `ME-N` — Module/Memory fix.
  - `CR-N` — Code review marker.
  - `CLI-NN` — Client-related marker.
  - `LGC-NN` — Logic-specific marker.
  - `HI-N` — Hot Improvement marker.
  - `H-N` — Hardening marker.
  - `G-N` — General fix marker.
  - `L-N` — Logic-related fix marker.
  - `Batch NN / Snake.md X.Y` — batched cleanup references.

---

## 5. حالة التقارير

تَم إنشاء تقارير `03_business_logic/current/` من **00 إلى 15**.

**الحالة**: مسودة مكتملة مبدئياً — بانتظار اعتماد المستخدم بعد قراءة `15_business_logic_current_preservation_summary.md` (Closure Note).

> `business_logic/future` خارج النطاق — لا يُبدَأ قبل اعتماد الـ Closure.

---

## 6. ما لا يدخل في هذا المجلد

- **future/**: التصميم المستقبلي للـ BL — في `03_business_logic/future/`.
- **قرارات تقنية مستقبلية**: لا تدخل هنا.
- **refactor proposals**: current يَصف الواقع.

---

## 7. ملاحظة على `_drafts/`

مجلد `_drafts/` يَحتوي مسودات قديمة غير مَعتمدة من تَكرارات سابقة في كتابة هذه الطبقة.

- **لا تُسْتَخْدَم** هذه الملفات كمصدر عند كتابة `future/` إلا إذا ذُكِرَت صَراحة في الفهرس.
- **المصدر المعتمد** هو الملفات 00–15 فقط (المُدْرَجة في §2).
- المُحْتَوى المفيد من المسودات تم دَمجه في الملفات canonical قبل النَقل.
- يُحْتَفَظ بـ `_drafts/` للمَرجعية التاريخية فقط.

---

## 8. الـ Gaps المُتَوَقَّعة (سَتُسَجَّل في 15)

- `circuit_breaker.py` تَتَفاعَل مع scheduler/logic لكنها مَملوكة لـ Communication — لن تُغَطَّى عميقاً هنا.
- بعض helpers في date_utils.py (Arabic numerals، ordinals) مُغَطَّاة نمطياً، لا تفصيلاً.
- `_should_notify` table الـ EXPIRED branch design rationale موَثَّق في الكود (GOOD.md) — يُعاد ذكره في 03.
- `repeat_notifications` mode interactions مع dead-letter غُطّيت لكن edge cases غير مَحسومة.
