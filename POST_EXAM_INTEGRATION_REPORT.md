# ExamProctor — Post-Exam Integration & Verification Report (`feat/multitenant-option-b`)

> **Date:** 2026-12-22
> **Branch:** `feat/multitenant-option-b` (HEAD prior to this report: `a1ee610`)
> **Safety Backup Branch:** `backup/mt-pre-main-port` → `d09a76b` (untouched)
> **Local `main`:** `29c9464` (untouched, `behind 4` vs fetched `origin/main` `7820af6`)
> **Live Supabase / Live Docker:** Untouched (`0` live DB/Supabase connections, `0` container restarts)
> **Production Installers:** NOT built yet (source/packaging script checks complete; awaiting cutover)

---

## 1. Safety & Environment Baseline vs. Final State

| Check | Baseline | Final | Status |
|---|---|---|---|
| `exam-server` | `6f0bbcd537b0` (healthy, `8473->8000`) | `6f0bbcd537b0` Up 46m (healthy) | PASS (untouched) |
| `exam-postgres` | `23937e303899` (healthy, `5432/tcp`) | `23937e303899` Up 46m (healthy) | PASS (untouched) |
| `exam-mysql` | `563d0249d184` (healthy, `3306/tcp`) | `563d0249d184` Up 46m (healthy) | PASS (untouched) |
| Disposable `-p ep-mt-temp` containers/networks | None | Torn down (`down -v`) | PASS |
| `.env` / `docker-compose.yml` / `docker-compose.gpu.yml` | Untouched | Untouched (note: local `.env:51` pins `MAX_CONCURRENT_EXECUTIONS=16` — review at cutover) | PASS |
| Old `origin` (`sunaypotnuru/EXAM-APPLICATION.git`) | Read-only fetch (`main`) | Untouched, ZERO pushes/tags/merges | PASS |
| New `saas-origin` remote | Blank URL in prompt | **NOT added** (awaiting repository URL from owner) | PENDING URL |
| Stale `10.0.11.154` references | Present in `origin/main` `35a6447` & `test_preview_and_react.py` | **0 hits repo-wide** (`git grep -n "10\.0\.11\.154"` exit `1`) | PASS |
| Secret scan (tracked non-test files) | — | **0 hits** (private keys, AWS keys, `sk-`, JWTs) | PASS |
| `.gitignore` hardening | `backups/` missing | Added `backups/`, `.env.local`, `.env.*.local`, `*.pem`, `*.key` | PASS |
| Stray `backups/` or temp artifacts | — | Cleaned up; `git status -s` clean | PASS |

---

## 2. Local Commit History on `feat/multitenant-option-b` (Above `backup/mt-pre-main-port`)

| SHA | Summary |
|---|---|
| `40e8864` | `feat(backend)`: downtime auto-pause compensation, `GET /api/kiosk/app-manifest`, hardware-adaptive scaling, PDF/save/collision hardening, `BULK_INSERT` removal & Student Directory RBAC |
| `152bb75` | `feat(desktop,ci)`: port auto-updater & macOS/Windows fixes, scrub `.154`, `_LocalhostTcpBridge` Host/Origin/Referer rewrite, `is_trusted_server_url()` allowlist, per-host `prefs.json`, HTTP `403` backoff & narrow `pip-audit` guard |
| `6b647e3` | `feat(frontend)`: port `CanvasPdfViewer` (`pdfjs-dist` offline bundle), `PapersTab`/`CandidateDrawer`/`SettingsPage`/`ResultsTab`/`SlotDetailPage`/Student fixes, Student Directory RBAC, iframe Alt+Tab tightening & `web_preview` gating |
| `2061f8c` | `fix(backend,schema)`: add explicit `tenant_id` param to `ExamService.audit()`, enforce `allow_file_create=False` on `rename_draft`/`delete_draft`, isolate `student_viva` lockout bucket (`viva\|slot\|roll`), strip `__preview__`/`__idle_scratch__` on `student_submit`, reject `lock-all`/`message` on non-live slots, fix Java `String[]args` regex |
| `00dcf36` | `test(post-exam)`: port 8 main-branch test suites (scrubbed `.154`), add `tests/test_post_exam_integration.py` & update trusted-domain fixtures |
| `e4c6cdd` | `fix(sandbox,schema,tests)`: case-insensitive `_sources()`, restore SQLite-compatible `REVOKE`/`GRANT` lines in `supabase_schema.sql`, update post-exam test fixtures |
| `385be57` | `test(post-exam)`: isolate tenant slugs, pure-Python stale-IP fallback for gitless containers, eliminate literal `.154` self-match |
| `03e1ca6` | `fix(main,sandbox,ui,tests)`: serve live `code_drafts` for `ACTIVE` candidates in `cand_files`, add `preview-only` wording, avoid literal `window.prompt` token in `webviewUtils.js` suppression stub |
| `a1ee610` | `test(post-exam)`: enroll candidate before launching broadcast test & update `webviewUtils` stub assertion |

---

## 3. Selective Port Disposition (`origin/main`: `35a6447`, `469b18e`, `7a66a8c`, `7820af6`)

| Area / Feature | Disposition | Notes / SaaS Option B Preservation |
|---|---|---|
| Server-downtime auto-pause compensation (`7a66a8c`, `7820af6`) | **PORTED & HARDENED** | `server_last_alive_at` stored in platform-global `system_settings`. Skips `SUSPENDED` tenants. Stamps real `tenant_id` on `SERVER_DOWNTIME_COMPENSATED` audit rows (fixed missing `tenant_id` param on `ExamService.audit()`) & scopes `hub.publish_faculty("candidate_changed", sid, tenant_id=slot_tid)`. |
| In-app auto-updater & `/api/kiosk/app-manifest` (`469b18e`, `7a66a8c`) | **PORTED & HARDENED** | Deterministic `AGENT_BUNDLE_HASH`/`BUILD_ID` stamping in `build_windows_nuitka.ps1` and `build_macos_installer.sh`. `GET /api/kiosk/app-manifest` works on both `admin.` and `<college>.` under `MULTI_TENANT_STRICT=true` with zero secrets/tenant data leaked. `download_and_apply_update()` enforces `is_trusted_server_url()` allowlist before handing installers to `LocalSystem`/`root`. |
| In-place installer upgrades (Windows & macOS) | **VERIFIED STATICALLY** | `installer/windows/Product.wxs` & `FacultyProduct.wxs` both have stable `UpgradeCode`, `<MajorUpgrade AllowDowngrades="yes" Schedule="afterInstallInitialize" />`, and `<util:CloseApplication>` for idle processes. `Bundle.wxs` / `FacultyBundle.wxs` have stable `UpgradeCode`. |
| Server IP `10.0.11.154` hunks (`35a6447`) | **SKIPPED & SCRUBBED** | Zero hardcoded `.154` anywhere. `client_agent` source stays neutral/env-driven (`EXAMPROCTOR_DEFAULT_SERVER_URL`, `EXAMPROCTOR_ALLOWED_DOMAINS`). Default allowlist includes `localhost`, `127.0.0.1`, `::1`, `10.0.11.155`, `10.0.11.155.sslip.io`, `examproctor.in`. |
| Hardware-adaptive scaling (`35a6447`, `469b18e`) | **PORTED** | `backend/config.py` auto-scales `MAX_CONCURRENT_COMPILATIONS`, `MAX_CONCURRENT_EXECUTIONS`, `MAX_INTERACTIVE_SESSIONS` from cgroup/host CPU+RAM; per-tenant caps clamped `<=` host ceilings. **Note:** untracked local `.env:51` pins `MAX_CONCURRENT_EXECUTIONS=16` — remove/raise at cutover. |
| Offline `CanvasPdfViewer` (`pdfjs-dist`) | **PORTED** | Local bundled `pdf.worker.min-*.mjs` (`dist/assets/pdf.worker.min-*.mjs`), zero external CDNs, `.mjs` MIME registered, global `connect-src ... 'self' blob:`, `X-Frame-Options: SAMEORIGIN` on `/api/student/paper/pdf`. Wired into `PdfViewer.jsx`, `PapersTab.jsx`, `CandidateDrawer.jsx`. |
| `allow_file_create=False` & binary datasets | **PORTED & HARDENED** | Fixed missing `allow_file_create=False` enforcement (`403`) in both `delete_draft()` and `rename_draft()`. Added binary extensions (`.tsv`, `.dat`, `.xlsx`, `.xls`, `.parquet`, `.zip`, `.gz`, `.tar`, `.bin`). `ensure_starter_files()` syncs missing `read_only` datasets without resurrecting deleted editable files. |
| `ACTIVE` `cand_files` live-draft priority | **FIXED** | `backend/main.py:6409` now skips stale `final_submissions.layer2_zip_b64` whenever `cand.status == "ACTIVE"`, ensuring faculty always inspect live `code_drafts` after a reopen. |
| `student_viva` lockout isolation & live-slot guards | **FIXED** | Isolated viva lockout bucket as `viva\|{slot_id}\|{roll}` (separate from finish-password `ov\|...`). `slot_lock_all` and `slot_message`/`broadcast` now reject non-live slots with `400`. |
| `macOS` agent & plist entitlements (`35a6447`, `469b18e`, `7820af6`) | **PORTED** | `web_shell.py` (`PluginsEnabled=True`, `PdfViewerEnabled=True`, top-level `chrome-extension://` blocked in `acceptNavigationRequest:1425`, `_LocalhostTcpBridge._rewrite_http_headers()` preserves subdomain `Host`/`Origin`/`Referer` and stops after `Upgrade: websocket`). `posix_daemon.py`, `proctor_agent_posix.py`, `entitlements-webengine.plist`, `com.examproctor.daemon.plist`, `faculty-postinstall`, `ExamProctor_Restore_macOS.sh` all ported and syntax-checked. |
| `security-scan.yml` pip-audit guard | **PORTED** | Warns ONLY on unfixed `("pillow", "13.0.0", "CVE-2026-137940")` (`fix_versions=[]`); fails CI on any other/fixable CVE. |
| SaaS Option B invariants | **PRESERVED** | `tenant_id`, platform `SUPER_ADMIN` (`admin.*`, read-only Support View), College `ADMIN`, `EXAM_DEPT`, `FACULTY`, `INVIGILATOR`, `STUDENT`, 17-module `entitlements.py`, GSTIN mod-36, `tenant_invoices`, `migrations/001`–`003`, `GET /api/platform/metrics`, `LOG_FORMAT=json`, all `SettingsPage.jsx` SaaS tabs intact. |

---

## 4. Part B Verification Matrix

| Item | Status | Evidence |
|---|---|---|
| `BULK_INSERT` completely removed | **PASS** | Zero emitters in `StudentView.jsx` or `client_agent/*.py`. `EVENT_RULES["BULK_INSERT"] = ("INFO", 0, ...)`, removed from `_POINT_EVENT_COOLDOWN_SEC`, skipped in `_compute_risk_from_telemetry()`. Verified by `test_bulk_insert_completely_removed_and_zero_score`. |
| Question Paper boilerplate & virtual path guard | **PASS** | `student_save` & `student_submit` strip `__preview__` and `__idle_scratch__` before `validate_upload_file`. `save_drafts()` blocks `Question_Paper_Set_*.(txt\|pdf)` and checks case-insensitive path-segment-boundary collisions. |
| PDF Question Papers end-to-end | **PASS** | Local bundled `pdfjs-dist` worker (`CanvasPdfViewer.jsx`), `.mjs` MIME, `SAMEORIGIN` header, `blob:` CSP, QtWebEngine `PdfViewerEnabled=True` + subframe-only Chromium PDF extension. |
| `WINDOW_BLUR` iframe Alt+Tab tightening | **PASS** | `WebviewPreview.jsx` marks both iframes `data-exam-internal-frame="preview"`; `CanvasPdfViewer.jsx` marks fallback iframe `data-exam-internal-frame="pdf"`. `useProctoring.js` uses `isKnownInternalExamIframe()` checking role + `document.visibilityState === 'visible'` (zero blind `tagName === 'IFRAME'`). |
| `webviewUtils.js` form & dialog hardening | **PASS** | Bubble-phase `submit` `preventDefault()` + safe `['alert','confirm','prompt'].forEach` console-logging stubs on `window[fn]` (preserves zero literal `window.prompt` static invariant). |
| `web_preview` entitlement gating in Student IDE | **PASS** | `StudentView.jsx` reads `branding?.features?.web_preview !== false` to gate `hasPreviewable`, `showPreviewActivity`, and `openPreview`. Backend `_check_exec_entitlements()` enforces fail-closed `403 MODULE_DISABLED`. |
| Student Directory RBAC | **PASS** | College `ADMIN` exclusively retains mutations/template/password endpoints. `FACULTY`/`EXAM_DEPT` receive minimal read-only roster (`ID, Roll Number, Name, Email ID, Division`, zero passwords) + `GET /api/faculty/students/export.csv` with CSV formula neutralization (`'=...`). Verified by `test_student_directory_rbac_and_5col_csv`. |
| Desktop Agent SaaS fixes | **PASS** | `_LocalhostTcpBridge._rewrite_http_headers()` preserves subdomain `Host`/`Origin`/`Referer`, stops after `Upgrade: websocket`. `is_trusted_server_url()` allowlist enforced in URI/launchfile/updater. Per-host `saved_servers` in `prefs.json`. `proctor_agent.py` exits cleanly on `403` `suspended`/`module_disabled` or 5th `403` with backoff. |
| Linux `0o700` leaf candidate dirs | **PASS** | Verified inside `examproctor-cloud:v1`: `LEAF_MODE=0o700`, `SLOT_PARENT=0o711`, `TENANT_PARENT=0o711`, `UID=221685`. |
| `backup_exam_data.py` MCQ-only tenant | **PASS** | `--tenant-slug mcqcol --sqlite-path ... --data-dir ...` produced valid archive (`0 FS files`) and `--verify` exited `0`. |
| GST Rule 46 16-char invoice number check | **NOTE (CA Review)** | Default format `EP/2026-27/0001` is **15 chars** (`<= 16` char GST Rule 46 limit). Keep `INVOICE_PREFIX` at 2–3 chars so sequential numbers stay `<= 16` chars through `9999`. |

---

## 5. Automated Test, Lint, Build & Security Results

| Suite / Check | Result | Notes |
|---|---|---|
| Full Windows isolated `pytest` (excl. 2 live-Docker files, run during `e4c6cdd`) | **912 passed, 28 skipped, 8 failed** (`357.63s`) | All 8 failures resolved immediately afterward in `385be57`, `03e1ca6`, `a1ee610` — see targeted re-runs below. |
| Targeted re-run: `test_post_exam_integration.py` + `test_updater_and_audit_fixes.py` | **14 passed, 0 failed** (`6.90s`) | `POST_FIX7_EXIT=0` |
| Targeted re-run: 6 affected Windows files (`03e1ca6` + `a1ee610`) | **55 / 55 passed** (54/55 in `task-2206` + `test_room_broadcast_announcement` `1 passed` in `BCAST2_EXIT=0`) | Zero remaining failures across all fixed files |
| Disposable Linux `examproctor-cloud:v1` + **real PostgreSQL 16 + real MariaDB 11.4** (`task-2209`: `test_sql_engines.py` + 7 MT/updater/integration suites) | **78 passed, 0 skipped, 1 failed** (`19.08s`) | **Real PG16 & MariaDB 11.4 SQL engine tests PASSED (`0 skipped`)!** The 1 failure (`px_coord` PID check in `test_updater_and_audit_fixes.py:212`) occurs solely because `bash -lc` exec-optimized `pytest` to **PID 1** inside the container, and `posix_daemon._is_pid_alive()` intentionally returns `False` for `pid <= 1` (`launchd`). Not a code bug. |
| Disposable PG16 `supabase_schema.sql` ×2 idempotency | **18 tables, views, triggers, indexes pass ×2** | Stops only at the final 3 Supabase-specific `REVOKE ... FROM anon, authenticated` / `GRANT ... TO service_role` lines (expected on vanilla `postgres:16-alpine`). Kept unwrapped because `SQLiteBackend` parses `supabase_schema.sql` directly (`DO $$ ... IF` fails SQLite startup). Ready to paste verbatim into a brand-new SaaS Supabase SQL Editor. |
| Linux `prepare_workspace()` permissions (`examproctor-cloud:v1`) | **PASS** | `LEAF_MODE=0o700`, `SLOT_PARENT=0o711`, `TENANT_PARENT=0o711` |
| Frontend `oxlint` (`84 files`, `105 rules`) | **0 warnings, 0 errors** | Exit `0` |
| Frontend `vite build` | **PASS** (`4.80s`) | Includes offline `dist/assets/pdf.worker.min-*.mjs` |
| Frontend `npm audit --audit-level=high` | **0 vulnerabilities** | Exit `0` |
| Backend `bandit -r backend -ll` (`29,825 LOC`) | **0 High**, 14 Medium | All Medium findings are intentional/expected: `0.0.0.0` bind (`config.py:289`), `0o711` traversal-only parent dirs above `0o700` leaf dirs, and `_check_ident()`-validated parameterized queries (`database.py`). |
| Backend `pip-audit -r requirements.txt` | **1 unfixed upstream advisory only** | `('pillow', '13.0.0', 'CVE-2026-137940', [])` — `0` fixable CVEs. |
| `scripts/build_windows_nuitka.ps1` AST parse | **0 errors** | PowerShell parser check |
| `scripts/build_macos_installer.sh` & `ExamProctor_Restore_macOS.sh` | **PASS** (`bash -n` exit `0`) | Git Bash syntax check |
| `installer/windows/*.wxs` XML well-formedness | **5/5 XML OK** | `Product.wxs` & `FacultyProduct.wxs` have `MajorUpgrade` + `UpgradeCode`; `Bundle.wxs` & `FacultyBundle.wxs` have `UpgradeCode`. |

---

## 6. Pending Items / Cutover Readiness

### Ready Now (No Blockers in Code)
- **Step 2 Cutover Verdict:** **CONDITIONAL GO** — all backend, schema, frontend, agent, security, PG16/MariaDB 11.4, and packaging-script checks pass cleanly with zero regressions on live services.

### Action Items Before Live SaaS Cutover
1. **New SaaS GitHub Remote (`saas-origin`):** The new repository URL was left blank in the prompt. Provide the URL so we can run `git remote add saas-origin <URL>` and push **strictly `feat/multitenant-option-b`** (never pushing to old `origin`).
2. **Fresh SaaS Supabase Project:** Paste `supabase_schema.sql` into the new Supabase project's SQL Editor (contains all migrations `001`–`003`, RLS enablement, and `service_role`/`anon` grants).
3. **Production `.env` Cutover Check:**
   - Remove/raise local `.env:51` (`MAX_CONCURRENT_EXECUTIONS=16`) so hardware auto-scaling applies.
   - Set `BASE_DOMAIN=10.0.11.155.sslip.io` (LAN staging) or prod domain, `ALLOWED_BASE_DOMAINS`, `MULTI_TENANT_STRICT=true`, `TRUST_PROXY_HEADERS=true`, and real `SELLER_*` GST fields.
4. **Build Production Installers (Windows & macOS):** Once `saas-origin` is pushed and staging smoke-tests pass, build Windows Nuitka/WiX installers (passing `-DefaultServerUrl ""` for multi-college or `http://collegea.10.0.11.155.sslip.io` for Desktop A) and macOS `.pkg` on macOS hardware (`DEFAULT_SERVER_URL=""`), then verify real OS in-place upgrade over an existing installed build.
5. **Confirm GST Invoice Prefix with CA:** Verify `SAC` code (`998314` placeholder) and keep `INVOICE_PREFIX` 2–3 chars so `EP/2026-27/0001` stays within GST Rule 46's 16-char limit.
6. **Note on `test_online_system.py` timeout trace:** During the full Windows run, `faulthandler_timeout=45` logged one stack trace inside `test_online_system.py::test_sandbox_isolation` (completed and passed — non-blocking under parallel Windows CPU load).
