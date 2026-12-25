# ExamProctor

> **Proctored Cross-Platform Desktop Examination Platform, Polyglot Execution Sandbox & Real-Time Invigilation System**

---

## Project Overview

**ExamProctor** is a Bring-Your-Own-Device (BYOD) and laboratory university examination platform built for high-integrity **programming, SQL database, data science/AI, and MCQ/MSQ assessments**. It combines a hardened **FastAPI** backend, an **isolated Linux polyglot + GPU sandbox**, a **React + Monaco + xterm.js** frontend, and **native PySide6/QtWebEngine desktop applications** backed by privileged OS recovery daemons on Windows and macOS.

Standard external browsers (Chrome, Edge, Firefox, Safari) serve the Public Showcase Website on public hosts, student identity verification, portal browsing, published transcript/grade review, installer/recovery downloads, and browser-accessible `/faculty` exam administration/monitoring—while never modifying browser policies. Live locked student examinations (`require_agent=true`) run strictly inside the dedicated native desktop application.

---

## Core Capabilities

* **Isolated Role-Specific Native Desktop Applications:**
  * **Student App (`ExamProctor.exe` / `ExamProctor.app`):** Opens maximized/full-screen with an interactive Student Portal (Live/Upcoming/Completed slots, Results & Transcripts, native-app-only `isStudentNative` Pre-Exam OS/Hardware & Bluetooth Permission Pre-Flight + System Check, Profile & Password management) using strictly ephemeral per-launch storage so closing the app or Chrome requires re-authentication, and transitions into a hardened borderless kiosk browser backed by decoupled OS input hooks.
  * **Faculty App (`ExamProctorFaculty.exe` / `ExamProctor Faculty.app`):** Zero-lockdown native command center (full slot management, monitoring, grading, and exports work in both the desktop app and `/faculty` browser portal; live student exams require the desktop app when `require_agent=true`) for exam authoring, slot lifecycle management (`DRAFT` → `LAUNCHED` → `COMPLETED`), live candidate webcam/anomaly monitoring, hardware MAC + IP session forensics, similarity analysis, evaluation, printable candidate slips, selective marks vs. transcript publishing, and evidence exports.
  * **Emergency Workstation Recovery:** Built-in atomic checkpoints (`recovery_checkpoint.json`) with privileged services (`ExamProctorService` / `com.examproctor.daemon`), a **5-minute (300s)** server-offline auto-restore failsafe (preserving zero anomaly penalty and recording MAC on reconnect), `examproctor://restore` deep-link / `--restore` CLI recovery, and downloadable standalone OS recovery scripts ([ExamProctor_Restore_Windows.bat](scripts/ExamProctor_Restore_Windows.bat) and [ExamProctor_Restore_macOS.sh](scripts/ExamProctor_Restore_macOS.sh)).
* **16-Language Polyglot & Web Preview Targets + Live SQL Engines:**
  * Isolated Linux execution per candidate UID (`200000+`) with `iptables` kernel egress filtering (`CAP_NET_ADMIN`) restricting outbound traffic strictly to internal MariaDB/MySQL and PostgreSQL containers.
  * Supports **Python 3** (NumPy, Pandas, SciPy, SymPy, Statsmodels, Scikit-learn, Matplotlib, Seaborn, PyTorch, TensorFlow, OpenCV, NetworkX, Flask), **C (GCC)**, **C++ (G++ w/ PCH)**, **Java 17**, **JavaScript (Node.js)**, **TypeScript**, **Go**, **Rust**, **PHP**, **Ruby**, **R**, **Bash**, **SQL** (MariaDB/MySQL, PostgreSQL 16, SQLite), plus sandboxed live preview targets for **HTML5**, **CSS3**, and **React (JSX/TSX)**—with optional NVIDIA CUDA/GPU container acceleration.
* **Hybrid Multi-Tenant SaaS Database Engine:**
  * Single repository abstraction supporting **Supabase (PostgREST + PostgreSQL 17.12)** and local **SQLite**, initialized from one consolidated, non-destructive, seed-free [supabase_schema.sql](supabase_schema.sql) (19 RLS-locked tables incl. append-only `invoice_payments`, 2 `security_invoker=true` views, 5 locked trigger functions + 3 locked atomic RPCs `merge_mcq_response`/`increment_candidate_keystrokes`/`rename_candidate_draft` with `SET search_path = public, pg_temp`, 6 enabled user triggers, 74 indexes, 0 policies, zero extra migrations on fresh installs; `migrations/001`–`011` kept for upgrading older databases — upgrade order `006` → `007` → `008` → `009` → `010` → `011`; note `audit_log` append-only trigger + `ON DELETE RESTRICT` means audited test colleges should be set to `SUSPENDED`/archived rather than hard-deleted) without split-brain mid-session fallbacks.
  * **Post-Wipe Bootstrap Model:** Sole active platform `SUPER_ADMIN` (`tenant_id = NULL`, configured via `PLATFORM_ADMIN_EMAIL` / `PLATFORM_ADMIN_PASSWORD` with zero credentials stored in docs), auto-seeded `tenant-default` (`slug='default'`) with `SEED_DEFAULT_ADMIN=false`, and zero pre-onboarded customer tenants (ready to add colleges via the Founder Console **Add College** wizard). Global `system_settings` also stores the dynamic **Public Showcase Website** CMS (`public_site_config`, `public_site_partners`, `public_site_asset:*`, `public_site_inquiries`) served on bare IP / bare `BASE_DOMAIN` / `www.<BASE_DOMAIN>` via `scripts/seed_public_site.py` (`--backend sqlite|supabase`) with zero fake domain rows.
* **Proctoring, Integrity, Auto-Update & Accessibility Compliance:**
  * Server-authoritative countdown timers with Pause-for-Viva, late-entry windows (30-minute default on new slots), per-candidate extensions, tiered anomaly & episode-aware dedup policy (kiosk-blocked switch/gesture attempts & silent OS/AV helpers = `0 pts INFO`; unknown visible foreground popups = `1 pt WARN`; high-risk prohibited apps = `2 pts HIGH` with slow-kill + helper dedup; deliberate relaunch scores anew; `BULK_INSERT` removed), `auto_lock` toggle, webcam absence exemption (`CAMERA_HARDWARE_ABSENT`, 0 pts), Bluetooth lockdown & restoration, hardware MAC capture & mid-exam `DEVICE_MAC_CHANGED` detection, and multi-finger trackpad gesture suppression.
  * **Security, Billing & Observability:** Argon2id password hashing (`m=19456 KiB, t=2, p=1`) with bounded `asyncio.Semaphore` + dedicated `ThreadPoolExecutor` (tuned **`UVICORN_WORKERS=3` × `MAX_CONCURRENT_PASSWORD_HASHES=2`** = `6` concurrent hashes across 6 physical cores; set `UVICORN_WORKERS=4` for 500–1,000 VU surge headroom), idempotent multi-worker `seed()` on empty DBs, and transparent rehash-on-login from legacy PBKDF2-SHA256; **`54/54` strict Pydantic request models** (`extra="forbid"`); **opaque 60s signed download tickets** (`dt1.`, raw session JWTs rejected `401` on `?token=`); **AES-GCM `enc:v1:` encryption at rest** for `exam_slots` PINs with safe rotation helper ([scripts/reencrypt_slot_pins.py](scripts/reencrypt_slot_pins.py)); **self-hosted Valkey `exam-redis` (`valkey/valkey:9.2-alpine`, `redis==8.2.1`, `192m` limit / `128mb` maxmemory, `--maxmemory-policy noeviction`)** backing multi-worker `EventHub` Pub/Sub fan-out, `AccountLockout`, shared job states (`_eval_jobs`/`_export_jobs`), `_faculty_cache_gen` & tenant cache epoch (`ep:fcgen:__tenant__`) invalidation, atomic desktop launch/bootstrap tickets (`ep:tkt:*`, `GETDEL`), sole-`SUPER_ADMIN` distributed lock (`plat_admin`), 60s cross-worker `SUPPORT_VIEW_READ` debounce (`ep:dbnc:sv:*`), `worker+cluster` HTTP latency metrics, and presence sync via `backend/shared_state.py` (internal network only, zero host-published ports, graceful in-memory fallback when `REDIS_URL` unset); `exam-server` runs `cap_drop: [ALL]` + 8 minimal `cap_add`; global `system_settings` **Platform Branding** (`GET/PUT /api/platform/branding`, never leaking to college tenants) + `SUPER_ADMIN_LOGIN` / `PLATFORM_ADMIN_LOGOUT` audit actions + `student_avatars` upload gating on both student and faculty profiles; **opt-in Cloudflare Turnstile** (`TURNSTILE_ENABLED=false` default; zero external CDN/API calls on LAN unless explicitly configured); server-enforced staff idle timeout (`FACULTY_IDLE_TIMEOUT_MINUTES=120`); optional `ENABLE_API_DOCS` gating; offline **B2B bank-transfer GST invoicing** (Rule 46 fields, FY-unique `≤16`-char `EP/YYYY-YY/XXXX` serial validated before sequence allocation, SAC default `998315` pending CA review, `invoice_payments` append-only UTR ledger with cross-invoice duplicate check, mixed-rate effective unit price, TDS note for Income-tax Act 2025 Sec. 393(1), `DRAFT → ISSUED → PARTIALLY_PAID → PAID / VOID` requiring `credit_note_ref` for voiding paid invoices, zero payment gateways); DPDP Rules 2025 student export & anonymization APIs + UI (paginated past 200 rows); `X-Robots-Tag: noindex, nofollow, noarchive` + `robots.txt` + `Vary: Host, Authorization`; 19-route API pagination (`limit`/`offset`/`X-Total-Count`); and `SLOW_QUERY_THRESHOLD_MS=250` JSON logging + `worker+cluster` `p50`/`p95`/`p99` ring-buffer metrics.
  * CI-stamped auto-versioned native installers (**`1.0.2`** baseline on `develop`; formula `1.0.max(1, run_number - 39)`) with `release-meta.json` manifest discovery (`GET /api/kiosk/app-manifest?os_name=windows|macos`, no `.env` `APP_VERSION` pinning, no-downgrade semver comparison) and SHA-256 verified **"Restart to Update"** (Windows `ExamProctorService` / Burn `UpgradeCode` upgrade; macOS `LaunchDaemon` `.pkg` upgrade preserving `in.universalai` bundle ID and TCC grants — see [deploy/ubuntu/ROLLBACK_RUNBOOK.md](deploy/ubuntu/ROLLBACK_RUNBOOK.md)).
  * HMAC-SHA256 evidence sealing (canonical `sort_keys=True` `metadata_json` surviving PostgreSQL `JSONB` key reordering with `raw_container=""`), AST/token similarity comparison, offline Monaco IntelliSense across **16 targets (`13` sandbox runtimes + `3` live web preview)**, `StudentsPage` pagination (`50` / `100` per page) with strict 5-column read-only UTF-8 BOM CSV roster (`ID, Roll Number, Name, Email ID, Division`) for `FACULTY`/`EXAM_DEPT`, soft-archive vs. hard-delete slot protection preserving `audit_log` and `semester_billing_ledger`, and multi-tenant role separation (`SUPER_ADMIN` platform scope, plus tenant-scoped `ADMIN`, `EXAM_DEPT`, `FACULTY`, `INVIGILATOR`, and `STUDENT`).
* **Platform Support Matrix (Linux Scope):**
  * **Active Testing Host (Desktop A — Windows + Docker Desktop/WSL2):** 6 physical cores / 12 threads, 16 GB RAM (`.wslconfig` `memory=10GB`), `~250 GB` SSD (Compose defaults `exam-server` `4.5` CPUs / `6g` RAM; Desktop A `.env` tuned to `5.0` CPUs / `7g` RAM; all 4 services using `json-file` `10m × 3` log rotation so SSD stays lean; unused secondary `1 TB` HDD reserved strictly as future backup/archive destination). Ubuntu Compose/runbooks in `deploy/` serve as **future post-testing production reference**.
  * **Linux Server / Docker:** Fully supported (`exam-server` + `exam-redis` Valkey + `exam-mysql` + `exam-postgres` with per-UID `iptables` isolation).
  * **Linux Desktop Client:** Not supported as a native kiosk app (Windows x64 and macOS `arm64`/`x86_64` only).

---

## Technology Stack

| Layer | Technologies |
|---|---|
| **Backend API & Sandbox** | Python 3.12, FastAPI, Uvicorn, Pydantic v2, `argon2-cffi`, `redis` (Valkey client), Pillow, httpx, Cryptography, PyCryptodome, PyMySQL, psycopg2-binary, OpenPyXL, psutil |
| **Frontend SPA** | React 19, Vite 8, Monaco Editor, xterm.js, Babel Standalone, Lucide Icons |
| **Desktop Shells & Daemons** | PySide6 (`QtWebEngineWidgets` / `QtWebChannel`), Nuitka, PyObjC/AppKit/CoreGraphics (macOS), Win32 `ctypes`/WMI/COM (Windows), WiX v5.0.2 (`.msi`/`.exe`), macOS `pkgbuild`/`productbuild` (`.pkg`/`.dmg`) |
| **Databases & Runtime** | Supabase (PostgreSQL 17 + PostgREST), SQLite, Valkey 9.2 (`exam-redis`), MariaDB 11.4 LTS (`exam-mysql`), PostgreSQL 16/17 (`exam-postgres`), Docker & Compose |

---

## Campus Lab DNS Quick Check (`*.sslip.io` / Custom Domain)

From any student/faculty laptop on campus Wi-Fi, verify wildcard subdomain resolution before the exam:

```powershell
# Windows (Command Prompt / PowerShell)
nslookup admin.<BASE_DOMAIN>
nslookup <college-slug>.<BASE_DOMAIN>
curl.exe -i -H "Host: <college-slug>.<BASE_DOMAIN>" http://<SERVER_LAN_IP>/api/public/branding
curl.exe -i -H "Host: unknown.<BASE_DOMAIN>" http://<SERVER_LAN_IP>/api/public/branding
curl.exe -s "http://<college-slug>.<BASE_DOMAIN>/api/kiosk/app-manifest?os_name=windows&arch=x64&current_version=1.0.1"
curl.exe -I "http://<college-slug>.<BASE_DOMAIN>/api/kiosk/installer/windows?arch=x64&format=msi"
```

```bash
# macOS
nslookup admin.<BASE_DOMAIN>
nslookup <college-slug>.<BASE_DOMAIN>
curl -i http://<college-slug>.<BASE_DOMAIN>/api/health/ready
```

Both must resolve to the exam server LAN/public IP (no router DNS-rebinding block). *(If a lab PC previously had `1.0.20` installed, uninstall it before installing the `1.0.2` baseline.)*

## External Production Launch Gates (Post-LAN)

Before public internet rollout beyond campus LAN testing, complete: custom domain + wildcard TLS (`FORCE_HTTPS=true`, Caddy/Cloudflare), rebuild `client_agent/` installers with the public domain baked into `_trusted_domain_patterns()` (keeping `1.0.1` intact for LAN testing), Ed25519 manifest signing, Authenticode & Apple Developer ID code-signing certificates, Supabase Pro PITR backups (Compute Medium+ recommended for >200 simultaneous logins; pair with staggered exam-start windows, dedicated Argon2id worker scaling, and `REDIS_URL` rate limits), S3/R2 offload for inline base64 media/ZIPs, off-host automated backup node, CA review of GST/SAC (`998315` vs `998314`) invoices & Sec. 393(1) TDS handling, DPDP Rules 2025 privacy/retention legal sign-off (full compliance May 13, 2027), `pillow>=13.1.x` upgrade watch (`CVE-2026-137940` — `ImageMath`/TIFF path is not invoked; Pillow is used strictly for header-validated PNG/JPEG/WEBP/GIF upload checks), and physical Windows/macOS lab hardware kiosk checks.

---

## Repository Structure

* `backend/` — FastAPI server (`main.py`, `platform_api.py`), exam domain service (`exam_service.py`), tenant context (`tenant_context.py`), entitlements (`entitlements.py`), bank-transfer GST invoicing (`invoice_service.py`), Valkey multi-worker state sync (`shared_state.py`), Supabase/SQLite repository (`database.py`), polyglot UID sandbox, SQL engine connectors, grading, snapshot manager, and canonical-JSON HMAC evidence packager (`evidence_packager.py`).
* `migrations/` & `supabase_schema.sql` — Consolidated PG 17.12 schema (19 tables, 0 seeds; sandbox runs PG `16.14` with `client-17`) plus historical/upgrade scripts `001`–`011` (`006` → `007` → `008` → `009` → `010` → `011`).
* `frontend/` — React SPA with Student Portal, Locked Exam IDE (16-language offline IntelliSense parity matching exact container runtimes: Python `3.12.8`, Node `18.20.4`/React 18–19 `.d.ts`, GCC/G++ `12.2.0`, OpenJDK `17`, Go `1.19.8`, Rust `1.63.0`, PHP `8.2.37`, Ruby `3.1.2`, R `4.2.2` 14 base pkgs, Bash `5.2.15`, SQLite/MariaDB/PG 3-dialect SQL, HTML/CSS), MCQ Views, Recovery Portal, Faculty Command Center (`facultyDefaults.js`, archive-aware `DeleteSlotModal.jsx`), and Super Admin Console (`20` entitlements, 4 DB-heavy default `false` for new colleges; `0` axe-core WCAG 2.2 AA violations across scanned Public Site, CMS, Platform Admin, Faculty, Student IDE, and Student MCQ portals).
* `deploy/` — Future post-testing Ubuntu production Compose reference, migration checklist, and [deploy/ubuntu/ROLLBACK_RUNBOOK.md](deploy/ubuntu/ROLLBACK_RUNBOOK.md).
* `client_agent/` — Native QtWebEngine desktop shell (`web_shell.py`), unified CLI/URI/GUI entrypoint (`app_main.py`), Windows & POSIX proctoring watchdogs (`proctor_agent.py`, `proctor_agent_posix.py`), privileged recovery daemons (`windows_service.py`, `posix_daemon.py`), and `logging_setup.py`.
* `agent/` — Cross-platform platform helper abstractions (`agent_windows.py`, `agent_macos.py`, `agent_linux.py`, `cross_platform_agent.py`).
* `installer/` — WiX v5 XML definitions, branded UI themes, macOS entitlements, component property lists, `LaunchDaemon` plist, and package pre/postinstall scripts.
* `scripts/` — Native installer build scripts (`build_windows_nuitka.ps1`, `build_macos_installer.sh`), Public Showcase CMS seeder (`seed_public_site.py`), backup helper (`backup_exam_data.py`), `APP_SECRET_KEY` / slot PIN re-encryption helper (`reencrypt_slot_pins.py`), and standalone emergency restore scripts (`ExamProctor_Restore_Windows.bat`, `ExamProctor_Restore_macOS.sh`).
* `tests/` — Automated backend, security, sandbox, SQL, WebSocket, frontend integration, and cross-platform agent verification suites.

---

For deep technical architecture, API maps, schema specifications, security mechanisms, and packaging internals, see [ARCHITECTURE.md](ARCHITECTURE.md).
