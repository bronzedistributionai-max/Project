# خطة مراجعة طبقات `current/` و `future/`

> **الهدف**: قبل تسليم ملفات `future/` للذكاء الاصطناعي ليعيد كتابة المشروع، أتأكَّد بنفسي أن:
> 1. كل طبقة `future/` فهمت سلوك `current/` فهماً صحيحاً (دون أن تَتَقَيَّد به).
> 2. لا تناقضات داخل ملف future/ واحد، ولا بين ملفات future/.
> 3. لا أخطاء قديمة عادت لتعشّش في `future/`.
> 4. كل التحديات التي مرّ بها المشروع القديم تعلّمت منها `future/` فعلياً.
> 5. لا ambiguity، ولا «shared ownership» مفتوح، ولا hidden global.

> **المبدأ الحاكم**: لا توجد سُلطة واحدة على كل شيء. لكل مَصدر **سُلطة محدودة على نطاق محدود**.

---

## 0. تصنيف المصادر — مَنطِقَتا الحقيقة (Two Truth Domains)

> أوّل تَصحيح منهجي: لا «مَصدر حقيقة واحد». توجد **منطقتان** للحقيقة، كل منطقة لها مَصادرها وسُلطَتها وحدودها.

### 0.1 المنطقة الأولى — حقيقة السلوك الحالي (Current Behavior Truth)

| المَصدر | سُلطته |
|---------|---------|
| **الكود الفعلي** في `Code/` | الـ **arbiter النهائي** لما يَحدث اليوم. |
| ملفات `current/` | وَصف ثانوي لِسُلوك الكود. عند تَناقُضها مع الكود → الكود يَحسم. |

**النطاق**: ماذا يَفعَل المشروع اليوم؟ ما الأخطاء الفعلية؟ ما الإصلاحات السابقة وآلياتها؟

**ما لا يَفعَله الكود**: لا يَحسم المعمارية المستقبلية.
> وُجود `sys.modules monkey-patch` في الكود = إثبات أنه قائم اليوم.
> **لا يَعني** أن future يَجب الحفاظ عليه. بالعكس، future قَرَّر إزالته — والقَرار قائم.
> الكود يُثبِت الواقع، لا يَفرض المستقبل.

### 0.2 المنطقة الثانية — حقيقة المعمارية المستهدَفَة (Target Future Truth)

| المَصدر | سُلطته |
|---------|---------|
| **القوانين** (`IDEA.md`, `00_INITIAL_LAYER_MAP.md`, `00_FUTURE_ARCHITECTURE_RULES.md`) | إلزامية على كل future. |
| **Manifest §4 confirmed entries** (المقررات النهائية بـ Batch 1+11+15: ~15 قرار) | **Governance**. تَشمل entries مثل `audit_log.failure`, `circuit_breaker`, `IdentityContext`, `event_bus`, `readiness`, ... لا تُفتَح إلا عند تناقض موثَّق. |
| **Cross-Cutting Primitives — confirmed contracts** (event registry، Reliability primitives، MainThreadDispatcher، FileSafety) | Governance بِنَفس مستوى Manifest entries. |
| **Approved layer future docs (per-layer ownership and contracts)** | Governance لِهَدف تلك الطبقة. تُراجَع للاتساق، لا تُنقَض بالكود الحالي. |

**النطاق**: كيف يَجب أن يَكون المشروع؟ ما الـ ownership المحسوم؟ ما الـ contracts المعتمَدَة؟

**ما لا يَفعَله الـ Governance**: لا يَصِف ما يَحدث اليوم. لا يَحلّ مَحلّ الكود في فهم سلوك حالي.

### 0.3 الادّعاءات (Claims) — فرضيات أتحدّاها

| المَصدر | لماذا claim لا governance |
|---------|----------------------------|
| `00_current_quality_review.md` كاملاً | تحليل شخصي. مفيد لكنه يَحتمل خطأ. |
| `00_FUTURE_OWNERSHIP_MANIFEST.md §4` — implicit entries | مَدعومة ضمنياً، تَحتاج تأكيد. |
| `00_FUTURE_OWNERSHIP_MANIFEST.md §4` — open/unresolved entries | غير مَحسومة. |
| `00_FUTURE_OWNERSHIP_MANIFEST.md §7` (unresolved tracker) | كل entry فيه = claim مفتوح. |
| `00_NAVIGATION_GUIDE.md` | أداة استدلال، ليست قانوناً. |

**كيف أتعامل**: أَختبرها بفهمي المستقل في Phase 3. لا أَستند عليها كأساس قبل أن يكون لي رأي مَبني على المنطقة الأولى (الكود + current/).

### 0.4 التصاميم (Designs) — موضوع المراجعة

| المَصدر | كيف أتعامل |
|---------|------------|
| `layers/[N]/future/00_*` (architecture per layer) | أَقرأ adversarially. Confirmed ownership + contracts فيها = governance؛ design choices فيها = subject للاختبار. |
| `layers/[N]/future/01_*` (blueprint per layer) | اتساقه مع 00 يُختبَر. |
| `00_CROSS_CUTTING_PRIMITIVES_*` | confirmed contracts = Governance؛ implementation choices = Designs تُختبَر. |

**الفَرق بين Governance و Design داخل ملف future واحد**:
- لو الملف يَقول «event `audit_log.failure` مالكه Logging» → governance من Manifest §4.1 (لا أُعيد فتحه).
- لو الملف يَختار Pydantic v2 لـ DTOs → design choice (أَختبره: ضَروري؟ مُبَرَّر؟).

---

## 1. مبادئ المنهجية

| المبدأ | تطبيقه |
|---------|---------|
| **سُلطة محدودة لكل مَصدر** | الكود يَحسم السلوك الحالي فقط. Governance يَحسم الهَدف المستقبلي. Claims فرضيات. Designs تُراجَع. |
| **Manifest confirmed = Governance** | لا أُعيد فتح القرارات المُؤَكَّدة (`audit_log.failure`, `circuit_breaker`, `IdentityContext`, `event_bus`, `readiness`, ...) إلا عند تَناقض **موثَّق فعلياً** بين confirmed entry وتطبيقها في layer future. |
| **استقلال الحُكم** | فهمي للسلوك الحالي مَبني على قراءة الكود + current/ بنفسي. لا أَستورد خلاصة من claim. |
| **خمسة أسئلة لكل ملاحظة** | لكل قرار/ادّعاء/سلوك: **What** يقول؟ **Why** قال هذا؟ **How** يَتحقَّق؟ **When** يَنشُط/يَفشَل؟ **Where** يَعيش؟ |
| **الأدلّة قبل النتائج** | لا finding بدون evidence (file:line أو اقتباس). |
| **Adversarial reading** | أَفترض أن `future/` فيه عيب وأَبحث عن دليل العكس. |
| **Triangulation** | كل ضمان عابر للطبقات أتحقَّق منه في 2–3 مَصادر مستقلة. |
| **Closed-by-default** | أيّ مَسؤولية في future لم تَكن في `LAYER_MAP` تُعدّ مشبوهة حتى يَثبُت مبرّرها. |
| **Code does not veto approved future** | لا أَستخدم الكود الحالي لِنَقض قَرار future مُعتَمَد. الكود يُثبِت الواقع، لا يَفرض المستقبل. |
| **No single dependency** | كل خلاصة لها 2+ مَصدر. |

---

## 2. ترتيب القراءة — الـ 8 Phases

> **التصحيح الثاني**: Cross-Cutting Primitives لا تُؤجَّل. تُقرَأ **قبل Phase 4** لأن كل layer's future يَستهلكها (eventing, reliability, MainThreadDispatcher, FileSafety). بدون contract registry لا يُمكن مراجعة Communication/Services/Logging futures بدِقَّة.

```
Phase 0   — Laws: IDEA + LAYER_MAP + ARCHITECTURE_RULES.            ⇒ judgement_criteria.md
Phase 1   — لكل طبقة (dependency-driven order):
              1.A — كل ملفات current/ للطبقة.
              1.B — كل ملفات الكود المرتبطة.
              1.C — synthesis مستقلة بكلامي.                          ⇒ code_reading_log.md, my_understanding.md
Phase 2   — synthesis عابرة للطبقات (لماذا rewrite، التحديات).         ⇒ my_understanding.md (general)
Phase 3   — تَحَدّي الـ claims:
              • تَصنيف Manifest §4 → Governance vs Claims.
              • مقارنة quality_review بفهمي.                          ⇒ manifest_classification.md, claims_audit.md
Phase 3.5 — Cross-Cutting Primitives (foundational future):           ⇐ جديد، قبل Phase 4
              • قراءة architecture + blueprint كاملَين.
              • بناء contract registry: events, primitives, dispatchers, file safety, shared foundation.
              • تَصنيف confirmed contracts (Governance) vs design choices (testable).
                                                                       ⇒ cross_cutting_registry.md
Phase 4   — لكل طبقة، مراجعة future عدائياً:
              • مقابل Laws + Manifest Governance + Cross-Cutting registry + my_understanding.
              • 15 سؤال نقدي + 5 W's لكل قرار تصميمي.                ⇒ findings_ledger.md
Phase 5   — Triangulation (T1..T10).                                  ⇒ triangulation_matrix.md
Phase 6   — Cross-Cutting × Verticals integration verdict:
              • هل كل vertical يَستهلك Cross-Cutting عبر contract؟
              • هل لا duplicate ولا local re-implementation؟          ⇒ قِسم في التقرير الختامي
Phase 7   — تَجميع + تقرير ختامي.                                     ⇒ review_report.md
```

### 2.1 ترتيب الطبقات داخل Phase 1 و Phase 4 — Dependency-driven

```
Wave 1 — BEDROCK
  ┌─ 06 Configuration & Identity
  ├─ 08 Logging & Diagnostics
  └─ 02 Database

Wave 2 — PURE LOGIC
  └─ 03 Business Logic

Wave 3 — COMPOSITE OPERATIONS
  └─ 05 Services & Jobs

Wave 4 — TRANSPORT
  └─ 04 Communication

Wave 5 — SURFACE
  └─ 01 UI

Wave 6 — ORCHESTRATION (آخر شيء)
  └─ 07 Lifecycle
```

---

## 3. Phase 0 — اقرأ القوانين فقط

| # | الملف | الحالة | لماذا الآن |
|---|--------|---------|-------------|
| 0.1 | `layers/IDEA.md` | ✓ مَقروء | الفلسفة. |
| 0.2 | `layers/00_INITIAL_LAYER_MAP.md` | ✓ مَقروء | مَسؤوليات الـ 8 طبقات + Closed by Default. |
| 0.3 | `layers/00_FUTURE_ARCHITECTURE_RULES.md` | ✓ مَقروء | الـ 5 أقسام الإلزامية، Forbidden Direct Calls. |

**مَخرَج**: `judgement_criteria.md` — checklist معاييري المُستَخرَجَة.

**ما يُؤَجَّل**:
- `00_NAVIGATION_GUIDE.md` — أداة، تُستَخدَم بـ ad-hoc لا تُقرَأ كقانون.
- `00_current_quality_review.md` → Phase 3.
- `00_FUTURE_OWNERSHIP_MANIFEST.md` → Phase 3.
- `00_CROSS_CUTTING_PRIMITIVES_*` → Phase 3.5.

---

## 4. Phase 1 — قراءة عميقة لكل طبقة (الـ bulk)

### 4.1 Stage 1.A — كل ملفات `current/` للطبقة

أَقرأ بالترتيب التالي. **ليس انتقائياً**، الكل مَقروء:

| # | الملف | أَنتظر منه |
|---|--------|------------|
| A1 | `00_index.md` | خريطة الطبقة. |
| A2 | `01_overview.md` | الغرض + الحدود. |
| A3 | `02_*` ... `[N-1]_*` (التقارير الفردية) | تَفصيل سلوكي ملف-بِملف. |
| A4 | `consumers.md` | مَن يَستهلك مِن الطبقة. |
| A5 | `boundary_violations.md` | كل كَسر للحدود + سَببه. |
| A6 | `known_issues_active.md` | مشاكل قائمة. |
| A7 | `known_issues_fixed.md` | **حقل ألغام**: إصلاحات سابقة. |
| A8 | `strengths.md` | ما يَجب الحفاظ عليه. |
| A9 | `weaknesses.md` | تَدَيُّن مُعترَف به. |
| A10 | `invariants_and_contracts.md` (إن وُجِد) | عقود صريحة. |
| A11 | `[N]_preservation_summary.md` | الـ canonical للطبقة. أقرأه **آخر شيء** هنا — بعد أن يكون لي رأي. |

### 4.2 Stage 1.B — قراءة الكود المُرتبط

| الطبقة | ملفات الكود الأساسية |
|---------|------------------------|
| 06 Configuration | `Code/utils/app_config.py`, `app_state.py`, `secret_store.py`, `local_settings.py`, `setting_keys.py`, `helpers.py`, `files_root.py`, `startup_manager.py`, `path_safety.py`, `messages.py` |
| 08 Logging | `Code/utils/logger.py`, `sentry_setup.py`, `diagnostic.py`; `Code/scripts/` |
| 02 Database | `Code/modules/database.py`, `cases_db.py`, `settings_db.py`, `status_db.py`, `history_db.py`, `column_meta_db.py`, `mapping_db.py`; `utils/write_lock.py` |
| 03 Business Logic | `Code/modules/logic.py`; `utils/deadline_status.py`, `date_utils.py`, `colors.py`, `column_names.py` |
| 05 Services & Jobs | `Code/modules/scheduler.py`, `notifier.py`, `case_service.py`, `excel_importer.py`, `import_validator.py`, `import_writer.py`, `excel_exporter.py`, `ical_exporter.py`, `file_manager.py`; `utils/upload_staging.py`, `circuit_breaker.py` |
| 04 Communication | `Code/server/rpc_app.py`, `launcher.py`, `cutover_verify.py`; `Code/modules/api_client.py`; `utils/event_bus.py`, `change_listener.py`, `lan_discovery.py`, `tls_cert.py`, `server_setup.py`, `server_watchdog.py`, `invite.py`, `rpc_types.py` |
| 01 UI | `Code/main.py` (UI parts), `Code/ui/*.py`, `Code/modules/tray.py`, `Code/utils/design_tokens.py`, `Code/utils/exceptions.py` |
| 07 Lifecycle | `Code/main.py` (orchestration parts), `Code/server/launcher.py`, `Code/scripts/*` |

**عمق القراءة**:
- كل ملف يُقرَأ على الأقل لـ «الغرض + التَدفُّقات الرئيسية».
- كل ملف معلَّم في current كـ "high-risk"/"boundary"/"issue" يُقرَأ سَطراً سَطراً.
- كل claim حَسّاس في current/ يُتحقَّق منه في الكود (file:line).

**مَخرَج**: `code_reading_log.md` — لكل ملف: ما فَهمتُه، أيّ ادّعاء في current تأكَّد، أيّ ادّعاء تَناقَضَ.

### 4.3 Stage 1.C — synthesis مُستقلة للطبقة

في `my_understanding.md`، قِسم لكل طبقة بكلامي، بدون اقتباس:

```
## الطبقة [NN]_[name]

### ما تَفعَله فعلياً (من الكود + current)
### ما تَفعَله بشكل جيد (نقاط قوّة فعلية)
### الأخطاء والضعف الفعلي (لماذا تَستحق إعادة الكتابة)
### التحديات التي مَرّ بها المشروع
### الـ invariants التي يَجب أن تَحيا
### الـ boundaries التي تُكسَر اليوم
### أسئلتي المعلَّقَة (تذهب إلى Phase 3)
```

> **شَرط الإنجاز**: synthesis لكل طبقة، تَستَنِد إلى ≥ 2 مَصدر (current + code).

---

## 5. Phase 2 — Synthesis عابرة للطبقات

في `my_understanding.md` قِسم عام:

```
## فهمي العام للمشروع

### ما هو المشروع فعلياً
### لماذا تَقَرَّر إعادة كتابته (أسباب جوهرية، بأدلّتي)
### التحديات الرئيسية التي مَرّ بها (بأدلّة)
### الأخطاء النَمطية المُتَكرّرة
### المخاطر التي يَجب أن يَحلّها future (← الـ benchmark لـ Phase 4)
```

---

## 6. Phase 3 — تَحَدّي الـ Claims + تَصنيف Manifest

### 6.1 تَصنيف Manifest §4 — Governance vs Claim

> **تَصحيح ثالث**: Manifest ليس مُجرَّد claim. بعد Batch 15، فيه entries مُؤَكَّدَة (governance) و entries مفتوحة (claims). أُعامِلها مختلفاً.

لكل entry من 18 entries في §4:
1. أَقرأ عمود «نِهائي؟».
2. لو فيه «مُؤَكَّد بـ Batch X» / «نِهائي بـ ...» / «canonical» → **Governance**. أُسجِّله في `manifest_classification.md` تحت Governance. **لا أُعيد فتحه** في Phase 4 إلا بِتَناقُض موثَّق.
3. لو فيه «implicit» / «pending confirmation» / «يحتاج تأكيد» → **Claim — Implicit**. أَختبره في Phase 4.
4. لو فيه «open» / «unresolved» / ما يُكافئها → **Claim — Open**. أَتحقَّق هل future يَحلّه أم يُؤجِّله.

### 6.2 ما يَعنيه «تناقض موثَّق»

أَفتح Governance entry فقط في 3 حالات:
- (a) layer future يَدّعي إعادة تَعريف ownership الـ entry بدون اقتراح تعديل Manifest.
- (b) layer future يَستخدم الـ entry بشكل يَنحرف عن الـ contract المُؤَكَّد (مثلاً: يَنشُر `audit_log.failure` بـ payload مختلف).
- (c) cross-cutting registry لا يَطابق الـ entry.

في كل الحالات، الـ finding = «layer future يَنحرف عن governance»، لا «governance خطأ».

### 6.3 مقارنة quality_review

لكل §3.x (طبقة) في `00_current_quality_review.md`:
- ✓ يَطابق فهمي من Phase 1 → سَجِّل اتفاق.
- ⚠ يُضيف شيئاً صحيحاً فاتني → دَمج في my_understanding.
- ✗ ادّعاء بلا دليل أو يَتَناقَض مع فهمي → finding.

### 6.4 المَخرَجات
- `manifest_classification.md` — جدولان: Governance + Claims.
- `claims_audit.md` — حُكمي على ادّعاءات quality_review.

---

## 7. Phase 3.5 — Cross-Cutting Primitives (NEW)

> **التَصحيح الأَوَّل**: Cross-Cutting لا يُؤجَّل. هذه foundational future. لا يَمكن مراجعة layer future بدون معرفة contract registry.

### 7.1 الفعل
1. اِقرأ `00_CROSS_CUTTING_PRIMITIVES_FUTURE_ARCHITECTURE.md` كاملاً.
2. اِقرأ `00_CROSS_CUTTING_PRIMITIVES_IMPLEMENTATION_BLUEPRINT.md` كاملاً.
3. اِبنِ contract registry. شَكل السجل:

```
### CC-NN: [اسم الـ contract]
- Type: event | primitive | dispatcher | shared-foundation | security
- Owner category: Eventing | Reliability | File Safety | Security | Operations | Shared Foundation
- Status: Governance (confirmed) | Design (testable)
- Signature / shape: [type / interface]
- Expected consumers: [طبقات vertical]
- Manifest cross-reference: §4.NN (إن وُجِد)
- Behavioral guarantees: [invariants المُتَوقَّعَة]
```

4. صَنِّف كل contract:
   - **Governance** (confirmed بـ Batch): لا تُفتَح في Phase 4 إلا بتَناقض في تطبيق الـ entry.
   - **Design** (implementation choice): تُختَبر في Phase 4 و Phase 6.

### 7.2 ما يُتَوَقَّع في الـ registry (يُؤكَّد بالقراءة)

- **Eventing**: typed events canonical (`audit_log.failure`, `cycle.heartbeat`, `db_health.degraded`, ...).
- **Reliability primitives**: `CircuitBreaker` contract + named registry (`cycle.notification`, `comm.rpc_default`, `comm.changes_poll`, `comm.upload_staging`, `secret_store.fetch`).
- **MainThreadDispatcher**: signature لـ Qt main-thread marshalling.
- **FileSafety**: path containment + sanitization API + reserved-names rejection.
- **Security primitives**: scrub/redaction + token-at-rest + TLS pinning interfaces.
- **Shared Foundation**: typed DTOs، StrEnum keys، DEFAULTS، schema constants.

### 7.3 لماذا هذا قبل Phase 4
بدون هذا الـ registry، عند مراجعة (مثلاً) `04_communication/future/` لن أَستطيع كَشف:
- إعادة تعريف local لـ event مَوجود في cross-cutting (= duplicate).
- استخدام primitive محلي بدلاً من cross-cutting (= re-implementation).
- عدم تَناسُق types الـ DTO مع shared foundation.

### 7.4 المَخرَج
`cross_cutting_registry.md` — يُستخدَم في Phase 4 كـ **governance reference** عند مراجعة كل طبقة.

---

## 8. Phase 4 — قراءة `future/` عدائياً

> الآن لديّ:
> - **Laws** (Phase 0).
> - **فَهمي للسلوك الحالي + التحديات + المخاطر** (Phase 1+2).
> - **Manifest classification** — Governance vs Claims (Phase 3).
> - **Cross-Cutting registry** (Phase 3.5).

### 8.1 الترتيب
نفس Wave order: 06 → 08 → 02 → 03 → 05 → 04 → 01 → 07.

### 8.2 الفحص لكل ملف future

| الفحص | المقابِل |
|--------|----------|
| الـ 5 أقسام الإلزامية | Laws (RULES §4). |
| لا Forbidden Direct Calls | Laws (RULES §3). |
| Manifest Governance compliance | كل reference لـ §4 entry → يَطابق Governance. تَناقُض → finding (انحراف عن governance). |
| Cross-Cutting compliance | كل event/primitive/dispatcher → موجود في cross_cutting_registry. لا duplicate ولا local re-impl. |
| Anti-pattern non-propagation | ضد Phase 2 my_understanding (الأخطاء النَمطية). |
| Behavioral preservation | ضد Phase 1 my_understanding (invariants + known_issues_fixed). future حُرّ في الآلية، لكن الضَمان مَحفوظ. |
| Internal consistency | داخل الملف نفسه. |
| Cross-layer consistency | ضد ما قَرَأتُه من futures الطبقات السابقة. |

### 8.3 الـ 15 سؤال النقدي

| # | الفئة | السؤال |
|---|--------|---------|
| Q1 | Stability | هل المسؤوليات هنا مستقرّة، أم قد تَنتقل بعد 6 أشهر؟ |
| Q2 | Anti-pattern reintroduction | هل anti-pattern من my_understanding ظَهَرَ هنا متخفِّياً؟ |
| Q3 | Internal consistency | هل invariants تَتَعارض مع contracts/acceptance؟ |
| Q4 | External consistency | ادّعاء عن طبقة أخرى — هل تلك الطبقة تَتَّفِق؟ |
| Q5 | Completeness vs my_understanding | كل خطأ/إصلاح من Phase 1+2 — هل future يَحفظ ضَمانه؟ |
| Q6 | Closed-by-default | مسؤولية مُضافَة لم تَكن في LAYER_MAP — مبرّر صَريح؟ |
| Q7 | Technology coupling | technology بدون «ضرورة سلوكية موثَّقة» (RULES §8.2)؟ |
| Q8 | Dependency direction | Forbidden Direct Call ضمنياً مفروض؟ |
| Q9 | Single-owner rule | كل cross-layer invariant له مالك واحد؟ (Manifest Governance لا تُفتَح بدون تناقض) |
| Q10 | Testability | invariants مَحمية بـ test/type/assertion (RULES §7.2)؟ |
| Q11 | Observability | كل failure mode له اسم + observable signal؟ |
| Q12 | Migration path | تدرّجي، أم big-bang مع loss-of-state؟ |
| Q13 | My-Phase-2 risks coverage | المخاطر المحدَّدَة في Phase 2 — دور الطبقة فيها واضح؟ |
| Q14 | Hidden globals | module-level state authoritative بدون owner (RULES §7.1)؟ |
| Q15 | Backward-compat traps | shim/temporary bridge يُؤجِّل قراراً صعباً؟ |

### 8.4 الـ 5 W's لكل قرار تصميمي
**What** يقول؟ — **Why** هذا، وليس بَديل؟ — **How** يَتحقَّق؟ — **When** يَنشُط/يَفشَل؟ — **Where** يَعيش الـ truth؟

أيّ قرار لا يُجاوِب على الـ 5 = finding.

### 8.5 ما لا أَفعَله في Phase 4
- ❌ لا أَستخدم الكود الحالي لِنَقض قَرار future مُعتَمَد. الكود يُثبِت الواقع، لا يَفرض المستقبل.
- ❌ لا أُعيد فتح Manifest Governance entry بدون تَناقض موثَّق فعلياً.
- ❌ لا أَفترض أن «الكود يَفعَل X اليوم» = «future يَجب أن يَفعَل X».

---

## 9. Phase 5 — Triangulation عابرة للطبقات

| # | الطبقات | Concern | Manifest entry |
|---|----------|---------|------------------|
| T1 | 02 + 08 (+04, +05) | history audit + AUDIT_LOG_FAILURE | §4.1 (Governance) |
| T2 | 04 + 05 | circuit_breaker | §4.2 (Governance) |
| T3 | 04 + 05 | scheduler heartbeat / change_log | §4.3 |
| T4 | 06 + 02 | engine config injection | §4.x |
| T5 | 06 + 04 | secrets / token / TLS | §4.4 (Governance) |
| T6 | 07 + 06 | role resolution + first-run | §4.x |
| T7 | 01 + 04 | RPC contract symmetry + event_bus | §4.x (Governance) |
| T8 | 02 + 05 | import pipeline (atomic + tombstone + rollback) | §4.x |
| T9 | كل verticals + Cross-Cutting | typed events، file safety، reliability | §3.2 |
| T10 | 08 + كل طبقة | scrub/redaction، LOG_PATH | §4 + §5 |

**معيار النجاح**: تَطابق Owner + Contract shape + Invariants + Manifest reference.

---

## 10. Phase 6 — Cross-Cutting × Verticals Integration Verdict

> هذه ليست قراءة Cross-Cutting (تَمَّت في Phase 3.5)، بل تَحَقُّق التكامل.

لكل category في cross_cutting_registry:
1. هل كل layer's future يَستهلِك الـ contract المُتوقَّع؟
2. هل cross-cutting لا يَستورِد من vertical (RULES §2.2)؟
3. هل invariants في cross-cutting تَطابق ما تَتَوقَّعه verticals؟

**المَخرَج**: قِسم في `review_report.md` — "Cross-Cutting Integration Verdicts".

---

## 11. Phase 7 — التَجميع والتَقرير الختامي

| المَخرَج | المحتوى |
|----------|----------|
| `judgement_criteria.md` | معاييري من Phase 0. |
| `code_reading_log.md` | كل ملف كود + ما فَهمتُ. |
| `my_understanding.md` | synthesis مستقلة (Phase 1+2). |
| `manifest_classification.md` | Governance vs Claims (Phase 3). |
| `claims_audit.md` | حُكمي على quality_review (Phase 3). |
| `cross_cutting_registry.md` | كل contract معتمَد (Phase 3.5). |
| `findings_ledger.md` | كل finding (Phase 4). |
| `triangulation_matrix.md` | T1..T10 verdicts (Phase 5). |
| `review_report.md` | التقرير الختامي. |

---

## 12. صِيَغ التوثيق

### 12.1 Finding format
```
### F-NN: [عنوان قصير]
- Severity: blocker | major | minor | observation
- Type: contradiction | gap | repeat-of-past-mistake | ambiguity | technology-coupling | hidden-global | testability | governance-deviation | other
- Layer(s): [طبقة(ات)]
- Source(s): [ملف:قسم] vs [ملف:قسم]
- Evidence: اقتباس + line numbers
- Why it matters: الأثر إن لم يُحَل
- Recommended action
- Manifest reference (if cross-layer): §4.NN — [Governance / Claim]
- 5 W's verdict: W:✓/✗ Wh:✓/✗ Ho:✓/✗ Wn:✓/✗ Wr:✓/✗
- Status: open | discussed | resolved-in-ledger
```

### 12.2 Severity criteria
- **blocker**: future لا يُسلَّم. (ownership غامض في claim مفتوح، invariant مَفقود، forbidden pattern، contradiction، past mistake مُتَكرّر، انحراف عن Manifest Governance.)
- **major**: مُمكن التَسليم مع مَخاطر. (known_issue_fixed بدون ضَمان مطابق، technology بدون مبرّر.)
- **minor**: تَحسين.
- **observation**: ملاحظة لا تَمنع.

---

## 13. قاعدة سُلطة الكود — متى ولماذا

### 13.1 نطاق سُلطة الكود
**الكود arbiter للسلوك الحالي فقط. لا يَنقُض قَرار future مُعتَمَد.**

| متى أَرجع للكود | المثال | السُلطة |
|-------------------|---------|----------|
| C1. ادّعاء سلوكي حساس في current/ | «atomic latch BUG-06» | الكود يَحسم الواقع. |
| C2. تَناقُض بين تقريرَي طبقتَين عن السلوك الحالي | A vs B | الكود يَحسم. |
| C3. future يَدّعي حِفظ ضَمان مَوجود في current | «نَحفظ snapshot_and_try_reset» | الكود يُؤكِّد آلية الحاضر. **لا** يَفرض على future استخدامها. الضَمان فقط مَحفوظ. |
| C4. شَكّ في تَكرار خطأ سابق | future يَقترح pattern مألوف | الكود + known_issues_fixed يَكشفان. |
| C5. claim في Manifest §7 (open) | يَحتاج معلومة سلوكية | الكود يُجاوب «ماذا يَحدث اليوم». |

### 13.2 ما لا يَفعَله الكود
- **لا يَنقُض Governance.** لو الكود فيه `sys.modules monkey-patch` و future قَرَّر إزالته، الكود لا يُلغي القَرار.
- **لا يَفرِض technology على future.** استخدام msvcrt في الكود لا يَعني أن future يَجب أن يَستخدمه.
- **لا يَكون evidence وحيداً لِكَسر confirmed Manifest entry.** لازم تَكون الـ evidence أن **future** يَنحرف عن الـ entry، لا أن **الكود الحالي** يَفعل شيئاً مُختلفاً.

### 13.3 محظورات
- ❌ تَعديل ملفات `current/` أو الكود.
- ❌ استخدام «الكود يَفعَل X اليوم» كَدليل أن «future يَجب أن يَفعَل X».
- ❌ نَقض قَرار في Governance بِأنَّ الكود الحالي يُخالفه.

---

## 14. علامات إنذار مبكر — Tripwires

أتوقَّف فوراً وأُسجِّل lockstep إذا:

1. future يَقترح technology بدون «ضرورة سلوكية موثَّقة» (RULES §8.2).
2. future يحوي ادّعاء عن طبقة أخرى لا يَطابق ادّعاء تلك الطبقة عن نفسها.
3. future لا يَذكر anti-pattern مَوصوف في my_understanding رغم أنه في الكود (= regression محتمل).
4. future يَفرض pattern (MVVM/MVC/Hexagonal/Clean) بدون نقاش.
5. future يحوي «hidden global» بدون owner (RULES §7.1).
6. future يَستخدم comment-only invariant (RULES §7.2).
7. future يُعيد تعريف ownership لـ Governance entry بدون اقتراح تعديل Manifest.
8. future يَنسَخ تنفيذ current/ كقرار (RULES §8.2).
9. future يَتجاهل Manifest Claim (open/implicit) ويَفترض أنه محسوم.
10. claim في quality_review يَتَناقَض مع فهمي من Phase 1 — لا أُسلِّم لأيّهما، أَفتح finding.
11. **استخدامي للكود الحالي لِنَقض قَرار future مُعتَمَد** — أُوقِف نفسي. الكود لا يَنقُض governance.
12. **محاولتي فتح Manifest Governance entry بدون تَناقض موثَّق فعلياً** — لا أَفتح.
13. **بَدء Phase 4 قبل اكتمال Phase 3.5** — أُوقِف، أَكمل cross_cutting_registry أولاً.

---

## 15. ما لا تَفعَله هذه الخطة

- ❌ لا تُعدِّل أيّ ملف داخل `layers/[N]/current/`.
- ❌ لا تَكتب أيّ ملف داخل `layers/[N]/future/`.
- ❌ لا تُعدِّل أو تُشغِّل الكود.
- ❌ لا تَختار technologies بَديلة.
- ❌ لا تَكتب refactor plan تنفيذي.
- ❌ لا تَفترض أن future صحيح حتى يَثبُت العكس.
- ❌ لا تَتَّكِئ على ملف ملخّص واحد.
- ❌ لا تَتجاهل ادّعاء غير مَدعَّم لأنه «يَبدو معقولاً».
- ❌ لا تُحاول حلّ findings — فقط تُسجِّلها مع توصية.
- ❌ **لا تَستخدم الكود لِنَقض قَرار future مُعتَمَد.**
- ❌ **لا تُعيد فتح Manifest Governance بدون تَناقض موثَّق.**
- ❌ **لا تُؤجِّل Cross-Cutting إلى ما بعد per-layer future review.**

---

## 16. خلاصة الخطة

```
Phase 0   — Laws.                                                ⇒ judgement_criteria.md
Phase 1   — Per-layer current + code + my synthesis.             ⇒ code_reading_log.md, my_understanding.md
Phase 2   — Cross-layer synthesis.                               ⇒ my_understanding.md (general)
Phase 3   — Manifest classification (Gov vs Claims) +
            quality_review audit.                                ⇒ manifest_classification.md, claims_audit.md
Phase 3.5 — Cross-Cutting Primitives → contract registry.        ⇒ cross_cutting_registry.md  ⇐ NEW
Phase 4   — Per-layer future adversarial review.                 ⇒ findings_ledger.md
Phase 5   — Triangulation (T1..T10).                             ⇒ triangulation_matrix.md
Phase 6   — Cross-Cutting × verticals integration verdict.       ⇒ part of review_report
Phase 7   — Final synthesis + report.                            ⇒ review_report.md
```

**القاعدة الجوهرية في جملة واحدة**:
> الكود arbiter للماضي والحاضر. القوانين + Manifest Governance + Cross-Cutting confirmed contracts arbiter للمستقبل. Claims فرضيات أتحدّاها. Designs subject للمراجعة.

---

> **هذه الخطة لا تَفتح المراجعة. هي تَصِف كيف ستُجرى.**
> **بعد اعتمادها صراحة، تبدأ Phase 0 بكتابة `judgement_criteria.md`.**
