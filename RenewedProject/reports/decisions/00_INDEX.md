# Decisions Index

> القرارات الموَثَّقَة في المشروع.

---

## المُجَلَّدات

| # | المُجَلَّد | الغَرَض | فهرس |
|---|----------|---------|-------|
| 1 | `baseline/` | baseline tooling + version pins (25 قرار في 10 مجموعات) | [→ baseline/00_INDEX.md](baseline/00_INDEX.md) |
| 2 | `manifest_closures/` | إغلاقات Manifest §7.1 open questions (4 closures) | [→ manifest_closures/00_INDEX.md](manifest_closures/00_INDEX.md) |
| 3 | `user_overrides/` | قرارات تَجاوُز / موافَقَة من المستخدم على inferences أَو ادعاءات (2 overrides) | [→ user_overrides/00_INDEX.md](user_overrides/00_INDEX.md) |
| 4 | `new_findings/` | اكتِشافات أَثناء التَنفيذ لم تَذكُرها governance / blueprints / baselines | [→ new_findings/00_INDEX.md](new_findings/00_INDEX.md) |
| 5 | `implementation_details/` | قَرارات implementation صَغيرة لا تُخالف أَيّ قاعِدَة | [→ implementation_details/00_INDEX.md](implementation_details/00_INDEX.md) |

---

## القَواعد

1. **كل قرار في ملف صغير منفصل** (~50-150 سطر max).
2. **كل ملف قابل للتتبع** إلى مَصدَره (المستخدم + future docs الـ relevant).
3. **الـ INDEX يُحَدَّث** عند إِضافَة كل قرار جديد.
4. **التاريخ** مُسَجَّل في كل ملف.
5. **user_override** يَعلو على implicit inference، لكن **لا يَعلو على Manifest Tier 1** (per Architecture Rules §10.3).

---

> **آخر تحديث**: 2026-05-07.
