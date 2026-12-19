# Multi-Tenant Exam-Week Hardening & Completion Report (`feat/multitenant-option-b`)

**Date:** 2026-12-19  
**Branch:** `feat/multitenant-option-b` (`main` untouched, zero remote pushes)  
**Prior Reports:** [`MULTITENANT_TEST_REPORT.md`](MULTITENANT_TEST_REPORT.md) · [`MULTITENANT_INDUSTRIAL_AUDIT_AND_TEST_REPORT.md`](MULTITENANT_INDUSTRIAL_AUDIT_AND_TEST_REPORT.md)  
**Verdict:** **Conditional Go** — Migration `003` (GST invoices + FY-scoped sequences + immutability triggers), GSTIN mod-36 check-digit validation, remaining entitlements (`web_preview`, `gpu_cuda`, `audio_proctoring` telemetry suppression, `max_storage_mb`), per-tenant noisy-neighbor queueing/caps, staged branding notices, College UI module gating + quota/expiry alert banners, `backup_exam_data.py` full tenant FS archive + SHA-256 `--verify`, structured JSON logging (`LOG_FORMAT=json|text`) + zero-PII `GET /api/platform/metrics`, and full Windows + Linux + PG16 verification are complete and committed locally.

---

## 1. Exam-Week Safety Confirmation Table

| Check | Status | Evidence |
|---|---|---|
| Active branch | Verified | `feat/multitenant-option-b` (`main` untouched) |
| Remote / GitHub mutations (`push`, `pull`, `fetch`, `merge`, `rebase`, `tag`, `gh`) | **NONE** | All 9 new commits local only |
| Baseline `docker ps` | Recorded | `6f0bbcd537b0 exam-server Up 2 hours (healthy) 0.0.0.0:8473->8000/tcp`, `23937e303899 exam-postgres Up 2 hours (healthy) 5432/tcp`, `563d0249d184 exam-mysql Up 2 hours (healthy) 3306/tcp` |
| Final `docker ps` | **Identical** | `6f0bbcd537b0`, `23937e303899`, `563d0249d184` — healthy, zero restarts |
| Disposable `ep-mt-temp` containers (PG16 + MariaDB 11.4) | Cleaned up | `docker compose -p ep-mt-temp ... down -v` after every check |
| Live Supabase connections / mutations | **NONE** | Additive migration written strictly to `migrations/003_quotas_invoices_and_hardening.sql` + `supabase_schema.sql` |
| Desktop Agent & Installer files modified (`5bfd2ae..HEAD`) | **0 files / 0 lines** | Empty diff across `client_agent/`, `agent/`, `installer/`, `scripts/build_*`, `scripts/ExamProctor_Restore_*` |
| Live Docker files modified | **NONE** | Zero edits to `docker-compose*.yml`, `Dockerfile`, `docker-entrypoint.sh`, `open_server_firewall.bat`, `.env`, `release-assets/` |
| Secrets printed | **NONE** | Redacted as `[REDACTED]` |

---

## 2. Commits Created in This Pass (`5bfd2ae..HEAD`)

| SHA | Message |
|---|---|
| `3ac1d0e` | `feat(schema): add migration 003 GST invoices, FY sequence, immutability triggers, GSTIN mod-36 checksum & cap configs` |
| `2b76cf1` | `feat(security): enforce web_preview, gpu_cuda, audio telemetry, max_storage_mb, dir perms, staged branding notice & noisy-neighbor caps` |
| `824a582` | `feat(billing,observability): add GST invoice service/API, printable HTML, /api/platform/metrics & JSON request logging` |
| `8e19ae2` | `feat(frontend): gate disabled modules in College UI, add GST invoices panel, live metrics card, staged branding notice & quota/expiry alerts` |
| `7de11d9` | `feat(backup): archive tenant workspaces/snapshots/.manifests with SHA-256 manifest & --verify integrity check` |
| `3b0cc97` | `test(multitenant): add exam-week hardening suite (GSTIN checksum, invoices, entitlements, caps, storage, backup verify, metrics) & fix get_invoice repo signature` |
| `ad9486a` | `fix(frontend,test): replace window.prompt with inline invoice input & fix SnapshotManager instantiation in POSIX perm test` |
| `d16c24c` | `fix(sandbox): queue legitimate per-tenant run bursts via acquire_tenant_run instead of immediate 429` |
| `e3384c2` | `fix(frontend): keep SlotFormModal audio_proctoring default literal and clamp disabled modules on submit` |

---

## 3. Summary of Implemented Deliverables

1. **Remaining Entitlements & Quotas (Fail-Closed):**
   - `web_preview` & `gpu_cuda`: Gated via `_check_exec_entitlements()` across `/api/student/run`, `/ws/run`, `/ws/faculty/run`, and `/api/faculty/slots/{slot_id}/candidates/{roll}/run` (`403` + `X-Module-Disabled`).
   - `audio_proctoring`: Server telemetry (`VOICE_DETECTED`, `AUDIO_ANOMALY`) now checks BOTH slot flag AND tenant entitlement (`reason="audio_proctoring_disabled"`, zero penalty).
   - `max_storage_mb`: Cached (15s TTL) calculation across `workspaces/<tid>`, `snapshots/<tid>`, `.manifests/<tid>`, and `data:` branding blobs; enforced on draft saves, agent/student snapshot uploads, and platform branding uploads (`413`).
   - `ai_ml_python`: Documented via `ENTITLEMENT_RUNTIME_NOTES` in `backend/entitlements.py`, `/api/platform/entitlements/catalog`, `/api/faculty/entitlements`, and `SettingsPage.jsx` (shared Python 3 runtime with `coding_lab` — no fake toggle).
   - Directory permissions: `polyglot_sandbox.py` enforces `0o711` on traverse-only `<tenant_id>`/`<slot_id>` parents; `snapshot_manager.py` enforces `0o700` on `snapshots/`, `<tenant_id>/`, `<slot_id>/`, and candidate dirs (verified on Linux).
   - Staged branding notice: `PUT /api/platform/tenants/{id}/branding` returns `staged_hidden_modules` + `staged_notice` ("Staged — hidden until module enabled") while keeping public response strictly on defaults until enabled.

2. **Per-Tenant In-Process Noisy-Neighbor Caps:**
   - Configurable env vars in `backend/config.py`: `MAX_CONCURRENT_RUNS_PER_TENANT`, `MAX_INTERACTIVE_PER_TENANT`, `MAX_EXPORT_JOBS_PER_TENANT`, `MAX_CSV_ROWS_PER_UPLOAD`, `MAX_CSV_UPLOAD_BYTES`.
   - `acquire_tenant_run()` queues legitimate intra-tenant bursts (up to 30s) instead of returning premature `429` (caught & verified by `test_full_lab_concurrently`).

3. **GST Invoices, Mod-36 Checksum & College Alert Banners:**
   - `migrations/003_quotas_invoices_and_hardening.sql` + `supabase_schema.sql` + SQLite parity: `invoice_sequences` (FY-scoped atomic sequence `EP/YYYY-YY/0001`), `tenant_invoices` (integer paise math, CGST+SGST intra-state vs IGST inter-state, `sac_code` `998314` placeholder marked verify-with-CA, triggers blocking `DELETE`, `ISSUED`/`PAID` financial tampering, and `VOID` mutation).
   - GSTIN 15th-char mod-36 check-digit validation in `backend/entitlements.py` (`compute_gstin_check_digit`, `is_valid_gstin_checksum`). Synthetic test GSTINs updated to valid checksums (`27AAECA1234F1Z6`, `27ABCDE1234F1Z0`, `29AAECA1234F1Z2`).
   - Platform endpoints (`GET/POST /api/platform/tenants/{id}/invoices`, `issue`, `mark-paid`, `void`, `print`) + College read-only endpoints (`GET /api/faculty/billing/invoices`, `print` with IDOR check & XSS escaping).
   - Non-blocking `ADMIN` banners in `FacultyView.jsx`: `GRACE`, `READ_ONLY`, `>=80%` `SEAT_PACK` quota warning, and `<=30/14/7`-day contract expiry reminder.

4. **College & Platform UI Updates (0 `window.prompt`, 0 `oxlint` warnings):**
   - Module gating across `Sidebar.jsx`, `SlotDetailPage.jsx`, `SlotFormModal.jsx`, `StudentsPage.jsx`, and `ResultsTab.jsx`.
   - `SettingsPage.jsx`: Read-only Tax Invoices table + AI/ML runtime note.
   - `PlatformAdminApp.jsx`: GST Invoices panel with inline Mark Paid / Void inputs (no `window.prompt`), staged branding flash notice, and Live Platform Metrics card.

5. **Per-Tenant Filesystem + DB Backup (`scripts/backup_exam_data.py`):**
   - `--tenant-slug` now creates both JSON DB dump (incl. `tenant_invoices`) and `.tar.gz` archive containing `workspaces/<tenant_id>/`, `snapshots/<tenant_id>/`, and `.manifests/<tenant_id>/` plus `manifest.sha256.json`.
   - `--verify <archive>` validates path safety and every SHA-256 digest (tamper detection tested).

6. **Observability (Zero PII/Secrets):**
   - Structured JSON logging toggle (`LOG_FORMAT=json|text`, default `text`) tagging `request_id`, `tenant_id`, `is_platform`, `actor_role`, `status_code`, `duration_ms`.
   - `GET /api/platform/metrics` (`SUPER_ADMIN` on `admin.*` only) returning HTTP counts/avg/max latency, active WebSockets, dropped events, and per-tenant active candidate/run/interactive counts with zero emails, rolls, or secrets.

---

## 4. Verification Matrix

| Layer | Result | Details |
|---|---|---|
| **PG16 Migration 003 Path 1** (`supabase_schema.sql` ×2) | **PASS** | `tables=2` (`tenant_invoices`, `invoice_sequences`), idempotent |
| **PG16 Migration 003 Path 2** (`main` → `001` → `002` → `003` ×2) | **PASS** | `triggers=2` (`trg_tenant_invoices_no_delete`, `trg_tenant_invoices_protect_issued`), idempotent |
| **PG16 Migration 003 Path 3** (legacy `SUPER_ADMIN` → `001` → `002` → `003` ×2 + trigger tests) | **PASS** | `DELETE` blocked, `ISSUED` financial update blocked, `VOID` permanently immutable |
| **New Suite `test_mt_exam_week_hardening.py`** | **10 passed, 1 POSIX skip (Windows) · POSIX test PASS on Linux** | Covers GSTIN mod-36, AI/ML note, `web_preview`/`gpu_cuda` `403`, MCQ-only + audio suppression, staged branding, noisy-neighbor isolation, GST invoice lifecycle/split/triggers/XSS/IDOR, zero-PII metrics, backup archive + tamper detection, `max_storage_mb` `413`, POSIX `0o700` snapshot perms |
| **Full Windows Isolated `pytest` Suite** (excl. 2 live-Docker files) | **896 passed, 28 skipped, 2 failed → both fixed & re-verified PASS** (324.22s) | Failures caught & fixed: `test_full_lab_concurrently` (burst queueing fixed in `d16c24c`, re-verified PASS) & `test_faculty_portal_bugfixes_and_alignment` (`window.prompt` fixed in `ad9486a`, `audio_proctoring` default literal fixed in `e3384c2`, re-verified PASS `0.94s`) |
| **Full Linux `examproctor-cloud:v1` Suite** (with `frontend/dist` + disposable MariaDB 11.4 & PG 16.14, excl. live `test_docker_comprehensive.py`) | **884 passed, 40 skipped, 2 failed → both fixed & re-verified PASS** (171.99s) | Failures caught & fixed: `test_snapshot_dir_permissions_posix` (fixed in `ad9486a`, re-verified PASS on Linux) & `test_faculty_portal_bugfixes_and_alignment` (fixed in `ad9486a` + `e3384c2`, re-verified PASS). All 12 languages incl. `g++` + real MariaDB 11.4 & PG 16.14 `test_sql_engines.py` PASSED inside the full run! |
| **Non-root Linux Keyboard Guard (`su nobody`)** | **1 passed, 0 failed** (0.16s) | Verified inside container |
| **Frontend `oxlint` (83 files)** | **0 warnings, 0 errors** (808ms) | Clean |
| **Frontend `vite build`** | **PASS** (3.19s) | `PlatformAdminApp` `50.58 kB` (`12.02 kB` gzip) |

### Complete Linux Full-Suite Skip Inventory (40 skips)
- `test_audit_exhaustive_pass.py:578` (1): `launch_exam_kiosk.bat removed in v2 native architecture`
- `test_ci_workflows.py:19` (1): `.github/workflows not present inside runtime container image` *(passes on Windows host)*
- `test_client_agent_and_scripts.py:63, 278, 1158` (3): Windows keyboard/mouse/user32 hook tests *(pass on Windows host)*
- `test_client_agent_and_scripts.py:628` (1): `Agent executable not built yet — run v2 native build`
- `test_cross_platform_agent.py:535` (1): `running as root` *(passes as `nobody` in separate check)*
- `test_cross_platform_agent.py:566` (1): `macOS-only live defaults test` *(GitHub Actions `macos-*`)*
- `test_docker_comprehensive.py` (15): live `exam-server:8473` E2E tests *(skipped during exam week)*
- `test_gpu_support.py:131` (1): `CPU-only host`
- `test_macos_kiosk_hardening.py:129` (1): `PySide6 / QtWebEngine not installed` *(GitHub Actions `macos-*`)*
- `test_profile_pic_realtime_sync.py:324` (1): `Platform admin host not enabled in single-tenant test mode` *(verified earlier with `BASE_DOMAIN=localhost`)*
- `test_trackpad_gesture_blocking.py` (12): `Windows-only tests` *(pass on Windows host)*
- `test_two_laptop_hardening.py:37` (1): `Windows touchpad test` *(passes on Windows host)*
- `test_v2_native_architecture.py:687` (1): `Windows Named Pipe IPC requires Windows` *(passes on Windows host)*

---

## 5. Manual Browser Click-Through Checklist & Post-Exam Cutover

### Manual Click-Through (Playwright not installed locally)
- [ ] `admin.<base_domain>` → **Billing & Revenue**: Generate Draft Invoice, verify CGST+SGST vs IGST split, Print / PDF preview, Issue, inline Mark Paid (UTR ref), Void (required reason).
- [ ] `admin.<base_domain>` → **System & Health**: Verify Live Platform Metrics card shows zero PII.
- [ ] `admin.<base_domain>` → **Branding**: Save custom branding when `custom_branding=False` and confirm amber "Staged — hidden until module enabled" flash notice.
- [ ] `collegea.<base_domain>`: Verify locked badges for disabled modules (`Sidebar` Audit, `SlotFormModal` SQL/Viva/Camera/Audio, `SlotDetailPage` Similarity tab, `StudentsPage` bulk buttons, `ResultsTab` Excel/ZIP), read-only Tax Invoices table in `Settings → Billing`, and `>=80%` quota / `<=30d` expiry / `GRACE` / `READ_ONLY` banners.

### Post-Exam Cutover Items (Not Safe During Exam Week)
1. Desktop agents (`client_agent/web_shell.py`, `client_agent/app_main.py`, `client_agent/proctor_agent.py`): `_LocalhostTcpBridge` `Host` forwarding, neutral default URL + workspace selector, server URL allowlist, clean `403` exit, rebuild Windows/macOS installers.
2. Live Supabase staging dry-run: `001` → `002` → `003` + set real `SELLER_LEGAL_NAME`, `SELLER_GSTIN`, `SELLER_STATE_CODE`, `SELLER_ADDRESS`, and CA-verified `SELLER_SAC_CODE` in production env.
3. Ubuntu Server + Caddy DNS-01 wildcard TLS cutover + `MULTI_TENANT_STRICT=true`, `TRUST_PROXY_HEADERS=true`, `LOG_FORMAT=json`.
4. Run `macos-*` GitHub Actions runner for the 2 macOS-only tests and live `test_docker_comprehensive.py` against staging.
5. Future P2: S3/R2/MinIO object storage for branding/snapshots/exports & Redis pub/sub for multi-worker scaling (`WEB_CONCURRENCY > 1`).

**Verdict: Conditional Go** — Ready for staging cutover & manual browser click-through once exams conclude.
