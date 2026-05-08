# 02 — Layer Layout Policy (Sub-Package Indexing Convention)

> 🚨 **سياسة حاكِمَة على كل phase — لا يُمكِن تَجاهُلها.**
>
> كل layer في `src/` تَلتَزِم بِالنَّمَط نَفسه: ملفّات الكود مُنَظَّمَة في **sub-packages مُسَمَّاة بالمَفهوم**، وليس مَنشورَة flat تحت root الطبقة.

---

## القَرار

كل طبقة تَحت `src/<layer>/` يَجِب أن تَكون مُنَظَّمَة في **sub-packages** (مُجَلَّدات فَرعيَّة) — كل sub-package يُمَثِّل مَفهوماً (concern) واحداً مُتَكامِلاً، حتى لو احتَوى ملفّاً واحِداً فقط.

`src/<layer>/__init__.py` على المُسْتَوى الأَعلى يُعيد تَصدير الـ public API من الـ sub-packages لتَكون قَنَواة واحِدَة لـ consumers خارِج الطبقة (`from <layer> import X` بَدَلاً من `from <layer>.<sub_package>.<module> import X`).

`tests/unit/<layer>/` يَجِب أن **يُطابِق نَفس البِنية** (يُحاكي src). كل sub-package في src له sub-package مُماثِل في tests.

---

## المصدر

- المستخدم — رسالة 2026-05-08 (verbatim): «عملك جيد لكن لدي مشكلة مع الفهرسة. انظر باقي الفيزات كيف تمت فهرست ملفات الكود في اماكن مخصصة لها. ليس مثلا "Phase 5" كلهم موجودين في مكان معين. حتى فهرست باقي مقل التقارير».
- النَّمَط المُعتَمَد عبر Phase 1 + Phase 2 + Phase 3 + Phase 4 (انظر §"الأَدِلَّة المُسْتَنَدَة" أَدناه).
- `00_FUTURE_ARCHITECTURE_RULES.md §4.1` — كل تَقرير `future/` يَحوي «Responsibilities — ما تَملِك الطبقة، ما لا تَفعَله» — sub-packages تُعَبِّر عن هذا التَقسيم concrete-ly في الكود.
- `00_FUTURE_OWNERSHIP_MANIFEST.md §3.1` — Vertical Owners + concerns واضِحَة per layer.

---

## القَواعِد

### Rule-1: Sub-package per concern

كل concern في الطبقة = sub-package (مُجَلَّد + `__init__.py`) — حتى لو احتَوى ملفّاً واحداً.

- ✅ مَسموح: `src/business_logic/deadlines/deadlines.py` (sub-package يَحوي ملفّاً واحِداً).
- ❌ مَمنوع: `src/business_logic/deadlines.py` (flat module تحت root الطبقة).

**سَبَب**: مَسح `ls src/<layer>/` يَجِب أن يَكشِف **المَفاهيم** (concerns)، وليس **الملفّات**. الملفّات قابِلَة لِلنُمو؛ المَفاهيم ثابِتَة.

### Rule-2: Top-level `__init__.py` يَجِب أن يُعيد تَصدير الـ public API

`src/<layer>/__init__.py` يَجمَع كل الأَسماء العامَّة من الـ sub-packages في `__all__`. Consumers خارِج الطبقة يَستَورِدون من الـ top-level فقط.

- ✅ مَسموح للـ consumer: `from business_logic import classify, parse_date`.
- ❌ مَمنوع للـ consumer: `from business_logic.deadlines.deadlines import classify` (إلا داخِل الطبقة نَفسها أو في الاختبارات).

**سَبَب**: أَيّ تَعديل داخِل الطبقة (نَقل ملفّ، إعادة تَسمية، تَقسيم) لا يَكسِر consumers.

### Rule-3: Sub-package `__init__.py` يَجِب أن يُعيد تَصدير ما يَخصّه

كل `src/<layer>/<sub_package>/__init__.py` يَحوي:

```python
from <layer>.<sub_package>.<module> import <PublicName1>, <PublicName2>, ...

__all__ = ['PublicName1', 'PublicName2', ...]
```

**سَبَب**: top-level يُجمِّع من sub-packages؛ كل sub-package مَسؤول عن إعلان سَطحه الخاص.

### Rule-4: Tests تُطابِق src structure

`tests/unit/<layer>/<sub_package>/test_<module>.py` يَجِب أن يُطابِق `src/<layer>/<sub_package>/<module>.py`. كل sub-package في src له `__init__.py` في tests/unit (حتى لو فارِغ — package marker).

- ✅ مَسموح: `tests/unit/business_logic/deadlines/test_deadlines.py` للـ `src/business_logic/deadlines/deadlines.py`.
- ❌ مَمنوع: `tests/unit/business_logic/test_deadlines.py` (flat) لـ `src/business_logic/deadlines/deadlines.py` (nested).

**سَبَب**: pytest collection + test discovery يُطابِق بِنية الإنتاج. Failures تُشير إلى المَكان الصَّحيح.

### Rule-5: Hypothesis property tests تَعيش في sub-package `property/`

كل layer لها property tests = sub-package إضافيّ `tests/unit/<layer>/property/` للـ Hypothesis tests (per `decisions/baseline/I21_hypothesis.md`).

**سَبَب**: property tests تَخصّ الـ invariants عبر الطبقة كلها، ليست خاصَّة بـ concern واحِد. تَنظيمها في sub-package مُسْتَقِلّ يَحفَظ هذا التَّمييز.

### Rule-6: لا flat modules حتى مع طبقات صَغيرة

حتى لو الطبقة لها 3-4 ملفّات فقط، يَجِب تَنظيمها في sub-packages. لا استِثناء بـ "صَغيرَة".

**سَبَب**: الاتِّساق عبر الطبقات أَهَمّ من تَوفير 2-3 مُجَلَّدات. مُطَوِّر يَنتَقِل بَين طَبقات يَتَوَقَّع نَفس النَّمَط.

### Rule-7: Audit يَفحَص هذه القاعِدَة في كل phase

كل phase report (`reports/execution/phase_NN/99_completion.md`) يَجِب أن يَحوي قِسم §4 Deliverables يُؤَكِّد:
- عَدَد sub-packages في `src/<layer>/`.
- مُطابَقَة `tests/unit/<layer>/` للبِنية.

`reports/roadmap/06_acceptance_gates.md §1.10` يَفرِض هذا الفَحص كـ Universal Quality Gate.

---

## الأَدِلَّة المُسْتَنَدَة (precedent عبر الطبقات)

| Phase | Layer | عَدَد sub-packages | التَوثيق |
|-------|-------|---------------------|----------|
| 1 | `src/shared_primitives/` | **5** (`contracts/` + `correlation/` + `events/` + `reliability/` + `threading/`) | Cross-Cutting Implementation Blueprint §5.1 + Phase 1 D-01 |
| 2 | `src/configuration/` | **10** (`cache/` + `contracts/` + `firstrun/` + `identity/` + `migration/` + `models/` + `provider/` + `registry/` + `role/` + `secrets/`) | Configuration Implementation Blueprint §6 + Phase 2 D-01 |
| 3 | `src/logging_diagnostics/` | **10+** (`bootstrap/` + `correlation/` + `diagnostics/` + `external/` + `health/` + `loggers/` + `markers/` + `metrics/` + `observers/` + `records/` + ...) | Logging Implementation Blueprint §5 + Phase 3 D-01 |
| 4 | `src/database/` | **9** (`audit/` + `contracts/` + `dynamic_fields/` + `engine/` + `lifecycle/` + `migrations/` + `repositories/` + `schema/` + `search/`) | Database Implementation Blueprint §5 + Phase 4 D-01 |
| **5** | **`src/business_logic/`** | **8** (`contracts/` + `dates/` + `dead_letter/` + `deadlines/` + `deduplication/` + `import_pipeline/` + `notifications/` + `status/`) | **Phase 5 D-11** (post-feedback refactor 2026-05-08) |

---

## الأَثَر

### عند بَدء Phase 6 (Services & Jobs)

`src/services/` يَجِب أن تَتْبَع نَفس النَّمَط من البِداية:

```
src/services/
├── __init__.py                    # public API re-exports
├── application/                   # Application Service composition
│   ├── __init__.py
│   ├── case_application_service.py
│   ├── import_application_service.py
│   ├── notification_cycle_service.py
│   └── case_query_service.py
├── jobs/                          # background jobs / scheduling
│   ├── __init__.py
│   └── ...
├── notifier/                      # notification dispatch
│   ├── __init__.py
│   └── ...
├── import_pipeline/               # Excel import orchestration
│   ├── __init__.py
│   └── ...
└── ... (etc.)
```

**لا يَجوز** كِتابَة `src/services/case_app_service.py` flat؛ يَجِب أن يَعيش في sub-package.

### عند بَدء Phase 7 / 8 / 9 / 10

نَفس القاعِدَة. كل layer جَديدَة تَلتَزِم.

### عند audit أَيّ phase

`reports/execution/full_audit_after_phase_NN/` (الـ audit reports) يَجِب أن يَفحَص هذه القاعِدَة. لو phase تَخالِفها، الـ audit يَرفَع finding بـ severity = **REQUIRED FIX** (يَجِب إصلاحه قبل اعتِماد الـ phase).

---

## الاستِثناءات

### الاستِثناء الوَحيد: legacy `Code/`

`Code/` legacy لا تَلتَزِم بهذه القاعِدَة لأنها read-only reference (per `01_legacy_code_policy.md`). لا تَعديل عليها.

**كل ما عَداها** (أَيّ كود في `RenewedProject/src/`) يَلتَزِم.

---

## كَيف نُطَبِّق هذه السياسة

### للـ phase الحاليَّة قبل القَفل (closure)

1. مَسح `ls src/<layer>/` — يَجِب أن يُظهِر مُجَلَّدات (concerns)، ليس ملفّات.
2. مَسح `ls tests/unit/<layer>/` — يَجِب أن يُطابِق src.
3. التَحقُّق من `src/<layer>/__init__.py` — يُعيد تَصدير من sub-packages.
4. تَوثيق عَدَد sub-packages في `phase_NN/99_completion.md §4`.

### للـ phase الجَديدَة قبل البَدء

اقرأ هذه السياسة. ابدأ بِنية الـ sub-packages قبل كِتابَة أَوَّل سَطر كود.

### عند مُراجَعَة pull request / phase report

تَأكَّد أن لا flat module تَحت `src/<layer>/` (إلا `__init__.py`). أَيّ مُخالَفَة = block للـ merge / closure.

---

## التاريخ

| التاريخ | الحَدَث |
|---------|----------|
| 2026-05-08 | Phase 5 شُحِنَت flat (مُخالِف). |
| 2026-05-08 | المستخدم رَفَع finding (verbatim above). |
| 2026-05-08 | Phase 5 D-11 — refactor إلى 8 sub-packages. |
| 2026-05-08 | هذه السياسة (`02_layer_layout_policy.md`) أُصدِرَت لتَجنُّب التَكرار في Phase 6+. |

---

## الـ cross-links الحاكِمَة

- `reports/roadmap/01_master_roadmap.md §3.8 Principle-8` — يُشير لهذه السياسة.
- `reports/roadmap/06_acceptance_gates.md §1.10` — يَفرِض هذه السياسة كـ Universal Quality Gate.
- `reports/execution/phase_05/02_decisions_log.md D-11` — أَوَّل تَطبيق + تَوثيق المُهاجَرَة.

---

> **هذه ليست تَوصِيَة. هذه قاعِدَة.**
> أَيّ phase تَكسِرها = phase لا تَستَطيع الإغلاق نَظيفاً.
