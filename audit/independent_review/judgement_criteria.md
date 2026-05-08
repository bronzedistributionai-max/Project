# Judgement Criteria — Phase 0 Output

> **مَصدر**: مُستَخرَج من قراءة كاملة لـ:
> - `layers/IDEA.md`
> - `layers/00_INITIAL_LAYER_MAP.md`
> - `layers/00_FUTURE_ARCHITECTURE_RULES.md`
>
> **الغرض**: معايير قابلة للاختبار سَأَحكم بها على ملفات `future/` لاحقاً.
> كل معيار له **id**، **مَصدر**، **حالة فحص**.
>
> **أسئلة طَرحتُها على نفسي قبل كتابة هذا الملف**:
> - هل أَستطيع أن أُحوِّل كل قاعدة في الـ Laws إلى فحص صَريح يُعطي ✓ أو ✗؟
> - هل أيّ معيار غامض يَحتاج تفسيراً؟ → سَأَكتبه explicitly، لا ضمنياً.
> - ما المعايير التي تَتَكرَّر بين القوانين الثلاثة؟ → أَحتاج أن أُوحِّدها لكي لا أَزدوج.

---

## 1. معايير من `IDEA.md` (الفلسفة)

| ID | المعيار | كيف أَفحَص |
|----|---------|-------------|
| **PHIL-01** | كل طبقة لها مَسؤولية واضحة ومُحَدَّدَة | في future doc: قِسم Responsibilities صَريح ومحصور (لا تَضَخُّم). |
| **PHIL-02** | كل طبقة لها حدود معمارية لا تتجاوزها | لا Forbidden Direct Calls + لا مَسؤوليات خارج LAYER_MAP. |
| **PHIL-03** | الطبقة لا تَعرف تفاصيل التَنفيذ الداخلي لأخرى | في future contracts: لا اعتماد على implementation detail خارجي (mention class internals). |
| **PHIL-04** | التَواصل بين الطبقات عبر عقود/واجهات مُعلَنَة | كل dependency في future = contract + interface مُسَمَّى، لا import غامض. |
| **PHIL-05** | يَمكن استبدال أيّ طبقة دون كَسر الباقي | فحص: لو أَستبدلت الـ implementation هل الـ contract يَكفي؟ هل dependencies على implementation detail؟ |
| **PHIL-06** | لا rewrite من الصفر | future لا يَهمل سلوكاً موجوداً في current بدون مبرّر. |
| **PHIL-07** | لا حذف لسلوك موجود قبل إثبات أنه غير مطلوب | كل سلوك في current غائب من future لازم يَكون مُبَرَّراً صَراحَة (deprecated by، replaced by، obsolete because). |
| **PHIL-08** | لا اعتماد على التَخمين | كل قَرار في future له trace (سَبَب + دليل + أثَر). |
| **PHIL-09** | لا دَمج بين طبقات بدون سَبَب واضح | لو future يَجمع مَسؤوليات كانت مَوزَّعَة، يَجب تَبرير. |
| **PHIL-10** | لا إنشاء طبقة جديدة إلا بسبب معماري حقيقي | لو future يُضيف طبقة لم تَكن في LAYER_MAP، يَجب مبرّر صَريح. |
| **PHIL-11** | كل قَرار قابل للتتبع | future يَحتاج أن يَجيب: ما السَبَب؟ ما الدليل؟ ما الأثر؟ |

---

## 2. معايير من `00_INITIAL_LAYER_MAP.md` (المَسؤوليات + Closed by Default)

### 2.1 المَبدأ الحاكم
| ID | المعيار |
|----|---------|
| **MAP-00** | كل ما لا يَندرج صَراحَة تحت «المَسؤولية» المُعَرَّفَة للطبقة = **خارج نطاقها افتراضياً**. غياب وظيفة من قائمة «ما لا تَفعَله» **ليس إذناً بإدخالها**. |

### 2.2 المَسؤوليات الأَساسية (per-layer)
| ID | الطبقة | المَسؤولية الفعلية |
|----|---------|-----------------------|
| **MAP-01-UI** | UI | تَعرض ما يَصلها للمستخدم + تَلتقط مدخلاته. لا تَحسب، لا تُخزِّن، لا تَتَّصل بقاعدة البيانات/الشَبكة خارج العقود. |
| **MAP-02-DB** | Database | تُخزِّن البيانات + تَستَرجِعها. لا تُطبِّق قواعد عمل، لا تَعرض، لا تَتخذ قرارات لِغَيرها. |
| **MAP-03-BL** | Business Logic | تَحسب + تُصنِّف + تُطبِّق قواعد التطبيق (deadline classification، عتبات التنبيهات). لا تَعرض، لا تُخَزِّن مُباشرة، لا تَتَّصل بالشَبكة. |
| **MAP-04-COM** | Communication | تَنقل البيانات بين العميل والسيرفر بِشَكل موثوق. لا تُطبِّق قواعد عمل، لا تُخَزِّن، لا تَعرض. |
| **MAP-05-SVC** | Services & Jobs | تُنَفِّذ عمليات مُرَكَّبَة (notifications, scheduling, import, export, file management). لا تَعرض، لا تُخَزِّن مُباشرة، لا تَخلق قواعد عمل خارج BL. |
| **MAP-06-CFG** | Configuration & Identity | إعدادات التطبيق + الأَسرار + تَحديد الدور (standalone/server/client). لا تُخَزِّن بيانات أعمال، لا تَعرض، لا تُطبِّق قواعد عمل. |
| **MAP-07-LIFE** | Lifecycle | يُنَسِّق الإقلاع + الإغلاق + إدارة العَملية. لا يُخَزِّن بيانات أعمال، لا يَعرض، لا يُطبِّق قواعد عمل، لا يَتَّصل بالشَبكة خارج التَنسيق الأَوَّلي. |
| **MAP-08-LOG** | Logging & Diagnostics | تَسجيل الأَحداث والأَخطاء + تَجميع معلومات تَشخيصية. **طبقة أُفُقية، ليست تحت Lifecycle ولا فوق UI.** لا تُطبِّق قواعد عمل، لا تَتَخِذ قرارات لِغَيرها. |

### 2.3 الـ Shared Foundation
| ID | المعيار |
|----|---------|
| **MAP-09** | constants/helpers/messages/exceptions/types مُشتَرَكَة = **ليست طبقة حالياً**. تُحسَم في future: تَوزيع على الطبقات أم مَساحة مُشتَرَكَة؟ |

---

## 3. معايير من `00_FUTURE_ARCHITECTURE_RULES.md` (القَواعد الإلزامية)

### 3.1 اتجاه الاعتمادية
| ID | المعيار |
|----|---------|
| **DEP-01** | Vertical chain: UI → Application Services/Commands → Business Logic → Database (Repositories). |
| **DEP-02** | لا UI → Database مُباشرة. |
| **DEP-03** | لا UI → Repository مُباشرة. |
| **DEP-04** | لا Service → UI (إلا عبر event/contract). |
| **DEP-05** | Horizontal foundations (Eventing/File Safety/Reliability/Security) لا تَستورِد من vertical layers. لو احتاجَت data تَأخذها عبر contract من caller. |
| **DEP-06** | Lifecycle orchestrates verticals فقط (boot/shutdown). لا يَحوي UI rendering ولا business logic ولا SQL. |
| **DEP-07** | Logging consumed by all. لا يَحوي business decisions. |

### 3.2 Forbidden Direct Calls
| ID | محظور | البَديل المُتَوَقَّع في future |
|----|--------|-------------------------------|
| **FORBID-01** | UI → cases_db / history_db / column_meta_db (أيّ Repository) | UI → Application Service / Command. |
| **FORBID-02** | Service → QDialog / QMessageBox / PyQt6 widgets | Service → event / UI adapter. |
| **FORBID-03** | Scheduler → tray.show_balloon | Scheduler → event_bus.publish → tray subscribes. |
| **FORBID-04** | Scheduler → rpc_app.record_change(heartbeat) مُباشرة | Scheduler emits trigger؛ Communication owns transport. |
| **FORBID-05** | Engine → Repository (database.py → settings_db) | Configuration injects values into Engine عند initialize. |
| **FORBID-06** | Engine → app_config مُباشرة | Configuration passes config to Engine. |
| **FORBID-07** | import_writer → conn.execute(SQL مُباشرة) | import_writer → Repository contract / Application Service. |
| **FORBID-08** | utils/diagnostic.py → server/rpc_app + modules/api_client | facade عبر contract، لا direct module imports من utils. |
| **FORBID-09** | sys.modules monkey-patch | factory / explicit registry. |
| **FORBID-10** | `from utils.logger import LOG_PATH` في UI | path exposed عبر Logging contract. |

### 3.3 الـ 5 أقسام الإلزامية في كل ملف future
| ID | القِسم | المُتَوَقَّع |
|----|--------|------------|
| **FUT-§4.1** | Responsibilities | ما تَملِك + ما لا تَفعَله، مُتَوافِق مع LAYER_MAP + Closed by Default. |
| **FUT-§4.2** | Contracts | ما يُعرَض، ما يُتَطَلَّب، failure modes، observability. |
| **FUT-§4.3** | Invariants | الضَمانات السلوكية. كل cross-layer invariant يُشير صَراحَة لـ Manifest §5. |
| **FUT-§4.4** | Anti-patterns Avoided | أيّ anti-pattern من Manifest §6 يَتَجَنَّبه + كيف. |
| **FUT-§4.5** | Acceptance Criteria | شُروط قابلة للاختبار: invariants مَحفوظَة، anti-patterns لم تُنقَل، ownership محتَرَم، dependency direction، لا direct calls، cross-layer invariants تُشير لـ Manifest. |

### 3.4 Pre-write checklist (RULES §5)
| ID | المعيار |
|----|---------|
| **PRE-01** | future لا يُكتَب قبل قراءة preservation summary للطبقة. |
| **PRE-02** | future لا يُكتَب قبل قراءة Manifest §4 (relevant decisions). |
| **PRE-03** | future لا يُكتَب قبل قراءة Manifest §5 (cross-layer invariants). |
| **PRE-04** | future لا يُكتَب قبل قراءة Manifest §6 (anti-patterns). |

### 3.5 Cross-layer + Globals
| ID | المعيار |
|----|---------|
| **CROSS-01** | كل ضَمان cross-layer في future يُشير صَراحَة لـ Manifest entry. |
| **CROSS-02** | future لا يُعيد تَعريف ownership محسوم في Manifest. |
| **GLOB-01** | لا hidden globals بدون owner واضح. لا `_app`، `_logger_initialized`، `_enabled`، `_init_error` كَنَمَط. |
| **GLOB-02** | استثناء: state ضَروري لـ runtime يُعَلَّن في contract + له owner مُحَدَّد. |
| **INV-01** | لا comment-only invariant. كل invariant: مُعَرَّف في contract + مَحمي بـ test/type/assertion + موثَّق. |
| **MARK-01** | markers جديدة في future تَلتزم بـ Manifest §8 (DB-NN، UI-NN، LOG-NN، إلخ). Historical markers في current/ لا تُعَدَّل. |

### 3.6 حدود التَنفيذ
| ID | يَفعَل / لا يَفعَل |
|----|--------------------|
| **DO-01** | future ✅ يَصِف responsibilities + contracts + invariants. |
| **DO-02** | future ✅ يَحوي acceptance criteria قابلة للاختبار. |
| **DO-03** | future ✅ يَحوي trade-offs مَفتوحة (لو وُجِدَت). |
| **DO-04** | future ✅ يَحوي gaps مُعَلَنَة. |
| **DONT-01** | future ❌ لا يَختار technology بدون «ضَرورَة سلوكية موثَّقة». |
| **DONT-02** | future ❌ لا يَفرض pattern (MVVM/MVC/Hexagonal/Clean) بدون نقاش. |
| **DONT-03** | future ❌ لا يَنسَخ تَنفيذ current كقَرار. |
| **DONT-04** | future ❌ لا يَتجاهل Manifest §4 + §5. |
| **DONT-05** | future ❌ لا يَفترض ownership غير-مَحسوم في Manifest §7. |
| **DONT-06** | future ❌ لا يَكتب refactor plan تفصيلي. |

---

## 4. التَرتيب الهَرَمي عند الخِلاف (RULES §10)

| الأَولوية | المَصدر |
|------------|---------|
| 1 | Acceptance Criteria للطبقة (تَفشل أم تَنجح). |
| 2 | `00_FUTURE_OWNERSHIP_MANIFEST.md` (ownership rules). |
| 3 | `00_FUTURE_ARCHITECTURE_RULES.md` (architecture rules). |
| 4 | `00_INITIAL_LAYER_MAP.md` (مَسؤوليات + Closed by Default). |
| 5 | `current/` preservation summaries (behaviors لا تَضيع). |
| 6 | `IDEA.md` (فلسفة عامَّة). |

---

## 5. المعايير العَدائية الإضافية (مُستَخرَجَة من تَجربة أُسلوبية، ليست من Laws)

> هذه أَضفتُها لأن الـ Laws تَركها ضمنياً. أَحتاجها لِمَنع finding-كسل.

| ID | المعيار |
|----|---------|
| **ADV-01** | كل قَرار تصميمي يُجاوب الـ 5 W's: What, Why, How, When, Where. |
| **ADV-02** | كل invariant سَلوكي «مَحفوظ» في future = آلية الإصلاح في current معروفة. لا «نَحفظ X» دون شَرح كيف. |
| **ADV-03** | كل «ضَمان مُكافِئ» في future لِآلية في current = الضَمان مُحَدَّد + الآلية الجديدة معروفة + الـ failure mode مَكتوب. |
| **ADV-04** | لا «shim» / «temporary bridge» يَدوم. لو ذُكِرَ أنه مؤقَّت، يَجب تَحديد التَرحيل out condition. |
| **ADV-05** | لو future يَفترض technology قائم في current (PyQt6, SQLite, msvcrt)، يَجب تَبرير «لماذا هذا، وليس بَديل». |

---

## 6. أسئلة سَأَطرحها على نفسي عند كل layer future

**ذاتية، تُكرَّر**:
1. هل قَرأتُ كل ملف current للطبقة؟
2. هل قَرأتُ كل ملف كود مرتبط بها؟
3. هل synthesis لي مَكتوبة قبل قراءة future؟
4. هل الـ 5 أقسام مَوجودة في future؟ (FUT-§4.1..5)
5. هل أيّ FORBID-NN مَخروق ضمنياً؟
6. هل كل cross-layer claim → Manifest reference (CROSS-01)؟
7. هل أيّ hidden global / comment-only invariant؟ (GLOB-01, INV-01)
8. هل technology مَفروض دون مبرّر؟ (DONT-01)
9. هل المسؤوليات تَتَجاوز LAYER_MAP؟ (MAP-00 + Closed by Default)
10. هل أيّ سَلوك في current غائب من future بدون مبرّر؟ (PHIL-07)
11. هل كل قَرار يُجاوب 5 W's؟ (ADV-01)
12. هل التَناقض الذي أَجِده مَدعوم بـ evidence (file:line + اقتباس)؟

---

## 7. الـ Output Schema للـ findings (مُسَنَّد بهذه المعايير)

```
### F-NN: [عنوان]
- Severity: blocker | major | minor | observation
- Type: (انظر §12.1 من plan.md)
- Layer(s): ...
- Source(s): ...
- Evidence: file:line + اقتباس
- **Violated criterion**: PHIL-XX | MAP-XX | DEP-XX | FORBID-XX | FUT-§X.X | CROSS-XX | GLOB-XX | INV-XX | DO/DONT-XX | ADV-XX
- Why it matters: ...
- Recommended action: ...
- Manifest reference (if cross-layer): §4.NN — Governance | Claim
- 5 W's verdict: W:✓/✗ Wh:✓/✗ Ho:✓/✗ Wn:✓/✗ Wr:✓/✗
- Status: open | discussed | resolved-in-ledger
```

> كل finding في `findings_ledger.md` يَجب أن يُربَط بِمعيار واحد على الأقل من هذا الملف.
> لو finding بدون معيار → سؤال: هل هو finding حقيقي أم انطباع؟

---

## 8. ما لم أَستخرج من Phase 0

- معايير من Manifest (تُستَخرَج في Phase 3 بعد التَصنيف).
- معايير من Cross-Cutting Primitives (تُستَخرَج في Phase 3.5).
- معايير من preservation summaries لكل طبقة (تُستَخرَج في Phase 1.A).

> **شَرط الانتقال إلى Phase 1**: هذا الملف مَكتوب وقابل للاستِخدام كـ checklist.
> **التَحقُّق**: هل أَستطيع أن آخذ أيّ ملف future لأيّ طبقة وأَفحَص ضد كل criterion هنا وأَخرج بـ verdict؟ نعم.

---

> **End of Phase 0 deliverable.**
