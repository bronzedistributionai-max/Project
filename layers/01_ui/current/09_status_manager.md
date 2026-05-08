# 09 — Status Manager Window

## 1. الغرض

`ui/status_manager.py` (340 سطر) — CRUD UI لـ `status_types` table.

## 2. الفكرة الأساسية

window مَخصَّصة لإضافة / تَعديل / حذف الـ status types (Ongoing، CLOSED، N/A، Registered + custom). تُفتَح من Settings Window.

## 3. السلوكيات الموجودة

### 3.1 List + Add + Edit + Delete

- scroll area مع كل statuses.
- "+ Add Status" button → inline form.
- per-row: edit name، color، is_monitored، sort_order.
- per-row: delete (مع FK protection).

### 3.2 Color picker

`QColorDialog.getColor` → hex string → `status_db.update(color_hex=...)`.

### 3.3 Monitored toggle

`QCheckBox`: `is_monitored=1` يَعني cases بهذه status تَستحق notifications.

### 3.4 Empty state

لو `status_db.get_all()` فارغ:
- icon 🏷️ + "No status types defined".
- زر Add أكبر.

## 4. القواعد والضمانات

### 4.1 Default 4 statuses
عند first run، `status_db.insert_defaults` يَضع: Ongoing (monitored)، CLOSED، N/A، Registered. هذا الـ window يَعرضها كبداية.

### 4.2 Case-insensitive uniqueness (v14a + COLLATE NOCASE)
"ongoing" و "Ongoing" يُعتبَران نفس الـ name. UI يَكشف الـ duplicate قبل save (`status_db.get_by_name(LOWER)`).

### 4.3 FK-protected delete
عند delete:
- `status_db.delete(id)` يَفحص live + soft-deleted cases.
- لو live > 0: error "X live cases use this status — re-assign first".
- لو tombstone > 0: error "Retry after 30-day purge".

### 4.4 STATUSES_CHANGED event
بعد add/update/delete، `status_db._publish_statuses_changed()` → كل windows دروب تُحَدِّث their dropdowns.

## 5. الحالات الخاصة والـ edge cases

### 5.1 Color invalid
`color_hex` يَجب match `#RRGGBB`. UI يَفحص قبل save.

### 5.2 Empty name
rejected (`'Status name cannot be empty'`).

### 5.3 sort_order conflicts
لو two statuses بـ نفس sort_order، لا error — display ordering يَختار one arbitrarily.

### 5.4 Default monitor=1
كل status جديد monitored بـ default. user يُلغي tickbox لو لا يُريد notifications.

## 6. المشاكل أو التعقيدات

### 6.1 لا bulk operations
لا "delete multiple" أو "reorder via drag-drop".

### 6.2 sort_order = manual integer
user يَدخل رقم. لا UI sortable list.

### 6.3 لا preview
color preview صغير. user قد لا يَرى أنّ الـ contrast سيء على cells.

## 7. الكسور الحدودية

- يَستورد `from modules import status_db` — UI ↔ Repository (مماثل لباقي UI).
- يَستورد `from ui import theme`، `from ui.base_window import BaseWindow` — clean.

## 8. الدليل المختصر

- الملف: `ui/status_manager.py` (340 سطر).
- Class: `StatusManager(BaseWindow)`.
- Methods: `_build_ui`، `_load_statuses`، `_on_add`، `_on_save_row`، `_on_delete_row`، `_on_pick_color`.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **FK-protected delete** مع split count (live vs tombstone).
- **Case-insensitive uniqueness** للـ status names.
- **STATUSES_CHANGED broadcast** بعد mutations.
- **Default 4 statuses** على first run (default monitored=Ongoing فقط).
- **Color hex validation**.

### 9.2 ما لا يَجب نسخه
- inline scroll-area + manual relayout — قد يَكون reactive list.
- manual sort_order entry — drag-and-drop ordering أوضح.

### 9.3 الـ open questions
- bulk operations؟
- color contrast preview على sample row؟
- sort by drag-and-drop؟
- import/export الـ statuses (لـ deployment templates)؟
