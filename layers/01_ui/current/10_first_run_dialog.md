# 10 — First Run Dialog (Wizard)

## 1. الغرض

`ui/first_run_dialog.py` (1,117 سطر) — wizard أول-تشغيل يَظهر عندما `app_config.json` مَفقود + يُمكن إعادة فتحه من tray menu لاحقاً.

## 2. الفكرة الأساسية

النـTاسم الأول للتطبيق يَطلب قرارات critical: standalone أم server أم client؟ port؟ shared folder؟ invite code؟ — wizard متعدد-الصفحات يَجمَع كل ذلك في تَدفُّق واحد.

## 3. السلوكيات الموجودة

### 3.1 4 صفحات (QWizardPage)

1. **Welcome** — mission statement + 3 key features.
2. **Role** — radio buttons: standalone / server / client.
3. **Sample Data** — optional DEMO_ dataset (فقط standalone/server، client يُتجاوز).
4. **Summary** — review قبل save.

### 3.2 Test Connection probe (`probe_health`)

في client mode، user يَدخل host + port + token. زر "Test Connection":
- `probe_health(host, port, token)` يُحاول HTTPS أولاً، fallback إلى HTTP.
- `verify=False` (الـ wizard لم يُسَجِّل cert pin بعد).
- يَكشف server reachability + token صحيح.

### 3.3 Discovery (LAN broadcast)

زر "Discover Servers" في client page:
- يَستخدم `lan_discovery.discover()`.
- يَعرض list من المسؤوليات الـ servers الموجودة.
- selection → fills host + port.

### 3.4 F-012 — UNC paths from validated host

```python
def _client_unc_paths_from_host(host):
    return (
        rf'\\{host}\TMFiles\case_files',
        rf'\\{host}\TMFiles\_staging',
    )
```

> **Critical security**: UNC paths derive من `host` فقط، **never** من `chosen.get('hostname')` في discovery reply.
>
> **سيناريو الكسر pre-fix**: attacker يُرسل forged UDP discovery reply مع `hostname` مزوَّر. RPC يَستخدم `host` (validated عبر /health + token)، لكن SMB كان يَستخدم `hostname` المُزَوَّر → split-brain "RPC شرعي + SMB إلى attacker".
>
> **post-fix**: SMB UNCs from same `host` validated by /health.

### 3.5 Save config

عند Finish:
- `FirstRunDialog.write_config(...)` → atomic write لـ `app_config.json`.
- DPAPI-encrypted token.
- TLS fingerprint (للـ client).
- invite consumed (للـ client).

### 3.6 Sample data load

في standalone/server بعد config save:
- "Load Sample Data" checkbox.
- لو نَعم → load DEMO dataset (cases + statuses).
- يُتجاوز في client mode (لا local DB).

## 4. القواعد والضمانات

### 4.1 client mode يَتطلَّب server reachable
- Test Connection يَجب أن يَنجح قبل المتابعة من client page.
- لو فشل، Next button مُعَطَّل.

### 4.2 F-012 SMB security invariant
SMB UNCs **never** from discovery's `hostname`. دائماً من `host` المُتَحَقَّق منه.

### 4.3 invite codes single-use
الـ token يَأتي من invite. server يَستهلك الـ invite عند first /health مع token.

### 4.4 atomic config write
write إلى temp + rename → لا partial config في cases of crash mid-write.

### 4.5 HTTPS-first probe
`probe_health` يُحاول HTTPS قبل HTTP. السبب: F-26 جعل `tls_required=True` default → fresh server installs على HTTPS.

### 4.6 wizard re-openable
من tray menu "Welcome Wizard". لو user يَختار role مختلف عن الحالي → restart prompt (MAIN-16).

## 5. الحالات الخاصة والـ edge cases

### 5.1 client + sample data
الـ checkbox unchecked auto + disabled في client mode.

### 5.2 server port collision
لو user يُدخل port مَحجوز، الـ binding يَفشل في startup. wizard لا يَفحص قبل (يَفحص فقط لو user اختبر discovery).

### 5.3 cancel mid-wizard
user يُغلق wizard بدون Finish:
- `app_config.json` لا يُكتَب.
- main يَعتبره "user picked standalone implicitly" أو yes-cancel (MAIN-12).

### 5.4 invalid invite code
detected عند Test Connection (server يَرفض الـ token). UI يَعرض "Invalid invite or expired".

### 5.5 host containing special chars
RPC client يَتعامل (resolve_endpoint)، لكن SMB UNCs قد تَفشل. لا UI validation.

## 6. المشاكل أو التعقيدات

### 6.1 الحجم: 1,117 سطر
QWizard + 4 pages + probe + discovery + config write + sample data — كل في ملف واحد.

### 6.2 probe_health متعدد المحاولات
HTTPS، HTTP، error parsing معقد. logic يَتطلَّب test coverage جيدة (`tests/test_first_run_dialog_probe_health.py`).

### 6.3 Discovery UDP broadcast بدون authentication
`lan_discovery` يَستخدم UDP broadcast. spoofing trivial — F-012 يُخفِّف لكن discovery نفسها لا تَزال vulnerable لـ DOS.

### 6.4 inline UNC string formatting
`rf'\\{host}\TMFiles\...'` — لو host fishy (e.g. `..\..\sneaky`)، path traversal محتمل. ربما يَحتاج validation أوسع.

## 7. الكسور الحدودية

- يَستورد `from utils.app_config import APP_VERSION` — Configuration & Identity.
- يَستورد `from utils.helpers import BASE_DIR` — Cross-cutting.
- يَستورد `import requests` — direct HTTP لـ probe.
- لا يَستورد cases_db أو domain — clean.

> **ملاحظة**: probe_health يَنتمي مفهومياً لـ Communication layer لكنه في UI. مَقصود لتجنب dependency cycle (Communication غير مُهَيَّأة قبل wizard).

## 8. الدليل المختصر

- الملف: `ui/first_run_dialog.py` (1,117 سطر).
- Class: `FirstRunDialog(QWizard)` + 4 page classes.
- Functions: `probe_health`، `_client_unc_paths_from_host`، `FirstRunDialog.write_config` (static).
- Markers: R3-4، Patch 1 #19، F-012، F-26، MAIN-16، MAIN-12، Wizard-bug fix 2026-04-20.

## 9. ملاحظات للمستقبل

### 9.1 ما يَجب نقله (الضمان)
- **HTTPS-first probe** مع HTTP fallback.
- **F-012 invariant**: SMB UNCs من validated host فقط.
- **Atomic config write**.
- **Single-use invite consumption**.
- **Reachability validation** قبل client commits.
- **Re-openable wizard** للـ role changes (مع restart prompt).
- **Sample data optional + scope-aware**.
- **Discovery as convenience، not authority**: discovery reply لا يَحلّ محل user-provided host.

### 9.2 ما لا يَجب نسخه (التنفيذ)
- `QWizard` API (Qt-specific) — قد يَكون multi-step form في framework أخر.
- direct `requests.get` في الـ wizard — قد يَكون عبر Communication layer.
- UDP broadcast discovery بدون authentication — يَستحق إعادة نظر.
- inline UNC string formatting بدون path validation.

### 9.3 الـ open questions
- discovery authentication (signed replies؟)
- pre-flight port check قبل Finish؟
- multi-server selection (failover hints)؟
- wizard لا يَدعم Edit الحالي — كل تَغيير = re-wizard كامل.
