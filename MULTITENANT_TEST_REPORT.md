# Multi-Tenant Option B — Full Verification & Test Report (`feat/multitenant-option-b`)

**Date:** 2026-12-19  
**Branch:** `feat/multitenant-option-b` (`main` untouched, zero remote pushes)  
**Verdict:** **Conditional Go** — Full 63-file isolated `pytest` suite is green (**873 passed, 0 failed, 0 errors, 27 skipped**), frontend lint/build are green (**0 warnings, 0 errors**), real PostgreSQL 16 fresh + legacy idempotent migrations passed, real MariaDB 11.4 + PG16 SQL engine isolation passed, and live `*.127.0.0.1.sslip.io` HTTP + WebSocket isolation passed. Remaining pre-cutover items are non-code (staging Supabase dry-run, manual browser click-through, macOS team merge/handoff).

---

## 1. Safety Confirmation Table

| Check | Status | Evidence |
|---|---|---|
| Active branch | Verified | `feat/multitenant-option-b` (`main` untouched) |
| Remote / GitHub mutations (`push`, `pull`, `fetch`, `merge`, `rebase`, `tag`, `gh`) | **NONE** | All commits local only |
| Forbidden / macOS / live Docker files touched | **NONE** | 0 matches across all 70 changed files (`client_agent/web_shell.py`, `client_agent/app_main.py`, `client_agent/proctor_agent_posix.py`, `client_agent/posix_daemon.py`, `installer/macos/*`, `scripts/build_macos_installer.sh`, `docker-compose.yml`, `docker-compose.gpu.yml`, `Dockerfile`, `docker-entrypoint.sh`, `open_server_firewall.bat`, `.env`, `release-assets/`, `client_agent/dist/`) |
| Live Docker containers | Untouched by commands | Same container IDs healthy before & after: `6f0bbcd537b0 exam-server` (`0.0.0.0:8473->8000/tcp`), `23937e303899 exam-postgres` (`5432/tcp`), `563d0249d184 exam-mysql` (`3306/tcp`). Uptime showed `22 minutes` at end solely due to an external host/server restart at `07:22:13Z`. |
| Disposable `ep-mt-temp` containers | Cleaned up | Verified fresh + legacy PG16 migrations (`ep-mt-temp-pgcheck`) and tore down with `docker compose -p ep-mt-temp ... down -v` |
| Live Supabase connections / mutations | **NONE** | Changes expressed strictly as SQL files + local SQLite/disposable PG16 tests |
| Stray `backend/local_exam_store_v7.sqlite3` & `backend/temp/` | Removed | Confirmed gitignored (`.gitignore:6,8`) and unmounted by `exam-server`, then deleted (`exists: False`) |
| Test isolation | Enforced | Every test run used explicit temp `DB_BACKEND=sqlite`, `SQLITE_PATH`, and `EXAM_DATA_DIR` |

*(Secrets policy: no real keys, tokens, or passwords are included anywhere in this report — values redacted as `[REDACTED]`.)*

---

## 2. Commit List on `feat/multitenant-option-b` (oldest → newest)

| SHA | Message |
|---|---|
| `241ee85` | `feat(multitenant): Phase 1 - Option B schema, additive migration, billing ledger, config, DB layer` |
| `afce56c` | `feat(multitenant): Phases 2-4 - Option B tenant middleware, RBAC, Support View, branding lock, login bg, billing ledger & soft-archive` |
| `e8caa75` | `feat(multitenant): Phase 5 - PlatformAdminApp, per-tenant login background, branding lockdown, Windows packaging & backup updates` |
| `08fbe30` | `docs(deploy): Phase 6 - standalone Ubuntu Caddy reverse proxy, prod compose template & migration checklist` |
| `82ec1dc` | `fix(multitenant): close tenant_id leaks, billing bypass, SEAT_PACK quota, auto-launch & monitor key bugs` |
| `b7a49f8` | `fix(multitenant): fix export.zip HMAC bytes key, tenant_settings upsert key & rename_draft tenant_id` |
| `5274c4e` | `feat(frontend): add Billing & Plan read-only tab, one-time credentials modal, billing status banners & clear all oxlint warnings` |
| `9f0f8cd` | `fix(security): allow IN_PERSON_OVERRIDE unlock in set_lock and restrict legacy admin password fallback to default tenant` |
| `6836fb8` | `fix(migration): PG16 idempotent migration fixes and add deep multi-tenant audit test suite` |
| `24f08e4` | `fix(multitenant): restore idempotent legacy column ALTERs before views, fix zero-rate billing display & guard credentials CSV export` |
| `3577064` | `test(multitenant): update pre-Option-B test fixtures and assertions for ADMIN role, tenant_id, soft-archive, locked branding and minimal health` |
| `54b12c9` | `fix(multitenant): allow scheduled SYSTEM auto-launch to bypass owner check in launch_slot and use safe .get('id') in _new_candidate_row` |
| `23793df` | `test(multitenant): finish updating remaining tenant_id, _fc_key, launch_slot actor & branding lock assertions` |

---

## 3. Full `pytest` Suite Progression (`tests/`, excluding 2 live-Docker files)

Excluded strictly to protect the live exam container (`exam-server` on `localhost:8473`):
- `tests/test_docker_comprehensive.py` (targets `TEST_BASE_URL=http://localhost:8473`)
- `tests/test_docker_privilege_and_runtime.py` (Docker runtime checks)

| Run | Passed | Failed | Errors | Skipped | Duration |
|---|---:|---:|---:|---:|---:|
| Earlier pre-`82ec1dc` baseline | 767 | 57 | 17 | 26 | 348.83s |
| Step 1 baseline (post-`6836fb8`) | 815 | 42 | 17 | 26 | 346.29s |
| Intermediate (post-`3577064`) | 850 | 6 | 17 | 27 | 337.68s |
| **Step 3 Final Green (post-`23793df`)** | **873** | **0** | **0** | **27** | **303.16s** |

### Category A — Real Bugs / Hardening Fixes Made in Source Code

| Commit | Location | Root Cause | Fix |
|---|---|---|---|
| `24f08e4` | `supabase_schema.sql:456-466`, `migrations/001_multitenant_option_b.sql:236-243` | Older single-tenant Supabase DBs lacking `auto_lock`, `max_violations`, `audio_proctoring`, or snapshot columns could fail when rebuilding `v_slot_overview` / `v_candidate_summary` | Restored 7 idempotent `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` statements before views; re-verified 2x on disposable PG16 |
| `24f08e4` | `frontend/src/components/Faculty/pages/SettingsPage.jsx:472` | `s.unit_price_paise \|\| 10000` and `s.gst_rate_bps \|\| 1800` would mis-display `0` values as `₹100 + 18%` | Changed to nullish coalescing (`??`) |
| `24f08e4` | `frontend/src/components/Faculty/pages/StudentsPage.jsx:650-655` | One-Time Credentials CSV download did not escape formula prefixes (`=+-@\t\r`) | Added CSV formula neutralization guard matching `SettingsPage.jsx:412` |
| `54b12c9` | `backend/exam_service.py:1878-1879` | **Critical:** `process_scheduled_auto_launches()` passed `role="SYSTEM", _auto_scheduled=True`, which passed line 1866 (`is_auto_sys`) but was then rejected `403` by `_assert_actor_slot_access(slot, actor, require_owner=True)` | Guarded line 1878 with `if not is_auto_sys:` so scheduled auto-launches execute cleanly while still enforcing `READ_ONLY`/`SUSPENDED` blocks |
| `54b12c9` | `backend/exam_service.py:3439` | `_new_candidate_row()` indexed `st[0]["id"]`, raising `KeyError: 'id'` on legacy/partial student dicts | Changed to `st[0].get("id") if st else None` |

*(Earlier real bugs fixed prior to this pass: `9f0f8cd` `IN_PERSON_OVERRIDE` unlock `403` + default-tenant-only legacy env fallback; `b7a49f8` `export.zip` HMAC bytes key + `tenant_settings` `on_conflict` string + `rename_draft` `tenant_id`; `82ec1dc` `system_settings` whitelist + `is_test`/`semester_code` bypass block + `SEAT_PACK` quota + `sql_engines` tenant isolation + `_monitor_loop` namespaced presence keys; `6836fb8` 3 PG16 migration idempotency fixes.)*

### Category B — Pre-Option-B Test Fixtures / Assertions Updated (`3577064`, `23793df`)

No security, isolation, or billing assertions were weakened; where Option B locked an endpoint (`403` for tenant `ADMIN`), tests were updated to assert `403` **and** verify the authorized path (platform `SUPER_ADMIN` or `ADMIN` role).

| Test File | Tests Affected | Reason |
|---|---|---|
| `tests/test_anomaly_retention_and_ui.py` | `test_deleted_slot_anomalies_purged_from_dashboard_and_radar` | Raw `repo.insert("security_telemetry", ...)` missing `tenant_id` |
| `tests/test_audit_exhaustive_pass.py` | `test_concluded_exam_live_proctoring_actions_banned` | Direct `_faculty_cache` insert used legacy `email` key instead of `_fc_key(email, "tenant-default")` and omitted `tid` claim |
| `tests/test_audit_features_and_rbac.py` | `test_sqlite_legacy_faculty_role_check_migration`, `test_scheduled_auto_launch_and_cross_admin_oversight_audit` | Raw `faculty_users` insert missing `id`/`tenant_id`; tenant `ADMIN` attempting `role="SUPER_ADMIN"` updated to `role="ADMIN"` |
| `tests/test_audit_final_hardening.py` | `test_health_check_monitor_status`, `test_slot_passwords_reveal`, `test_export_job_*`, `test_evaluate_all_*` | Public `/api/health` is now minimal (`status`, `time` only; asserts internal keys absent); direct actor dicts updated to `role="ADMIN"` |
| `tests/test_audit_fixes.py` | `test_sqlite_update_conflict_raises_conflict_error` | Raw `academic_subjects` insert missing `tenant_id` |
| `tests/test_audit_round5_fixes.py` | `test_slot_paper_test_non_dict_json` | Direct actor dict updated to `role="ADMIN"` |
| `tests/test_audit_round6_fixes.py` | `test_add_candidate_rejects_dangerous_roll`, `test_enroll_from_directory_skips_invalid_rolls` | Direct actor dict updated to `role="ADMIN"` |
| `tests/test_audit_round7_backend_security.py` | 9 fixture-setup errors + 3 tests (`test_faculty_editor_strictly_enforces_roles`, `test_public_and_super_admin_branding`, `test_custom_roll_and_exam_lab_id_prefixes`) | Fixture used `role="SUPER_ADMIN"` for `create_slot`/`launch_slot`; `faculty_users` upserts used legacy `on_conflict="email"`; `sign_token` lacked `tid`; branding test now asserts tenant `ADMIN` gets `403`, SVG rejected `400`, PNG accepted, oversized rejected `400` via platform `SUPER_ADMIN` |
| `tests/test_backend_deep_fixes.py` | `test_database_update_empty_values`, `test_run_tests_ignores_non_runnable_notes`, `test_timing_and_max_violations_none_safe` | Raw inserts into `academic_subjects`, `exam_slots`, `question_sets`, `candidates` missing `tenant_id` |
| `tests/test_comprehensive_coverage_and_v2_gates.py` | `test_student_portal_self_service_password_and_profile_photo` | Asserted removed `password_plain`; updated to assert `"password_plain" not in rec` |
| `tests/test_emergency_evacuate.py` | `test_api_cand_evacuate_endpoint` (+3 sibling dicts) | Mock `faculty_user` dict missing `tenant_id` |
| `tests/test_faculty_designation_and_role_edit.py` | `test_edit_faculty_role_changes` | Now asserts `403` when tenant `ADMIN` tries to promote to `SUPER_ADMIN`, and `200` for promoting to `ADMIN` |
| `tests/test_in_person_unlock.py` | `test_is_authorized_faculty_override_superadmin` | Role label changed from `"Super Administrator"` to `"College Administrator"` |
| `tests/test_macos_kiosk_hardening.py` | `test_supabase_and_gateway_hardening` | `update_branding()` now requires platform `SUPER_ADMIN` (`tenant_id=None`) and persists to `tenants` |
| `tests/test_mcq_and_academic_years.py` | 8 tests | Direct actor dicts updated to `role="ADMIN"`; `/api/faculty/system` asserts `403` |
| `tests/test_mcq_auto_shuffling_and_choice.py` | 4 tests | Raw `candidates` inserts missing `tenant_id` |
| `tests/test_presence_and_perf_cache.py` | `test_ws_faculty_realtime_events_and_deleted_slot_rbac` | Soft-archive emits `ARCHIVED` (accepts `DELETED` or `ARCHIVED`) |
| `tests/test_profile_pic_realtime_sync.py` | `test_branding_update_publishes_realtime_event`, `test_system_health_lists_all_languages_and_dynamic_uptime` | Tenant `ADMIN` branding PUT asserts `403` + platform update emits `branding_updated`; `/api/faculty/system` asserts `403` (platform `/api/platform/health` skipped when platform host unconfigured in single-tenant test mode) |
| `tests/test_rbac_separation.py` | `test_rbac_complete_separation` | Tenant admin role is now `ADMIN`; `/api/faculty/system` asserts `403` |
| `tests/test_security_race_condition.py` | 8 fixture-setup errors | Fixture used `role="SUPER_ADMIN"` for `create_slot`/`add_candidate`/`launch_slot` |

### Category C — All 27 Justified Environment / OS Skips

| Count | Location | Reason |
|---:|---|---|
| 1 | `test_audit_exhaustive_pass.py:578` | `launch_exam_kiosk.bat removed in v2 native architecture` |
| 2 | `test_audit_fixes.py:198,228` | Symlinks require elevated privileges on this Windows host |
| 1 | `test_audit_sandbox_hardening.py:99` | Fork test applies to Linux/POSIX only |
| 1 | `test_client_agent_and_scripts.py:628` | Agent executable not built yet |
| 4 | `test_cross_platform_agent.py:495,502,530,562` | Needs a POSIX host |
| 2 | `test_faculty_terminal_and_temp_password.py:391`, `test_online_system.py:359` | `g++` compiler not installed on Windows host |
| 1 | `test_gpu_support.py:131` | CPU-only host (no NVIDIA GPU attached) |
| 12 | `test_languages.py:140` (9), `test_online_system.py:343` (3) | Host compilers/runtimes not installed (C/C++/Go/Java/PHP/R/Ruby/Rust/TS) |
| 1 | `test_profile_pic_realtime_sync.py:324` | Platform admin host not enabled in single-tenant test mode |
| 2 | `test_sql_engines.py:71` | Host `mysql`/`psql` clients not installed *(separately verified against real MariaDB 11.4 + PG16 containers)* |

---

## 4. Deep-Bug Sweep Results (All 6 Checks)

1. **`upsert` / `on_conflict` / `ON CONFLICT` Complete Sweep:**
   - Verified every `repo.upsert(...)` in `backend/exam_service.py` and `backend/main.py` against `supabase_schema.sql`:
     - `tenant_settings`: `"tenant_id,key"` (string everywhere — `exam_service.py:107,174,229`, `main.py:890`) → matches composite PK.
     - `system_settings`: `"key"` (`main.py:896`) → matches PK.
     - `academic_subjects`: `"tenant_id,subject_code"` (`exam_service.py:1068`) → matches `uq_subject_tenant_code` (`supabase_schema.sql:110`).
     - `question_sets`: `"id"` (`exam_service.py:2479`) → matches PK.
     - `code_drafts`: `"slot_id,roll_number,file_path"` (`exam_service.py:6314,6428,6607`) → matches `uq_draft` (`supabase_schema.sql:310`).
     - `final_submissions`: `"slot_id,roll_number"` (`exam_service.py:3359,8201,8488`) → matches `uq_submission` (`supabase_schema.sql:383`).
   - Result: **0 mismatches remaining.**

2. **`auto_lock` & Legacy Migration Safety:**
   - Restored all 7 idempotent `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` statements (`auto_lock`, `max_violations`, `audio_proctoring`, `first_snapshot_b64`, `latest_snapshot_b64`, `first_snapshot_at`, `latest_snapshot_at`) before `CREATE OR REPLACE VIEW public.v_slot_overview` / `v_candidate_summary` in both `supabase_schema.sql:456-466` and `migrations/001_multitenant_option_b.sql:236-243`.
   - Re-verified on disposable `ep-mt-temp` **PostgreSQL 16.14**:
     - `PG16_FRESH_SCHEMA_X2: PASS`
     - `PG16_LEGACY_MIG_X2: PASS (ADMIN|SUPER_ADMIN|NULL|stu-1|1)` (exact `git show main:supabase_schema.sql` → seeded legacy data → migration run 1 → live platform `SUPER_ADMIN` inserted → migration run 2 preserved both roles & backfilled `candidates.student_id='stu-1'`).
     - `ep-mt-temp` container & network removed (`PG16_TEMP_CLEANED: OK`).

3. **`IN_PERSON_OVERRIDE` on Non-Default Tenants:**
   - Verified end-to-end with `collegea` vs `collegeb` (`MULTI_TENANT_STRICT=true`):
     - College B `ADMIN` password on locked College A student → **`401`**
     - Legacy env `SUPER_ADMIN_PASSWORD` fallback on College A student → **`401`**
     - College A `ADMIN` password on College A student → **`200` (`is_locked: False`)**
     - `audit_log` recorded `('CANDIDATE_UNLOCKED', 'IN_PERSON_OVERRIDE', '<collegea_tenant_id>', 'in-person@invigilator')` — **zero** `SUPER_ADMIN` spoofing.

4. **Shared `Faculty` UI in Support View Mode & Contract Alignment:**
   - `PlatformAdminApp.jsx:616-642` renders a **dedicated read-only Support View panel** (lists slots & students via `platformApi.supportGet(selectedTid, ...)`) and does **not** embed mutating `FacultyView` components — zero clickable `403` mutation button traps.
   - `SettingsPage.jsx:400-505` (`BillingSection`): every JSON key matches `compute_billing_summary()` (`tenant_context.py:513-551`). Fixed `||` → `??` on `unit_price_paise` / `gst_rate_bps` (`SettingsPage.jsx:472`).
   - `StudentsPage.jsx:123,190,206,230,628-680` (One-Time Credentials Modal): keys match backend (`initial_password` at `main.py:7768`, `initial_credentials` at `main.py:7790,7930`, `temporary_password` at `main.py:8092`). Added CSV formula-injection guard (`StudentsPage.jsx:650-655`).
   - `FacultyView.jsx:229,327-336` (`GRACE`/`READ_ONLY` banners): confirmed `format_public_branding()` (`tenant_context.py:414`) returns `"status"`, and `BrandingContext.jsx` preserves it.

5. **Windows Packaging, Ubuntu Deploy & Backup Validation:**
   - `scripts/build_windows_nuitka.ps1`: PowerShell AST parse **OK (0 errors)**; empty `DefaultServerUrl` handled cleanly (`L14, L95, L377, L390, L405, L415`).
   - `installer/windows/*.wxs`: All 5 XML files well-formed (`Bundle.wxs`, `ExamProctorUI.wxs`, `FacultyBundle.wxs`, `FacultyProduct.wxs`, `Product.wxs`).
   - `deploy/ubuntu/docker-compose.prod.yml`: `docker compose config --quiet` **OK** (`MULTI_TENANT_STRICT=true`, `TRUST_PROXY_HEADERS=true`; note `_is_trusted_proxy()` at `main.py:564-578` trusts loopback/private Docker bridge IPs automatically when `TRUSTED_PROXY_IPS` is unset and does **not** parse CIDR ranges).
   - `deploy/ubuntu/Caddyfile`: Documents wildcard DNS-01 TLS challenge, `Host {host}`, `X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto`, `max_size 32MB`, `read_timeout`/`write_timeout 300s`, `flush_interval -1`.
   - **Known P2 limitation (`scripts/backup_exam_data.py --tenant-slug`):** Logical per-tenant export covers **database rows only**; filesystem workspaces, snapshots, and manifests require a follow-up archive step.

6. **Final Grep (`password_plain`, `Universal Ai University`, `SUPER_ADMIN`):**
   - `Universal Ai University`: **0 occurrences** in `backend/` and `frontend/src/`.
   - `password_plain`: **0 writes or reads** in `backend/` or `frontend/src/`; only migration drop check (`database.py:2058,2062`) and defensive `.pop`/exclusion filters (`main.py:5534,5601,7566`, docstring `8036`).
   - `SUPER_ADMIN`: All remaining backend references are strict platform RBAC guards (`tenant_id IS NULL`), `CHECK` constraint, or platform audit calls (`platform_api.py`, `exam_service.py:8948`). `polyglot_sandbox.py:1170` is an env-var redaction denylist entry.

---

## 5. Additional Verified Runtime Evidence & Frontend Build

- **Frontend `oxlint`:** `Found 0 warnings and 0 errors.` (82 files, 1.1s).
- **Frontend `vite build`:** Built cleanly in **3.79s** (`PlatformAdminApp` lazy chunk `24.30 kB` / `6.50 kB` gzip).
- **Real MariaDB 11.4 + PG16 SQL engine isolation (prior session):** Identical `slot_id` + `roll="25CS001"` across two tenants produced distinct DBs/users; cross-tenant `SELECT` (MySQL) and `CONNECT` (PG) blocked.
- **Live `*.127.0.0.1.sslip.io:18473` HTTP + WebSocket isolation (prior session):** Unknown host `404`, CSP `img-src ... https:`, same-email admins across colleges, 4.1 MB BG `400`, Support View GET `200`/POST `403`, cross-tenant WS rejected, bad `Origin` `403`, `branding_updated` delivered to College B only (`leaked_b_brand: 0`), Support View WS `101` (with `support_tenant_id`) / rejected `1008` (without).

### Manual Browser Click-Through Checklist (Playwright Not Installed Locally)
- [ ] **`admin.<base_domain>`:** Login/logout, Tenants create/edit (`ACTIVE`/`GRACE`/`READ_ONLY`/`SUSPENDED`, `PAYG`/`SEAT_PACK`, quota), bootstrap College `ADMIN`, Branding Editor (PNG/JPEG/WebP upload, SVG blocked, login BG Default/Color/Image + live mini preview + Reset), Billing summary & CSV download, Support View picker + amber banner + exit, Health & Global Audit table.
- [ ] **`collegea.<base_domain>` (`ADMIN`):** `GRACE` amber / `READ_ONLY` red banners, Branding tab read-only locked, Billing & Plan tab quota bar + GST breakdown + CSV download, Student create/bulk/reset One-Time Credentials Modal (Copy All / CSV Download / close warning), archive enrolled student vs delete unused typo.
- [ ] **`collegea.` / `collegeb.` (Student & Faculty):** Default login page visual parity & zero QtWebEngine flicker, custom Color/Image login BG + broken-image fallback, `/unlock` recovery flow, Faculty live drawer & invigilator assigned-slot gating.

---

## 6. Desktop / macOS Handoff Spec (Hands-Off Until macOS Team Merges)

Apply after the macOS team merges their branch:
1. `client_agent/web_shell.py:323-471, 1084-1091`: Preserve/forward original subdomain `Host` header in `_LocalhostTcpBridge`.
2. `client_agent/app_main.py:63, 93-107, 201-213, 486`: Replace hardcoded default server URL with neutral empty default / workspace selector.
3. `scripts/build_macos_installer.sh:24`: Remove any hardcoded LAN default server URL.

---

## 7. Post-Exam Cutover Checklist & Verdict

**Verdict: Conditional Go** (codebase and full test suite are ready; complete operational steps below after exam week):
1. Dry-run `migrations/001_multitenant_option_b.sql` against a **staging clone** of Supabase (verify row counts, `ADMIN` migration, `password_plain` drop, and backup).
2. Run the Manual Browser Click-Through Checklist across `admin.`, `collegea.`, and `collegeb.` (`*.10.0.11.155.sslip.io`).
3. Coordinate merge of the macOS team branch and apply the Desktop Handoff Spec above.
4. Push `feat/multitenant-option-b` and deploy on Ubuntu using `deploy/ubuntu/Caddyfile` (DNS-01 wildcard TLS), `MULTI_TENANT_STRICT=true`, and `TRUST_PROXY_HEADERS=true`.
5. Plan P1/P2 follow-ups: S3/R2 object storage (replace base64 logos/BGs), Redis pub/sub for `WEB_CONCURRENCY > 1`, invoice numbering/SAC/GSTIN/DPDP retention, and filesystem snapshot/workspace inclusion in `--tenant-slug` backups.
