# New Findings Index

> اكتِشافات أَثناء التَنفيذ لم تَذكُرها governance / blueprints / baselines.
> كل finding = ظاهَرَة + impact + recommended action + decision needed.

---

## القاعِدَة

كل finding يَحوي:
1. **الـ phenomenon** الفعلي (ما حَدَث).
2. **Evidence** (file:line + reproducible test).
3. **Impact** (ما الذي يَتَأَثَّر).
4. **Source check** (هل governance/blueprints يَذكُرون شيئاً مُتَعَلِّقاً).
5. **Recommended action** (لكن **لا قَرار** — قَرار = `user_overrides/` لاحقاً).

---

## Findings

| # | Finding | Phase | Severity | الحالة |
|---|---------|-------|----------|--------|
| 01 | [Python 3.13 not installed locally — required by A1 baseline](01_python313_missing.md) | 0 | ~~BLOCKER~~ | 🟢 **RESOLVED 2026-05-07** (Option A: Python 3.13.13 installed) |
| 02 | [TW-06 (F-039 1970 false-positive) — UX policy](02_tw06_f039_ux_policy.md) | 5 | ~~BLOCKER~~ | 🟢 **RESOLVED 2026-05-08** (Option A: BL emits typed warning; user keeps the choice) |
| 03 | [Phase 6 Configuration extension required for BL Policies](03_phase6_configuration_extension_for_bl_policies.md) | 6 | Phase 6 prerequisite | 🟡 **OPEN — Phase 6 prerequisite** (not a Phase 5 blocker) |

---

> **آخر تحديث**: 2026-05-08.
