# 00 — Future Architecture Rules

> **هذا الملف ليس تَصميم future.**
> ليس refactor plan. لا يُحَدِّد technology، لا يَختار framework، لا يَفرِض pattern (MVVM/MVC/Hexagonal).
> هَدَفه: **قَواعِد تَنفيذية عامَّة** يَلتَزِم بها كل `[layer]/future/` قَبل أن يُكتَب.

---

## 1. الغَرَض

`current/` تَوصيف الواقع. `Manifest` يَحسِم ownership. `Map` يُحَدِّد الطبقات. **هذا الملف يُحَدِّد القَواعِد التي يَلتَزِم بها كل تَقرير `future/`** بَغَضّ النَظَر عن الطبقة.

أَيّ تَقرير `future/` يَنتَهِك هذه القَواعِد = يُرفَض ويُعاد، لا يُدمَج.

---

## 2. اتِّجاه الاعتِماد بين الطبقات (Dependency Direction)

### 2.1 الـ Vertical chain المَسموح

```
UI
  ↓ (consumes)
Application Services / Commands (مَفتوح الشَكل)
  ↓
Business Logic
  ↓
Database (Repositories)
```

**لا UI → Database مُباشَرَة.**
**لا UI → Repository مُباشَرَة.**
**لا Service → UI** (إِلا عبر event/contract).

### 2.2 الـ Horizontal foundations

```
Eventing / File Safety / Reliability / Security primitives
  ↑ (used by، لا تَعتَمِد على verticals)
كل الـ vertical layers
```

Horizontal foundations **لا تَستورِد** من vertical layers. لو احتاجَت data، تَأخُذها عبر contract من caller.

### 2.3 الـ Lifecycle + Logging

```
Lifecycle    ← orchestrates verticals (boot/shutdown only).
Logging      ← consumed by all (cross-cutting).
```

Lifecycle **لا يَحوي** UI rendering أو business logic أو SQL.
Logging **لا يَحوي** business decisions.

---

## 3. الاستِدعاءات المَحظورَة (Forbidden Direct Calls)

| ❌ مَحظور | ✅ البَديل |
|----------|------------|
| UI → cases_db / history_db / column_meta_db (أَيّ Repository) | UI → Application Service / Command |
| Service → QDialog / QMessageBox / PyQt6 widgets | Service → event / UI adapter |
| Scheduler → tray.show_balloon | Scheduler → event_bus.publish → tray subscribes |
| Scheduler → rpc_app.record_change(heartbeat) مُباشَرَة | Scheduler emits trigger، Communication owns transport |
| Engine → Repository (database.py → settings_db) | Configuration injects values into Engine عند initialize |
| Engine → app_config مُباشَرَة | Configuration passes config to Engine |
| import_writer → conn.execute(SQL مُباشَرَة) | import_writer → Repository contract / Application Service |
| utils/diagnostic.py → server/rpc_app + modules/api_client | facade عبر contract، لا direct module imports من utils |
| sys.modules monkey-patch | factory / explicit registry |
| `from utils.logger import LOG_PATH` في UI | path exposed عبر Logging contract |

---

## 4. كل تَقرير `future/` يَجِب أن يَحوي

كل ملف داخل `[layer]/future/` يَجِب أن يَحوي **5 أَقسام إِلزامية**:

### 4.1 Responsibilities
ما تَملِك الطبقة. ما لا تَفعَله. **مُتَوافِق مع** `00_INITIAL_LAYER_MAP.md` + Closed by Default.

### 4.2 Contracts
- ما يُعرِضه للطبقات الأخرى (interface).
- ما يَتَطَلَّب من غيره (dependencies).
- ما الـ failure modes.
- ما الـ observability.

### 4.3 Invariants
الضَمانات السلوكية التي يَحفَظها الـ design. **كل invariant cross-layer يُشير صَراحَة إلى Manifest §5**.

### 4.4 Anti-patterns Avoided
أَيّ anti-pattern من Manifest §6 يَتَجَنَّبه هذا الـ design + كَيف.

### 4.5 Acceptance Criteria
شُروط قابِلَة للاختِبار:
- [ ] هل invariants من preservation summary مَحفوظَة؟
- [ ] هل anti-patterns لم تُنقَل؟
- [ ] هل ownership boundaries مُحتَرَمَة (Manifest §4)؟
- [ ] هل dependency direction (§2) مَحفوظَة؟
- [ ] هل لا direct calls مَحظورَة (§3)؟
- [ ] هل cross-layer invariants تُشير لـ Manifest؟

---

## 5. كل `[layer]/future/` يَبدَأ من preservation summary

قَبل كِتابَة أَيّ تَقرير `future/`:

1. **اِقرأ** `[layer]/current/[N]_preservation_summary.md` (آخِر تَقرير).
2. **اِقرأ** §1 (invariants لا تَضيع) + §3 (behavior vs implementation) + §4 (anti-patterns).
3. **اِقرأ** `00_FUTURE_OWNERSHIP_MANIFEST.md §4` للـ ownership decisions الـ relevant.
4. **اِقرأ** `00_FUTURE_OWNERSHIP_MANIFEST.md §5` للـ cross-layer invariants.
5. **اِقرأ** `Manifest §6` للـ anti-patterns.

**لا تَكتُب future قَبل قراءة هذه الـ 5 خطوات.**

---

## 6. كل ضَمان cross-layer يَرجِع لـ Ownership Manifest

لو الـ design في طبقة يَحتَوي على ضَمان مَوجود في Manifest §5 (cross-layer invariants):

- **يُشير** صَراحَة إلى Manifest entry.
- **لا يُعيد** تَعريف الـ ownership (Manifest يَعلو).
- **لا يُغَيِّر** الـ owner بدون اقتِراح تَعديل Manifest أَوَّلاً.

مثال صَريح:
```markdown
## Atomic Import (Manifest §5، entry "atomic import")
Owner: Services & Jobs (orchestration) + Database (transaction).
هذا الـ design يَحفَظ الضَمان عبر [الآلية الجَديدَة].
لا تَغيير في ownership.
```

لو طبقة تُريد تَغيير ownership، **تُقتَرَح تَعديل Manifest قَبل بَدء التَصميم**.

---

## 7. Globals + Comment-only Contracts

### 7.1 Hidden globals بدون owner = مَحظورَة
- لا module-level state authoritative بدون owner واضح في Manifest.
- لا `_app`، `_logger_initialized`، `_enabled`، `_init_error` كَنَمَط.
- State ownership = طبقة، عبر contract.

**استِثناء**: لو state ضَروري لـ runtime (مثل sentinel)، يُعَلَّن في contract + يَكون له owner مُحَدَّد.

### 7.2 Comment-only invariants = مَحظورَة
- لا `# F-NN: don't loosen this lock` كآلية وَحيدَة لِحماية invariant.
- كل invariant يَجِب يَكون:
  - مُعرَّف في contract.
  - مَحمِيّ بـ test أو type أو assertion.
  - مُوَثَّق في preservation summary أَو future report.

### 7.3 Markers naming
لو الـ design يُضيف markers جَديدَة، يَلتَزِم بـ Manifest §8 (DB-NN، UI-NN، LOG-NN، إلخ).
**Historical markers في `current/` لا تُعَدَّل**.

---

## 8. حُدود التَنفيذ في تَقارير `future/`

### 8.1 ما تَفعَله تَقارير `future/`
- ✅ تَوصِف responsibilities + contracts + invariants.
- ✅ تَحوي acceptance criteria قابِلَة للاختِبار.
- ✅ تَحوي trade-offs مَفتوحَة (لو مَوجودَة).
- ✅ تَحوي gaps مُعَلَّنَة (لو مَوجودَة).

### 8.2 ما لا تَفعَله تَقارير `future/`
- ❌ لا تَختار technology بدون ضَرورَة سُلوكية مُوَثَّقَة.
- ❌ لا تَفرِض pattern (MVVM/MVC/Hexagonal/Clean) بدون نِقاش.
- ❌ لا تَنسَخ تَنفيذ `current/` كقَرار.
- ❌ لا تَتَجاهَل Manifest §4 + §5.
- ❌ لا تَفترِض ownership غير-مَحسوم في Manifest §7.
- ❌ لا تَكتُب refactor plan تَفصيلي (هذا step مُنفَصِل بَعد اعتِماد design).

---

## 9. مُسار اعتِماد طبقة `future/`

```
1. اِقرأ §5 (5 خطوات pre-write).
2. اِكتُب draft للطبقة.
3. تَحَقَّق من §4 (5 أَقسام إِلزامية).
4. تَحَقَّق من §3 (لا direct calls مَحظورَة).
5. تَحَقَّق من §6 (cross-layer references صَريحَة).
6. تَحَقَّق من §7 (لا hidden globals، لا comment-only invariants).
7. تَحَقَّق من §8 (لا technology choices بدون ضَرورَة).
8. تَقديم للمُستَخدِم.
9. اعتِماد صَريح.
10. الانتِقال للطبقة التالية.
```

**لا طبقة `future/` تُكتَمَل بدون §9.**

---

## 10. التَرتيب الهَرَمي عند الخِلاف (Source-of-Truth Hierarchy)

> **Clarified by BIR-MAJOR-006 reconciliation (Batch 19H, 2026-05-07)**: the previous numbering placed Acceptance Criteria above Manifest, which contradicted §1 + §6's "Manifest يَحسِم ownership" / "Manifest يَعلو" rules. The corrected hierarchy below explicitly scopes **what each tier decides**: Manifest is **authoritative for ownership and cross-layer governance**; Acceptance Criteria is **authoritative for in-layer behavioral verification (does THIS layer's design pass its own tests?) — but cannot override Manifest ownership decisions**. The two operate in different domains and do not actually conflict; the ambiguity was wording, not substance.

### 10.1 The two domains of authority

| Domain | What's decided | Authoritative source |
|--------|----------------|------------------------|
| **Cross-layer governance** (ownership, cross-layer invariants, layer boundaries, anti-patterns, marker conventions, dependency direction) | "Who owns X?" / "Is Y a forbidden pattern?" / "Can layer A consume layer B?" | **`00_FUTURE_OWNERSHIP_MANIFEST.md`** (Manifest) — top of governance chain. Cannot be overridden by any layer's local decisions. |
| **In-layer behavioral verification** (does THIS layer's `future/` design preserve its own current-state behaviors? Does it satisfy its own contracts? Does it pass its own tests?) | "Does layer X's design pass its own acceptance tests?" / "Are layer X's invariants from preservation summary preserved?" | **Layer's own Acceptance Criteria** (§4.5) — top of in-layer verification chain. Cannot override Manifest ownership. |

These two domains do not actually conflict. A layer's Acceptance Criteria says "this design preserves these behaviors and satisfies these tests"; the Manifest says "this layer owns X". The Acceptance Criteria CANNOT change "who owns X" — only Manifest can.

### 10.2 Source-of-truth hierarchy (canonical, post-Batch-19H)

When reading or writing a `future/` design and there's apparent contradiction:

**Tier 1 — Cross-layer governance (ownership / boundaries / anti-patterns / cross-layer invariants)**:
1. **`00_FUTURE_OWNERSHIP_MANIFEST.md`** (Manifest) — **authoritative for ownership decisions**, cross-layer invariants (§5), anti-patterns (§6), marker conventions (§8). Per §6 of this Architecture Rules file: "Manifest يَعلو" (Manifest overrides). No layer's local design can override Manifest ownership; instead, propose a Manifest amendment first (§6 line 124).
2. **This file (`00_FUTURE_ARCHITECTURE_RULES.md`)** — authoritative for the rules every `future/` report must follow (5 mandatory sections, dependency direction, forbidden direct calls). Subordinate to Manifest on ownership questions.
3. **`00_INITIAL_LAYER_MAP.md`** — authoritative for layer responsibilities + Closed by Default. Subordinate to Manifest on ownership.
4. **`00_FUTURE_PLATFORM_CHARTER.md`** + **`00_FUTURE_OBSERVABILITY_CHARTER.md`** — when present, authoritative for cross-layer platform / observability contracts. Subordinate to Manifest on ownership.

**Tier 2 — In-layer behavioral verification**:
5. **Layer's own Acceptance Criteria** (§4.5 of this file) — authoritative for verifying THIS layer's design passes its own behavioral tests + invariant preservation tests. **Cannot override Tier 1.** Cannot change ownership; cannot weaken cross-layer invariants; cannot violate dependency direction.
6. **`current/` preservation summaries** (last numbered file per layer, e.g., `02_database/current/29_database_current_preservation_summary.md`) — authoritative for "what current behaviors must be preserved by future". Feeds Tier 2 acceptance tests.

**Tier 3 — Philosophical / contextual**:
7. **`IDEA.md`** — authoritative for project philosophy + intent. Subordinate to all governance tiers; consulted when Tier 1+2 are silent.

### 10.3 Tie-breaking rules

- **Conflict between Tier 1 sources** (e.g., Manifest vs Architecture Rules): Manifest wins. Architecture Rules + Layer Map + Charters describe HOW to comply; Manifest decides WHO owns WHAT. Architecture Rules text that contradicts Manifest is treated as a defect to fix in Architecture Rules, not a license to deviate from Manifest.
- **Conflict between Tier 2 sources** (e.g., Layer Acceptance Criteria vs preservation summary): preservation summary wins on "what behavior must be preserved"; Acceptance Criteria wins on "how do we test that the design preserves it" (operationalizes the preservation requirement).
- **Conflict between Tier 1 and Tier 2** (e.g., a layer's Acceptance Criteria appears to require ownership different from Manifest): Tier 1 wins. Re-author the layer's Acceptance Criteria to align with Manifest. If the layer genuinely needs different ownership, propose Manifest amendment first (per §6 of this file).
- **Silence in higher tiers**: fall through to lower tiers. If Manifest doesn't address the question, consult Architecture Rules; if Architecture Rules doesn't address, consult Layer Map; etc.

### 10.4 Worked examples

**Example A — Layer X says "we own Y" but Manifest §4 says Layer Z owns Y**:
- Tier 1 wins. Layer X's claim is rejected. Either Layer X reframes its design to consume Y from Layer Z via contract, OR proposes Manifest amendment first (§6 line 124).

**Example B — Layer X's Acceptance Criteria includes a test "X publishes event E"; Manifest's Single-Owner Rule says only Layer Z publishes E**:
- Tier 1 wins. Test must be reframed to "X consumes/subscribes to event E" or removed.

**Example C — Layer X's preservation summary says "behavior B must be preserved"; X's Acceptance Criteria has no test for B**:
- Tier 2 internal conflict. Preservation summary wins. Layer X's Acceptance Criteria must be extended to include a test for B.

**Example D — Architecture Rules §3 forbidden-direct-calls table doesn't list a specific call; layer wants to make that call**:
- Silence is permission to consult lower tiers. But the call must still satisfy §2 dependency direction + Manifest's §4 ownership boundaries. If consistent with both, the call is permitted; if inconsistent, the call is forbidden even though the table doesn't list it explicitly (the table enumerates known violations, not all possible ones).

---

## 11. Closure

> **هذا الملف لا يَفتَح `future/`.**
> **هذا الملف يُحَدِّد القَواعِد التي يَلتَزِم بها كل تَقرير `future/`.**
> **بَعد اعتِماد المُستَخدِم لِهذا الملف، يَجوز بَدء أَوَّل `[layer]/future/`** حَسَب الترتيب في `Manifest §9`.

### 11.1 Checklist قَبل بَدء أَوَّل `future/`

- [ ] قُرِئ `IDEA.md` + `00_INITIAL_LAYER_MAP.md`.
- [ ] قُرِئ `00_current_quality_review.md`.
- [ ] قُرِئ + اعتُمِد `00_FUTURE_OWNERSHIP_MANIFEST.md`.
- [ ] قُرِئ + اعتُمِد هذا الملف (`00_FUTURE_ARCHITECTURE_RULES.md`).
- [ ] الطبقة الأَوَّلى مُحَدَّدَة (مَبدئياً: 02_database أو 06_configuration_and_identity حَسَب Manifest §9).

كل نَعَم → ابدأ `[layer]/future/`.
أَيّ لا → اِسد الفَجوَة قَبل البَدء.

---

> **`future/` لا يَبدَأ تِلقائياً بَعد إِنشاء هذا الملف. يَنتَظِر اعتِماد المُستَخدِم الصَريح.**
