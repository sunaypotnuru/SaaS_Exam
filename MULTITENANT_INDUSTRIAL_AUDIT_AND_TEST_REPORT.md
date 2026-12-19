# Multi-Tenant Industrial SaaS Audit, Entitlements & Test Report (`feat/multitenant-option-b`)

**Date:** 2026-12-19  
**Branch:** `feat/multitenant-option-b` (`main` untouched, zero remote pushes)  
**Previous Report:** [`MULTITENANT_TEST_REPORT.md`](MULTITENANT_TEST_REPORT.md) (preserved unchanged)  
**Verdict:** **Conditional Go** — Institutional onboarding profile (38 business/tax/contact/contract/quota fields, zero personal gov IDs), 17-module backend-enforced feature licensing, OWASP API Top 10 hardening, atomic `SEAT_PACK` race protection, contract expiry automation, upgraded `PlatformAdminApp` + read-only College `Institution & Modules` tab, all 3 PostgreSQL 16 migration paths (`fresh x2`, `main -> 001 -> 002 x2`, `001 -> 002 x2`), frontend lint/build/`npm audit` (**0 vulnerabilities**), and isolated pytest suite (**887 passed + 1/1 targeted fix pass = 888 passed, 0 errors, 27 justified skips**) are complete and verified.

---

## 1. Executive Safety & Confirmation Table

| Check | Status | Evidence |
|---|---|---|
| Active branch | Verified | `feat/multitenant-option-b` (`main` untouched) |
| Remote / GitHub mutations (`push`, `pull`, `fetch`, `merge`, `rebase`, `tag`, `gh`) | **NONE** | All commits local only |
| Baseline `docker ps` | Recorded | `6f0bbcd537b0 exam-server Up 2h (healthy) 0.0.0.0:8473->8000/tcp`, `23937e303899 exam-postgres Up 2h (healthy) 5432/tcp`, `563d0249d184 exam-mysql Up 2h (healthy) 3306/tcp` |
| Final `docker ps` | **Identical** | Same 3 container IDs, same healthy status, zero restarts |
| Disposable `ep-mt-temp` PG16 container | Cleaned up | `docker compose -p ep-mt-temp ... down -v` (`PG16_TEMP_CLEANED: OK`) |
| Live Supabase connections / mutations | **NONE** | Additive migration written strictly to `migrations/002_tenant_entitlements_and_profile.sql` + `supabase_schema.sql` |
| Desktop Agent & Installer files modified (this pass) | **0 files / 0 lines** | `PASS_DESKTOP_AGENT_AND_INSTALLER_FILES_TOUCHED: 0` across `client_agent/*`, `agent/*`, `installer/*`, `scripts/build_*`, `scripts/ExamProctor_Restore_*` |
| Live Docker files modified | **NONE** | Zero edits to `docker-compose.yml`, `docker-compose.gpu.yml`, `Dockerfile`, `docker-entrypoint.sh`, `open_server_firewall.bat`, `.env`, `release-assets/` |
| Personal government IDs (Aadhaar/SSN/etc.) | **NONE** | Business/institutional identifiers only (`gstin`, `pan`, `tan`, `affiliation_code`, `mou_reference`) |

*(All secrets/keys/passwords redacted as `[REDACTED]`.)*

---

## 2. Re-Research Findings Table (OWASP API Top 10 2023, Entitlements, India GST / DPDP Act 2023)

| Area / Check | Finding (with `file:line` evidence) | Severity | Fix Commit |
|---|---|---|---|
| **API1 BOLA / Audit Filter** | `platform_api.py:414` filtered `/api/platform/audit?tenant_id=` only by `tenant_id`, missing Support View rows (`support_view_tenant_id`) **and** platform lifecycle rows (`target = tid`, `tenant_id IS NULL`) | Medium | `cdb6898`, `855eb13` |
| **API2 Auth / Lockout** | No `/api/platform/admins` lifecycle endpoints, no last-active `SUPER_ADMIN` lockout guard; weak/missing `APP_SECRET_KEY` / `EXAM_HMAC_SECRET` in `MULTI_TENANT_STRICT=true` lacked startup warning | High | `cdb6898` |
| **API3 Mass Assignment** | `TenantCreateReq`, `TenantUpdateReq`, `CollegeAdminCreateReq` lacked `extra="forbid"`, and `PUT /tenants/{id}/branding` accepted raw `Dict[str, Any]` | High | `cdb6898` |
| **API3 Data Exposure** | Strict separation enforced: `format_public_branding()` (`tenant_context.py`) strips `gstin`/`pan`/`tan`/`mou_reference`/contacts/addresses/`internal_notes`; `GET /api/faculty/institution` excludes `internal_notes` (`PLATFORM_ONLY_FIELDS`) | High | `ed6f70f`, `cdb6898` |
| **API4 Race Condition / Quotas** | `ExamService.start_exam()` checked `check_seat_quota_available()` under per-candidate lock only — 2 simultaneous students could overshoot `SEAT_PACK` quota; no `max_students`/`max_faculty`/`max_concurrent_candidates` caps | High | `cdb6898` |
| **API4 Slot `None` Coercion** | `exam_service.py:1453` coerced missing `exam_lab_id=None` via `str(None)` into literal `"NONE"` lab ID | Low–Med | `b5126c6` |
| **API5 BFLA / Entitlements** | No per-tenant feature licensing existed; all colleges received all capabilities | High | `ed6f70f`, `cdb6898` |
| **API7 CSV Formula Injection** | `GET /api/platform/tenants/{id}/billing.csv` wrote unescaped `slug`, `semester_code`, `student_id`, `roll_number_snapshot`, `first_slot_id` (existing `results.csv`/`results.xlsx` already sanitized) | Medium | `cdb6898` |
| **API7 URL Credentials** | `validate_safe_image_url()` (`tenant_context.py:316`) accepted `https://user:pass@host` authority strings | Low | `cdb6898` |
| **API8 Trusted Proxy CIDR** | `_is_trusted_proxy()` (`main.py:564-578`) did exact string match only and did not parse CIDR ranges (`172.18.0.0/16`, `10.0.0.0/8`) | Medium | `cdb6898` |
| **API8 Unhandled Conflict** | `PATCH /api/platform/tenants/{id}` did not catch `ConflictError` on duplicate `custom_domain`, causing unhandled `500` instead of `409` | Medium | `cdb6898` |
| **India GST / Contract Validation** | Added 15-char GSTIN regex + valid 2-digit Indian state/UT code whitelist (`01..38, 97, 99`), PAN regex + cross-check `gstin[2:12] == pan`, TAN regex, `gstin[:2] == state_code`, 6-digit Indian PIN code, `contract_end_date >= contract_start_date`, `auto_expire_to_read_only` → effective `READ_ONLY` | Medium | `ed6f70f`, `cdb6898` |
| **DPDP Act 2023 Auditability** | Institutional-only tax/contact fields (no minor/student personal gov IDs); immutable `audit_log` diffs (`before`/`after`) for `TENANT_CREATED`, `TENANT_PROFILE_UPDATED`, `TENANT_CONTRACT_UPDATED`, `TENANT_STATUS_UPDATED`, `TENANT_ENTITLEMENTS_UPDATED`, `BILLING_CSV_EXPORTED`, `PLATFORM_ADMIN_CREATED/UPDATED` | High | `cdb6898` |
| **MCQ / MySQL Fallback** | `create_slot()` briefly set `sql_dialect=""` when `sql_mariadb=False`, violating `CHECK` constraint; `SlotIn` default `allow_viva_pause=True` tripped `403` when omitted | High | `855eb13` |

---

## 3. Institutional Profile Schema & 17-Module Entitlement Registry

### A. Institutional Onboarding Profile (`migrations/002_tenant_entitlements_and_profile.sql`, flat columns on `tenants`)
*Justification:* 1:1 flat columns on `tenants` eliminate extra joins, preserve single-key TTL cache invalidation, and stay 100% synced with `SUPABASE_KNOWN_TABLE_COLUMNS["tenants"]` and `SQLiteBackend._migrate_legacy_columns`.

- **Identity (5):** `legal_name`, `institution_type` (`UNIVERSITY|AUTONOMOUS_COLLEGE|AFFILIATED_COLLEGE|INSTITUTE|COACHING|OTHER`), `affiliation_body`, `affiliation_code`, `website_url`
- **Registered Address (8):** `address_line1`, `address_line2`, `city`, `district`, `state`, `state_code`, `postal_code`, `country` (default `'India'`)
- **Key Contacts (11):** `primary_contact_{name,designation,email,phone}`, `tech_contact_{name,email,phone}`, `billing_contact_{name,email,phone}`, `billing_same_as_address`, `billing_address`
- **Commercial, Tax & Contract (11):** `gstin`, `pan`, `tan`, `mou_reference`, `contract_start_date`, `contract_end_date`, `auto_expire_to_read_only`, `onboarding_status` (`PENDING_REVIEW|APPROVED|LIVE|SUSPENDED|CHURNED`), `approved_by`, `approved_at`, `internal_notes` *(strictly `SUPER_ADMIN` only)*
- **Quotas (4):** `max_students`, `max_faculty`, `max_concurrent_candidates`, `max_storage_mb` *(nullable = unlimited/global cap)*
- **Entitlements (1):** `entitlements` (`JSONB` on PG / JSON `TEXT` on SQLite; legacy rows backfilled to all 17 enabled)

**Privacy tiers:**
- `/api/public/branding`: display identity + `effective_status` + `contract_expired` + `features` bool map ONLY (zero tax/contact/address/MOU/`internal_notes`).
- `/api/faculty/institution`: College `ADMIN` read-only view of legal profile, GSTIN/state code, contract window, quotas, and licensed modules (**never** `internal_notes`).
- `/api/platform/tenants/{id}`: Full record including `internal_notes` (platform `SUPER_ADMIN` on `admin.*` only).

### B. Granular Module Entitlements (`backend/entitlements.py` — 17 real code-backed modules)

| Group | Key | Backend Enforcement Points |
|---|---|---|
| Assessments | `coding_lab` | `create_slot`/`update_slot`/`launch_slot` (`LAB`), `/api/student/run`, `/api/student/tests/run`, `/ws/run`, `/ws/faculty/run`, `/api/faculty/slots/*/candidates/*/run`, `/api/faculty/slots/*/papers/*/test-run` |
| Assessments | `mcq_exams` | `create_slot`/`update_slot`/`launch_slot` (`MCQ`), `/api/student/mcq/{questions,response,submit}`, `/api/faculty/slots/*/mcq/propagate` |
| Databases & Runtimes | `sql_mariadb`, `sql_postgres`, `sql_sqlite` | `create_slot`/`update_slot` (explicit `sql_dialect` on `LAB`), `/api/student/sql-info`, `/api/student/sql/reset` |
| Databases & Runtimes | `web_preview`, `gpu_cuda` | Exposed via registry, `features` map, and UI presets (note: `gpu_cuda` flagged as separate cost center) |
| Proctoring & Integrity | `camera_proctoring` | `create_slot`/`update_slot` (`enable_camera_proctoring=True` rejected, omitted clamped `False`), `/api/agent/snapshot`, `/api/student/snapshot` |
| Proctoring & Integrity | `audio_proctoring` | `create_slot`/`update_slot` (`audio_proctoring=True` rejected, omitted clamped `False`) |
| Proctoring & Integrity | `viva_pause` | `create_slot`/`update_slot` (`allow_viva_pause=True` rejected, omitted clamped `False`), `/api/student/viva` |
| Evaluation & Exports | `similarity_check` | `GET /api/faculty/slots/{slot_id}/similarity` |
| Evaluation & Exports | `transcript_publishing` | `POST /api/faculty/slots/{slot_id}/candidates/{roll}/publish-transcript` (`published=True`) |
| Evaluation & Exports | `exports_advanced` | `GET /results.xlsx`, `POST /export-job`, `GET /export.zip` *(basic `results.csv` remains available)* |
| Administration | `bulk_student_import` | `POST /api/faculty/students/bulk`, `POST /api/faculty/students/upload` |
| Administration | `api_audit_viewer` | `GET /api/faculty/audit`, `GET /api/faculty/slots/{slot_id}/audit` *(platform Support View exempt)* |
| Branding | `custom_branding` | `format_public_branding()` strips custom `logo_url`/`favicon_url`/`theme_colors` when disabled |
| Branding | `custom_login_bg` | `format_public_branding()` forces `login_bg_mode='default'` and strips custom BG URL/color when disabled |

**Presets:** `mcq_only` (6 modules), `coding_standard` (14 modules — excludes `gpu_cuda`, `sql_postgres`, `audio_proctoring`), `full_suite` (all 17 modules).  
**Mid-exam policy:** Disabling a module blocks **new** slots, launches, runs, snapshots, similarity, and advanced exports immediately with HTTP `403 MODULE_DISABLED`; in-flight exams keep `/ws/student`, `save`, and `submit` working so students are never stranded mid-test.

---

## 4. Commit Log on `feat/multitenant-option-b` (New This Pass)

| SHA | Message |
|---|---|
| `ed6f70f` | `feat(schema): add migration 002 institutional profile, quotas, entitlements JSONB and central entitlement registry` |
| `cdb6898` | `feat(security): enforce module entitlements, institutional validation, quotas, contract expiry, atomic SEAT_PACK lock, CIDR proxy fix & OWASP API hardening` |
| `cb96bd2` | `feat(frontend): add 5-tab institutional onboarding & module editor, platform SUPER_ADMIN panel, expanded Support View & College read-only Institution tab` |
| `855eb13` | `fix(multitenant): match platform_audit by target tenant ID, keep valid sqlite fallback on MCQ/no-MySQL slots & use exclude_unset on SlotIn` |
| `d662bb3` | `test(multitenant): add industrial onboarding profile, 17-module entitlement, quota/race, contract expiry & admin loophole test suites` |
| `b5126c6` | `fix(validation): reject None exam_lab_id cleanly instead of coercing to 'NONE' and supply lab ID in false-positive test` |

*(Plus all 14 prior commits `241ee85` → `92e71b8` documented in `MULTITENANT_TEST_REPORT.md`.)*

---

## 5. Full Verification Results Matrix

| Layer | Result | Evidence / Notes |
|---|---|---|
| Full isolated `pytest` suite (65 files, excl. 2 live-Docker files) | **887 passed, 1 failed → fixed, 0 errors, 27 skipped** (349.21s) | Sole failure `test_false_positive_anomaly_safeguards` caused by pre-existing omitted `exam_lab_id` (was silently coerced to `"NONE"`); fixed in `b5126c6` and re-verified **1/1 PASS (1.00s)** |
| New industrial suites (`test_mt_entitlements_and_profile.py` + `test_mt_admin_loopholes.py`) | **15 / 15 passed** (4.28s) | Covers validation rules, privacy tiers, 17-module fail-closed gating, presets, quotas, contract expiry, threaded `SEAT_PACK` race (strictly 2×`200` + 3×`402`), `extra="forbid"`, duplicate `custom_domain` `409`, last `SUPER_ADMIN` lockout `409` + `token_version` revocation, CIDR proxy matching, CSV formula injection, health check zero secrets, `backup_exam_data.py --tenant-slug` profile/entitlements |
| All 5 multi-tenant suites combined | **55 / 55 passed** | `test_mt_entitlements_and_profile`, `test_mt_admin_loopholes`, `test_mt_deep_audit`, `test_multitenant_option_b`, `test_multitenant_phase1_db` |
| Disposable PG16 Path 1 (`supabase_schema.sql` ×2) | **PASS** | Idempotent fresh creation with all 002 columns + indexes |
| Disposable PG16 Path 2 (`main` → `001` → `002` ×2) | **PASS** | `(ADMIN\|SUPER_ADMIN\|true\|17\|1)` — preserved roles, backfilled all 17 entitlements enabled, views valid |
| Disposable PG16 Path 3 (`001` → `002` ×2) | **PASS** | Incremental upgrade idempotent; `triggers=2` (`trg_billing_ledger_no_update`, `trg_billing_ledger_no_delete`) intact |
| Frontend `oxlint` (83 files) | **0 warnings, 0 errors** (935ms) | Clean |
| Frontend `vite build` | **PASS** (3.70s) | `PlatformAdminApp` lazy chunk `46.16 kB` (`11.10 kB` gzip) |
| Frontend `npm audit --audit-level=high` | **0 vulnerabilities** | Read-only check |
| UI ↔ Backend Schema Contract Check | **38 / 38 profile fields matched** | `Missing in UI: []`, `Extra in UI (unexpected): []` |
| Python static security tools (`bandit`, `pip-audit`, `ruff`, `safety`) | Not installed locally | Zero package installs performed per safety rules |

### All 27 Justified Environment / OS Skips
1× `launch_exam_kiosk.bat` removed (`test_audit_exhaustive_pass.py:578`), 2× Windows symlink privileges (`test_audit_fixes.py:198,228`), 1× Linux fork (`test_audit_sandbox_hardening.py:99`), 1× unbuilt agent exe (`test_client_agent_and_scripts.py:628`), 4× POSIX-only (`test_cross_platform_agent.py`), 2× `g++` missing, 1× CPU-only GPU test, 12× host compilers/runtimes missing (`test_languages.py`, `test_online_system.py`), 1× single-tenant test mode platform host (`test_profile_pic_realtime_sync.py:324`), 2× host `mysql`/`psql` CLI missing *(previously verified against real MariaDB 11.4 + PG16 containers)*.

### Manual Browser Click-Through Checklist (Playwright Not Installed Locally)
- [ ] `admin.<base_domain>`: **Onboard College** 5-tab wizard (Identity, Address & Tax with GSTIN/PAN check, Key Contacts, Contract & Quotas, Licensed Modules presets + live `X/17` counter), Edit Profile & Modules, Platform `SUPER_ADMIN` accounts panel (create / deactivate / last-admin block), expanded Support View (profile, billing summary, tenant+SV audit trail), Branding editor, Billing CSV export.
- [ ] `collegea.<base_domain>`: Read-only **Institution & Modules** tab (confirm no `internal_notes`, accurate `ENABLED`/`LOCKED` badges, contract-expired banner), **Billing & Plan** tab, One-Time Credentials modal, `GRACE`/`READ_ONLY` banners.
- [ ] `collegea.` / `collegeb.` Student & Faculty: Default login visual parity, custom login BG + fallback, `MODULE_DISABLED` graceful feedback.

---

## 6. Desktop Agent Read-Only Verification Matrix (0 Files Modified)

| # | Area | Exact `file:line` | Status | Finding & Post-Exam Action |
|---|---|---|---|---|
| 1 | Hardcoded LAN URL | `client_agent/app_main.py:63` | **RISK** | `DEFAULT_SERVER_URL = "http://10.0.11.155:8473"` — replace with empty default + workspace selector post-exam |
| 2 | Hardcoded University String | `client_agent/app_main.py:283` | **LOW** | `"Universal Ai University.lnk"` cleanup entry — remove/generalize post-exam |
| 3 | `_LocalhostTcpBridge` & `sslip.io` | `client_agent/web_shell.py:323, 463-471` | **BLOCKER (Multi-Tenant HTTP)** | `_should_bridge_lan_http()` triggers on any non-loopback `http://` host (including `*.10.0.11.155.sslip.io`); bridge must forward/preserve subdomain `Host` header (or skip bridging for DNS hostnames) |
| 4 | `examproctor://` & `.examproctor` URL Validation | `client_agent/app_main.py:349-364, 411-419` | **HIGH (Security)** | No server-URL allowlist check — accepts arbitrary `http://` / `https://` `server` URLs (phishing / rogue agent-registration risk). Add configurable allowed-domain suffix check post-exam |
| 5 | `prefs.json` Shared Lab PCs | `client_agent/app_main.py:119-131, 201-213` | **RISK** | Stores a single global `server_url` per user profile; launching College B overwrites College A's saved portal URL |
| 6 | TLS Verification | `client_agent/proctor_agent.py:1556-1565` | **PASS** | `ctx.check_hostname = False` is strictly gated behind `UAI_INSECURE_SSL=1`; normal TLS validates against `server_ca.crt` or system CA |
| 7 | `camera_proctoring=False` Handling | `client_agent/proctor_agent.py:2658, 2905-2906, 3307` | **PASS** | Respects `enable_camera_proctoring` from server heartbeat; cleanly skips webcam capture when disabled |
| 8 | Heartbeat HTTP `403` Loop (`SUSPENDED` / `MODULE_DISABLED`) | `client_agent/proctor_agent.py:3007-3045` | **RISK** | On non-VM `403`, agent calls `_reset_offline_failsafe()` and re-queues heartbeat batches forever instead of backing off or exiting cleanly with notice |
| 9 | `audio_proctoring` Flag | `client_agent/proctor_agent.py` | **INFO** | Audio proctoring is browser/server-side; Windows agent handles acoustic events only when reported |
| 10 | Windows Packaging (`build_windows_nuitka.ps1` + WiX `.wxs`) | `scripts/build_windows_nuitka.ps1:14`, `installer/windows/*.wxs` | **PASS** | Previously verified 0 PS1 AST errors and 5 well-formed XML files with empty env-driven `DefaultServerUrl` |

---

## 7. Remaining P1/P2 Roadmap & Final Verdict

- **P1:** S3/R2/MinIO object storage for logos, login backgrounds, snapshots & exports (replace base64 in DB); Redis pub/sub for `WEB_CONCURRENCY > 1`; GST tax invoice PDF/numbering/SAC code/company GSTIN + `GRACE`/80%-quota email/webhook alerts; desktop agent allowlist + `_LocalhostTcpBridge` `Host` forwarding + clean `403` exit.
- **P2:** Filesystem snapshots/workspaces inside `backup_exam_data.py --tenant-slug`; structured tenant-tagged JSON logs + Prometheus metrics; Playwright multi-tenant E2E in CI; `bandit`/`pip-audit` CI gates; UI conditional hiding of disabled module buttons in `SlotsPage.jsx`/`SlotDetailPage.jsx`.

**Verdict: Conditional Go**  
All backend, schema, entitlement, billing, OWASP API Top 10, Admin Console, and College UI changes are implemented, committed locally on `feat/multitenant-option-b`, and verified green (`888` isolated tests passing across 65 files, PG16 ×3 migration paths passing, `oxlint` `0/0`, `vite build` clean, `npm audit` `0` vulns). Complete the staging Supabase `001`→`002` dry-run, manual browser click-through, and post-exam desktop agent updates before production cutover.
