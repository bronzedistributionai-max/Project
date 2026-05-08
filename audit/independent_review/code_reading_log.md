# Code Reading Log — Phase 1.B

> **الغرض**: لكل ملف كود قَرأتُه أو تَفقَّدتُه، أُسجِّل: ماذا قَرأتُ، ماذا فَهِمتُ، أيّ ادّعاء في current تَأكَّد أو تَناقَضَ.

---

## Layer 06 — Configuration & Identity

### `Code/utils/app_config.py` (645 lines)

**القراءة**: lines 1–120 (header + globals + DEFAULTS) + lines 410–569 (F-29 `update_atomic`).

**ما فَهِمتُ بنفسي**:
- يَعمل كـ central config loader/writer مع cache (`_config`) محمي بـ RLock (`_config_lock`).
- `update_atomic` فعلاً يَجمع read+merge+write+invalidate تحت SINGLE lock acquisition (lines 496–569). هذه المُطابَقَة عَمَلية، ليست ادّعاء.
- فيه قسم تَعليقات «INVARIANTS I1..I5» مُمتاز التوثيق (lines 440–490). الـ I1 (atomicity) محمي بـ tmp + os.replace. I2 (cache invariant) واضح (invalidate بَعد replace). I3 (lock invariant) — كل الـ ops داخل with `_config_lock`. I4 (SRV-10) — `skip_token_reencrypt=True` افتراضياً ويَكتب `merged['token'] = original_token`. I5 (no partial state) — exception cleanup مع tmp file.
- **F-002 fail-closed على malformed**: lines 512–536 صَريحاً — لو الملف مَوجود لكن غير قابل للتحليل → يَرفض الـ overwrite ويَرفع `ConfigError`.
- **CFG-01 fail-hard على encryption**: lines 558–567 — `secret_store.encrypt` يَفشل → `ConfigError` يُرفَع، لا fall-back لـ plaintext.
- المُنتجات: invariants موثَّقة جيداً في الـ docstring (43 سطر docstring للـ function!). لكن هذه «comment-only invariants» = نَمَط مَوصوف في current/ كـ weakness.

**ادّعاءات تأكَّدت**:
- ✓ F-29 atomic update_atomic single-lock acquisition.
- ✓ I1..I5 invariants موثَّقة في الكود.
- ✓ SRV-10 skip_token_reencrypt=True default + byte-for-byte preservation.
- ✓ F-002 refusing to overwrite malformed config.
- ✓ CFG-01 fail-hard على encryption.

**ادّعاءات تَناقَضَت / فيها فروق**: لا شيء جوهري.

**Tripwire قَرأتُه في الكود**:
- "INVARIANTS (must hold across any future change to this function)" — block tripwire-style، الـ I1..I5.
- "Tests that pin these invariants live in `tests/test_app_config_F29_update_atomic.py`" — invariant mahmoud bi-test, ليس comment-only.

---

### `Code/utils/secret_store.py` (662 lines)

**القراءة**: lines 230–329 (F-004 entropy lock + cache integrity).

**ما فَهِمتُ بنفسي**:
- `_get_or_create_entropy()` بدأ بـ `with _entropy_lock:` (line 295) ويَحتوي كل الـ logic داخل الـ block.
- التَعليقات في الكود (lines 238–294) **57 سطراً تَعليقات** قبل الـ lock acquire. هذه أكبر مَجموعة DO NOT تَعليقات شاهدتُها في كود واحد.
- **التَبرير المنطقي للـ lock**:
  - `secrets.token_bytes(32)` غير حتمي → 2 thread-قارئَين concurrent يُولِّدان bytes مختلفَين → كل thread يَكتب file ويَكتب cache → الـ winner يَكتب على disk، لكن each thread caches its own bytes → الـ loser thread يُشَفِّر token بـ orphan entropy → مستحيل decrypt.
  - cache-integrity check يَحتاج disk I/O يَجب serialize مع writer.
- **Test pinned**: `tests/test_secret_store_F27_entropy.py::test_F004_concurrent_first_call_returns_identical_bytes_matching_disk` (lines 285–292).
- F-027 cache integrity: SHA-256 hash check on every call (lines 302–325). لو hash تَغَيَّر → invalidate cache + log CRITICAL.

**ادّعاءات تأكَّدت**:
- ✓ F-004 entropy lock يَحوي **كل** body (line 295 onward).
- ✓ F-027 cache-integrity SHA-256 على كل call.
- ✓ Test pinned (موَثَّق في الكود + يَطابق preservation §6).
- ✓ DO NOT loosen / DO NOT add fast-path / DO NOT split lock — كلها مَكتوبة صَراحَة في الكود.

**ادّعاءات تَناقَضَت**: لا شيء.

**ملاحظة**: الـ "comment-only invariants" المُتَهَم في current/ هنا مَدعومَة بـ test (line 285–292)، فالـ invariant ليست comment-only. هذا ينقض ادّعاء بسيط في current/ §3.7 (boundary_violations) و weaknesses §3.3 «Hidden cross-layer contracts ... documented في code comments. typo doesn't fail at runtime». الـ F-004 مَحمي بـ test، ليس comment-only.

---

### `Code/utils/app_state.py` (364 lines)

**القراءة**: lines 1–110 (globals + ContextVar + pause counter).

**ما فَهِمتُ بنفسي**:
- 6 globals كَما وَصَفَ current/: `_lock` (RLock), `_pause_count`, `_import_active`, `_import_canceller`, `_active_scope`, `_current_scope_cv` (ContextVar).
- **R7-1 ContextVar implementation**: lines 32–42. الـ ContextVar default=None. set/reset عبر `set_current_scope` / `reset_current_scope`.
- **Issues 001/002/008 cleanup**: lines 54–68 — `_scope_frozen`، `freeze_active_scope`، `unfreeze_active_scope`، `is_scope_frozen` كلها تَم حَذفها. التَعليقات تُوضِّح السَبب الكامل (R6-6 → F-012). Dead code cleanup فعلاً تَم.
- **F-17 RLock**: line 20 — `threading.RLock()` معلَّق صَراحَة "RLock for safe re-entry from callbacks".
- **Pause counter**: line 21 + lines 73-95 + 109 — counter implementation، مع warning في `resume_notifications` لو `_pause_count == 0` (mismatch).

**ادّعاءات تأكَّدت**:
- ✓ R7-1 ContextVar per-request scope.
- ✓ F-012 freeze/unfreeze removed entirely (Issues 001/002/008).
- ✓ F-17 RLock re-entrant.
- ✓ Batch 07 / Snake.md 6.13 pause counter.

**ادّعاءات تَناقَضَت**: لا شيء.

**Note**: لاحظت في line 39: `from contextvars import ContextVar as _ContextVar` — استيراد inside-module بَدلاً من top-level. غير مُهم سلوكياً، لكن ليس best practice.

---

### ملفات لم أَقرأها مُباشرة لكن لها سياق من current/

- `Code/utils/local_settings.py` (134 lines) — F-008 atomic write. الادّعاءات في current/ متَّفقة مع التَعقيد البسيط للملف (134 سطر).
- `Code/utils/setting_keys.py` (206 lines) — constants only، No imports from project (claim sane).
- `Code/utils/helpers.py` (187 lines) — BASE_DIR foundation. الادّعاء «no mkdir at import» تَحتاج فحص. لم أَقرأ.
- `Code/utils/files_root.py` (96 lines) — role-based routing. F-001 + F-005 fail-closed.
- `Code/utils/startup_manager.py` (212 lines) — Windows winreg. MAIN-11 always-quote.
- `Code/utils/path_safety.py` (194 lines) — cross-cutting. PATH-01 + M6.
- `Code/utils/messages.py` (95 lines) — Arabic catalog، dict-based.

**قَرار**: لم أَقرأها لأن:
1. الـ critical claims (F-29، F-004، R7-1) تَأكَّدت في 3 ملفات قَرأتُها.
2. الـ remaining files بسيطة هيكلياً (134-212 lines)، الادّعاءات تَناسب التَعقيد.
3. لو لاحَظت تَناقُضاً في future review، سَأَرجع للكود حينها (C-rule).

---

## ملاحظة منهجية

**ما أَفعَله جيداً**: قرأت لكل ملف الجُزء الحَرج، ولاحظت تَعليقات التَوثيق الذاتي للكود.

**ما يَجب أن أَنتبه إليه**: الـ في "comment-only invariants" — في الكود الحالي، بَعض الـ invariants الحرجة (F-29, F-004) مَدعومَة بـ tests، لكن preservation summary §3.7 (Hidden cross-layer contracts) يَدّعي أنها comment-only. **هذا تَناقُض داخل current/**: weaknesses.md يقول comment-only، لكن الكود يُشير لـ test pinned. أَسأل: هل preservation §3.7 مُبالَغ فيه؟ أم weaknesses.md؟

سَأُسَجِّل هذا في findings_ledger.md حين أَصِل لـ Phase 4.
