# ExamProctor — Technical Architecture & System Reference

---

## Table of Contents

1. [System Topology & Container Architecture](#1-system-topology--container-architecture)
2. [Backend Architecture (`backend/`)](#2-backend-architecture-backend)
3. [Polyglot Execution Sandbox & Kernel Network Isolation](#3-polyglot-execution-sandbox--kernel-network-isolation)
4. [Native Desktop Shells & Privileged Recovery Daemons (`client_agent/`)](#4-native-desktop-shells--privileged-recovery-daemons-client_agent)
5. [Security Model, Proctoring Policies & Failsafe Architecture](#5-security-model-proctoring-policies--failsafe-architecture)
6. [Frontend React SPA Architecture (`frontend/`)](#6-frontend-react-spa-architecture-frontend)
7. [Database Schema & Indexing (`supabase_schema.sql`)](#7-database-schema--indexing-supabase_schemasql)
8. [HTTP & WebSocket API Reference](#8-http--websocket-api-reference)
9. [Native Installer Packaging & CI/CD Workflows](#9-native-installer-packaging--cicd-workflows)

---

## 1. System Topology & Container Architecture

ExamProctor uses a client-server architecture designed to operate reliably over institutional LANs, Wi-Fi networks, or mobile hotspots without requiring external internet CDNs at exam time:

```text
+------------------------------------------------------------------------------+
|  Student / Faculty Workstation (Windows x64 | macOS Apple Silicon & Intel)   |
|                                                                              |
|  Student App:  ExamProctor.exe / ExamProctor.app                             |
|    - Embedded PySide6 QtWebEngine (ExamProctor/2.0)                          |
|    - QWebChannel bridge (window.ExamProctorShell)                            |
|    - Persistent Portal profile -> Ephemeral RAM-only Exam profile            |
|    - Low-level input & foreground hooks (WH_KEYBOARD_LL / CGEventTap)        |
|    - Privileged Daemon: ExamProctorService (LocalSystem) / LaunchDaemon      |
|                                                                              |
|  Faculty App:  ExamProctorFaculty.exe / ExamProctor Faculty.app              |
|    - Zero-lockdown Command Center (ExamProctorFaculty/2.0)                   |
|    - Isolated WebEngine storage & config; no privileged service/hooks        |
+---------------------------------------+--------------------------------------+
                                        |
                                        | HTTP / WebSocket (Port 80 reverse proxy -> Container: 8000)
                                        | (WebEngine loopback TCP proxy bridges LAN HTTP -> 127.0.0.1 for WebRTC)
                                        v
+------------------------------------------------------------------------------+
|  Docker Compose Stack (`examproctor`, docker-compose.yml)                    |
|                                                                              |
|  [exam-server] (examproctor-cloud:v1)                                        |
|    - Public Showcase host (bare IP / apex / www) + tenant/admin subdomains   |
|    - FastAPI + Uvicorn (HTTP/WS, 8000) + Pre-built Vite/React bundle         |
|    - 16-Language Targets (GCC, G++, Java 17, Node/TS, Go, Rust, PHP, etc. + HTML/CSS/React) |
|    - Polyglot Sandbox: Per-student POSIX UIDs (200000..249999) via setuid()  |
|    - Egress Firewall: docker-entrypoint.sh iptables rules (CAP_NET_ADMIN)    |
|    - Optional GPU Pass-through: docker-compose.gpu.yml (CUDA / PyTorch / TF) |
|                                                                              |
|  [exam-redis] (valkey/valkey:9.2-alpine, internal network only, port 6379)   |
|  [exam-mysql] (mariadb:11.4, internal network only, port 3306)               |
|  [exam-postgres] (postgres:16.14-alpine, internal network only, port 5432)   |
+---------------------------------------+--------------------------------------+
                                        |
                                        v
+------------------------------------------------------------------------------+
|  Persistence Layer (`backend/database.py`)                                   |
|    - Supabase PostgREST / PostgreSQL (production multi-slot persistence)     |
|    - Local SQLite (`local_exam_store_v7.sqlite3`) via identical schema       |
+------------------------------------------------------------------------------+
```

### Container Services (`docker-compose.yml` & `Dockerfile`)

1. **`exam-server`** (`python:3.12.8-slim-bookworm`, multi-stage build with `node:22.18.0-bookworm-slim` frontend stage):
   * Serves API routes (`/api/*`), WebSockets (`/ws/*`), native installer payloads (`release-assets/`), emergency recovery scripts (`scripts/`), and the static React SPA (`/app/frontend/dist`).
   * Configured with `cap_drop: [ALL]` + 8 minimal `cap_add` (`NET_ADMIN`, `NET_RAW`, `SETUID`, `SETGID`, `CHOWN`, `FOWNER`, `DAC_OVERRIDE`, `KILL`), `no-new-privileges:true`, `nofile` ulimit `65536`, Compose defaults `4.5` CPUs / `6G` RAM (Desktop A `.env` tuned to `5.0` CPUs / `7g` RAM; publishes `0.0.0.0:8473:8000` with Windows `netsh portproxy` forwarding `0.0.0.0:80 -> 127.0.0.1:8473` — verify Windows Firewall restricts direct LAN access to `8473` if only port `80` should be exposed; `json-file` `10m × 3` log rotation across all 4 services; upgraded to `4.0` CPUs / `8G` RAM / `2gb` `/dev/shm` under `docker-compose.gpu.yml`), and a `/tmp` `tmpfs` (`1G`, `noexec,nosuid,nodev`).
   * Bootstrapped by `tini` + `docker-entrypoint.sh`, which enforces kernel egress rules, registers NVIDIA/WSL2 CUDA libraries (`/etc/ld.so.conf.d/01-nvidia-runtime.conf`), and restricts permissions across `/app/backend`, `/app/data`, and `/app/scripts`.
2. **`exam-redis`** (`valkey/valkey:9.2-alpine`):
   * Internal-only Valkey 9.2 instance (`192m` limit / `128mb` maxmemory, `--maxmemory-policy noeviction`, zero host-published ports) backing multi-worker `EventHub` Pub/Sub, `AccountLockout`, shared jobs (`_eval_jobs`/`_export_jobs`), cache generation counters (`_faculty_cache_gen`, `ep:fcgen:__tenant__`), atomic launch/bootstrap tickets (`ep:tkt:*`), `SUPPORT_VIEW_READ` debounce, idle tracking, cluster HTTP metrics, and TTL presence sync.
3. **`exam-mysql`** (`mariadb:11.4`):
   * Dedicated MySQL-compatible sandbox database server for candidate SQL assessments and interactive SQL shells (`max-connections=800`, `max-statement-time=60s`, `utf8mb4`, `lower-case-table-names=1`). Never exposed outside Docker network.
4. **`exam-postgres`** (`postgres:16.14-alpine`):
   * Dedicated PostgreSQL 16 sandbox database server (`max_connections=600`, `statement_timeout=60000ms`, default DB `examlab`). Never exposed outside Docker network.

---

## 2. Backend Architecture (`backend/`)

The backend separates HTTP/WebSocket transport (`main.py`), domain logic (`exam_service.py`), storage (`database.py`), security (`security.py`), and execution/grading helpers into focused modules:

| Module | Responsibility |
|---|---|
| **`backend/config.py`** | Loads `.env` and `backend/.env`, resolves `PROJECT_ROOT`, `DATA_DIR`, `REACT_DIST_DIR`, `CLIENT_AGENT_DIR`, ephemeral secrets, database selection (`DB_BACKEND`), concurrency caps, timeout bounds, `PUBLIC_SITE_ALLOW_INDEXING`, `SMTP_*`, `TURNSTILE_*`, `SELLER_*`, and strict HTTP proxy settings. |
| **`backend/main.py`** | FastAPI entrypoint (227 routes) defining middleware (`_SelectiveGZipMiddleware`, CORS, `X-Request-ID`, strict proxy HTTPS redirect, DDoS token-bucket flood shield `TokenBucketShield`, `_DownloadGuard`, `_WsConnectionGuard`), Pydantic request models, REST routes, WebSocket handlers, `release-meta.json`-aware native installer manifest (`GET /api/kiosk/app-manifest?os_name=windows|macos`), and emergency `.bat`/`.sh` script routes. |
| **`backend/public_site.py`** | Public Showcase Website & Founder CMS router (15 routes: 4 `/api/public/*` + 11 `/api/platform/website*`) serving CMS JSON, marquee partner logos, Pillow `4096×4096` header/magic-byte validated WebP assets (`<=500 KB`), and rate-limited (`5/hr/IP`) Contact Sales inbox with honeypot & optional Turnstile/SMTP. |
| **`backend/turnstile.py`** | Opt-in Cloudflare Turnstile siteverify helper (`TURNSTILE_ENABLED=false` default; exact-hostname matching, timeout & fail-closed default, zero outbound calls on LAN). |
| **`backend/main_state.py`** | Shared mutable server runtime state (`BOOT_TIME`, in-memory presence/WebSocket registry `presence`, worker+cluster HTTP latency metrics rollups) tracking connected candidates, heartbeats, active epochs, and live faculty monitors. |
| **`backend/shared_state.py`** | Valkey-backed multi-worker synchronization layer (`job_set`/`job_get`/`job_delete`/`job_list`, `cache_gen_get`/`cache_gen_bump`, `presence_update`/`presence_get`, `candidate_lock`, `debounce_acquire`, `redis_health_status`, `idle_touch`/`idle_set`, `http_metric_record`/`http_metrics_cluster_snapshot`, and atomic `ticket_set`/`ticket_pop` via `GETDEL` on `ep:tkt:*`) with 10s circuit-breaker and in-memory fallback when `REDIS_URL` is unset. |
| **`backend/exam_service.py`** | Core domain engine (`service` singleton): idempotent multi-worker `seed()`, slot lifecycle state machine (`DRAFT` → `LAUNCHED` → `COMPLETED` + soft-archive vs. hard-delete returning `archived`/`deleted`), candidate enrollment, portal authentication, Valkey-shared single-use launch/bootstrap tickets, `session_epoch` eviction, server-authoritative timers (with viva pause and per-student extensions), telemetry event rules (`EVENT_RULES`) & weighted auto-lock, auto-submission/unsubmit (counting active pause time), `slot_lock_for()`-guarded `shuffle_sets()`, `INVIGILATOR` locked-reset guard, Pillow `4096×4096` guard on `validate_profile_pic_b64`, paginated DPDP export/anonymize (scrubbing `candidates.agent_info` & `security_telemetry`), and audit logging. |
| **`backend/database.py`** | Thread-safe repository interface (`repo`) implemented identically by `SupabaseBackend` (pooled `httpx` PostgREST client with retry logic, `PGRST204` missing-column fallback, `ReadTimeout` non-idempotent POST protection, and explicit HTTP error propagation) and `SQLiteBackend` (runtime translator for `supabase_schema.sql` with boolean/JSON column round-tripping and write locks). Chosen deterministically at startup—zero split-brain fallback. |
| **`backend/security.py`** | Password hashing (**Argon2id** `m=19456 KiB, t=2, p=1` with dedicated bounded `pw_hash` `ThreadPoolExecutor` + per-loop `asyncio.Semaphore(MAX_CONCURRENT_PASSWORD_HASHES=2)` default × `UVICORN_WORKERS=3` = `6` concurrent hashes so async logins never starve the shared AnyIO pool, and transparent rehash-on-login from legacy PBKDF2-SHA256), NIST SP 800-63B validation, HMAC-SHA256 token signing/verification, opaque 60s `dt1.` download tickets, per-candidate `agent_key`, sliding-window `RateLimiter`, Valkey-backed `AccountLockout`, `TokenBucketShield`, upload checks, mobile UA rejection, and desktop shell detection. |
| **`backend/platform_api.py`** | Founder / Platform `SUPER_ADMIN` router (`/api/platform/*`, 34 routes): `/config`, `/branding` (`GET`/`PUT`), tenant lifecycle, entitlements, tenant branding, tenant admin management, B2B bank-transfer GST invoicing & UTR payment reconciliation, supplier bank settings, cross-tenant metrics (`latency_ms_p50/p95/p99`), health (API currently reports `migration_version: "009"` at `platform_api.py:413,486`), and audited Support View. |
| **`backend/invoice_service.py`** | Offline B2B bank-transfer GST invoicing engine (CGST Rule 46 fields, FY-unique `≤16`-char `EP/YYYY-YY/XXXX` serial validated *before* sequence allocation, mixed-rate effective `unit_price_paise`, SAC `998315` default, `indian_amount_in_words()`, per-invoice locking & cross-invoice duplicate UTR check on `record_invoice_payment()`, strict ISO calendar-date validation, `DRAFT → ISSUED → PARTIALLY_PAID → PAID / VOID` requiring `credit_note_ref` when voiding paid/partially-paid invoices, strict-CSP `html.escape()` A4 print HTML). |
| **`backend/tenant_context.py`** | Request-scoped `ContextVar` tenant resolution (`resolve_host`, RFC1918/ASCII-validated `sslip.io` matching gated on `not MULTI_TENANT_STRICT`, `MULTI_TENANT_STRICT` `404` enforcement), Valkey cross-worker tenant cache epoch (`ep:fcgen:__tenant__`), image/SVG-XSS validation (`validate_safe_image_url`), and `PAYG`/`SEAT_PACK` semester billing summary computation. |
| **`backend/entitlements.py`** | Institutional plan/module entitlement catalog (**`20` modules**; 4 DB-heavy default `false` for new colleges: `camera_proctoring`, `code_history_snapshots`, `student_avatars`, `store_info_telemetry`), quota enforcement (`max_storage_mb`, `max_students`, `max_faculty`), and contract expiry guards. |
| **`backend/events.py`** | Async pub/sub hub (`hub`) routing live WebSocket events (candidate status changes, anomaly alerts, lock/unlock/extend/evacuate commands, broadcast messages) between backend worker threads and FastAPI async loops. |
| **`backend/polyglot_sandbox.py`** | Isolated compilation, batch execution, unit test runner, and interactive PTY/pipe execution across 13 executable/SQL targets + 3 web preview targets (`html`, `css`, `react`) + per-student UID management (`200000+`). |
| **`backend/sandbox_hooks/sitecustomize.py`** | Python interpreter hook injected cleanly into student code runs (configuring Matplotlib non-interactive cache `/opt/uai_mpl_cache` and GPU memory growth limits without exposing server internals). |
| **`backend/sql_engines.py`** | Isolated schema provisioning, query execution, reset, and multi-engine adapters for SQLite, MariaDB/MySQL, and PostgreSQL (`DIALECT_LABELS`), isolating each candidate inside per-slot/per-roll databases/schemas. |
| **`backend/grading.py`** | Output normalization & comparison (`output_matches`), test case sanitization (`sanitize_test_cases` stripping hidden test outputs from student APIs), and code similarity analysis (`similarity_report`). |
| **`backend/evidence_packager.py`** | Creates and verifies deterministic HMAC-SHA256 sealed ZIP evidence bundles using canonical `sort_keys=True` `metadata_json` (surviving PostgreSQL `JSONB` key reordering when `raw_container=""`, while preserving legacy non-empty `raw_container` reads). |
| **`backend/snapshot_manager.py`** | Manages periodic code snapshots (`code_snapshots`) and binary/plot workspace artifacts (`student/artifacts`) produced during code execution. |
| **`backend/gpu_config.py`** | Probes NVIDIA GPU hardware (`nvidia-smi`), enforces concurrent GPU job quotas (`MAX_CONCURRENT_GPU_JOBS`), and exports per-process memory caps (`GPU_MEMORY_LIMIT_MB`, `TF_FORCE_GPU_ALLOW_GROWTH`, `PYTORCH_CUDA_ALLOC_CONF`). |
| **`backend/seed_content.py`** | Built-in template question sets (`DEMO_SETS`, `GENERIC_SET_TEMPLATE`) used when initializing or seeding sample slots cleanly. |

---

## 3. Polyglot Execution Sandbox & Kernel Network Isolation

### Supported Language & Execution Targets (16 Total: 13 Sandbox Runtimes + 3 Live Preview Targets)

Configured across `Dockerfile`, `backend/polyglot_sandbox.py`, and `frontend/src/components/Student/WebviewPreview.jsx`:

| Language / Runtime | Container Toolchain / Engine | Compilation / Execution Characteristics |
|---|---|---|
| **Python 3** | Python 3.12.8 + `requirements.txt` scientific/ML stack | Direct execution; includes NumPy, Pandas, SciPy, SymPy, Matplotlib, Seaborn, Scikit-learn, TensorFlow (CUDA 12/CPU), PyTorch + torchvision/torchaudio (CUDA 13/CPU), OpenCV, Pillow, NetworkX, Flask, BeautifulSoup4, Requests, PyMySQL, psycopg2. |
| **C / C++** | GCC 12 / G++ (`stdc++.h` precompiled header at `/opt/uai_pch/bits`) | Compiled via `gcc`/`g++ -std=gnu++20` with bounded compilation semaphore (`_compile_sem`). |
| **Java** | OpenJDK 17 (`openjdk-17-jdk-headless`) | `javac` compilation (`-J-Xmx`, `-J-Xss8m`, `-J-XX:+UseSerialGC`) + `java` execution (`-Xmx`, `-Xss8m`, `-XX:MaxMetaspaceSize=128m`, `-XX:ReservedCodeCacheSize=64m`, `-XX:+UseSerialGC`, `-XX:TieredStopAtLevel=1`). |
| **JavaScript / TypeScript** | Node.js + TypeScript 5 (`tsc` + `@types/node@20`) | Direct Node execution / `tsc` transpilation to ES/CommonJS. |
| **Go / Rust / PHP / Ruby / R / Bash** | `golang-go`, `rustc`, `php-cli`, `ruby`, `r-base-core`, `/bin/bash` | Compiled or interpreted inside per-student working directory with bounded output size (`MAX_OUTPUT_BYTES`) and CPU/wall-clock limits. |
| **SQL** | `sqlite3`, `mariadb-client`, `postgresql-client-17` | Candidate queries execute inside isolated candidate-scoped schemas/databases in `exam-mysql`, `exam-postgres`, or ephemeral SQLite files. |
| **HTML5 / CSS3 / React (JSX/TSX)** | Built-in client sandbox (`iframe sandbox="allow-scripts allow-modals allow-forms"` + local `@babel/standalone`) | Real-time browser preview pane for frontend/web labs with zero `allow-same-origin` privilege; reported natively in `GET /api/faculty/system` health checks. |

### Four-Layer Sandbox Isolation

1. **Dynamic Unprivileged UID Allocation (POSIX / Docker):** Every student receives a deterministic private UNIX UID (`200000`–`249999`), persisted across runs so students cannot read or tamper with peer workspaces, and kernel `RLIMIT_NPROC` prevents fork bombs from starving the host or container.
2. **Process-Group Resource Caps (`RLIMIT_*`):** Separate semaphores govern heavy compilation (`_compile_sem`), batch runs (`_sem`), interactive PTY terminal sessions (`_interactive_sem`), and GPU jobs (`_gpu_sem`). Programs run inside dedicated process groups (`setsid()`) for guaranteed tree termination on timeout or WebSocket disconnect.
3. **Environment Scrubbing:** Child processes receive minimal sanitized environments stripped of `.env`, database credentials, `APP_SECRET_KEY`, and `EXAM_HMAC_SECRET`.
4. **Kernel Egress Firewall (`docker-entrypoint.sh`):** When running with `CAP_NET_ADMIN`, `docker-entrypoint.sh` configures an `iptables` `UAI_SANDBOX` chain matching `-m owner --uid-owner 200000-249999`:
   * **Allowed:** Loopback non-8000 traffic and resolved IPs/ports for `exam-mysql:3306` and `exam-postgres:5432`.
   * **Blocked:** All internet access, local LAN access, loopback port `8000` (the exam server API itself), and IPv6 traffic for sandbox UIDs (`ip6tables`).

---

## 4. Native Desktop Shells & Privileged Recovery Daemons (`client_agent/`)

### Runtime Entrypoints & Process Model

* **`client_agent/app_main.py`:** Unified application entrypoint handling CLI flags (`--faculty`, `--restore`, `--uninstall-restore`, `--server`, `--self-check`, `--launch-uri`), deep-link parsing (`examproctor://launch?...` / `examproctor://restore`), `.examproctor` JSON launchfile loading, IPC single-instance activation (`QLocalServer`/`QLocalSocket`), `_NoRedirectHandler` logo SSRF guard, and offline watchdog supervision.
* **`client_agent/web_shell.py`:** Hardened embedded Chromium shell (`PySide6` `QMainWindow` + `QWebEngineView` + `QWebChannel` `NativeProctorBridge`):
  * **Ephemeral Student Profile & Startup Fullscreen:** Student desktop sessions run exclusively with ephemeral RAM-only `QWebEngineProfile` storage (`NoCache`, `NoPersistentCookies`, paired with `sessionStorage` in Chrome/SPA) so closing and reopening always requires fresh credential entry; desktop shells default to maximized/fullscreen on startup. Faculty uses isolated `ExamProctorFaculty` storage (`%LOCALAPPDATA%\ExamProctorFaculty` / `~/Library/Application Support/ExamProctorFaculty`).
  * **Hardware MAC Telemetry (`X-Device-MAC`):** Both `ExamRequestInterceptor` and `proctor_agent` / `proctor_agent_posix` inject the workstation's primary physical MAC address header so NAT/Docker proxy IPs never obscure device identity.
  * **LAN HTTP WebRTC Proxy (`_LocalhostTcpBridge`):** Translates non-TLS LAN origins (`http://<tenant>.<base-domain>`, `http://10.x.x.x`, `http://192.168.137.1`) transparently to `http://127.0.0.1:<ephemeral_port>` inside Chromium so camera/microphone `getUserMedia()` succeeds on LAN exam networks without self-signed certificates.
  * **Strict Request Interceptor (`ExamRequestInterceptor`):** Blocks navigation away from the exam origin and strips unauthorized file/DevTools/external URL requests during locked sessions.
  * **Shortcut & UI Hardening:** Application-level `QShortcut` guards block Refresh/DevTools/Close/Paste shortcuts during locked exams (preserving terminal `Ctrl+C`), while `MultiMonitorCurtainManager` monitors `screenAdded`/`screenRemoved` to render borderless level-`1000` black curtains over every non-primary display.
  * **OS Permission Pre-Flight Bridge (`checkPermissions`, `requestPermission`):** Probes Windows Privacy ConsentStore (`webcam`/`microphone`) and macOS TCC (`Accessibility`, `Input Monitoring`, `Screen Recording`, `Camera`, `Microphone`) before exam entry so OS prompts never interrupt an active session.
  * **macOS Apple Silicon & AppKit Kiosk Hardening:** Dedicated `--disable-gpu-rasterization` software compositing fallback support, macOS notch `safeAreaInsets.top` layout offsets (`_sync_mac_notch_margin`), AppKit `NSWindow` level `1000` (`> NSMainMenuWindowLevel`) + `setStyleMask(0)` + `NSApplicationPresentation` (`HideDock | HideMenuBar | DisableAppleMenu | DisableProcessSwitching | DisableForceQuit | DisableSessionTermination | DisableHideApplication`), and dynamic reassertion timer (`_mac_kiosk_timer`) preventing Space switching or menu bar hover leaks.

### Platform Lockdown & Recovery Watchdogs

| Component | Platform & Mechanism | Responsibilities |
|---|---|---|
| **`client_agent/proctor_agent.py`** | Windows (`ctypes` Win32 + WMI + WinRT + Registry) | Detached `WH_KEYBOARD_LL` hook thread (`GetMessageW` decoupled from UI thread), background forbidden-app termination (external browsers, AI assistants/IDEs, remote-desktop/screen-capture tools), foreground app window capture on violation, `Shell_TrayWnd` taskbar/Explorer policies, Windows Bluetooth radio suppression & speaker fallback, Precision Touchpad / ELAN / Synaptics / ALPS / ASUS multi-finger swipe/tap suppression (preserving cursor pointer/click), Accessibility (`FilterKeys`/`StickyKeys`/`ToggleKeys`) suppression, VM detection, secondary display monitoring, `X-Device-MAC` heartbeat & reconnect telemetry, **5-minute (300s)** server-offline auto-restore failsafe, and atomic policy cleanup (`_restore_system_policies`) + `explorer.exe` recovery. |
| **`client_agent/windows_service.py`** | Windows `LocalSystem` Service (`ExamProctorService`) | Named Pipe server (`\\.\pipe\ExamProctorDaemon` with `FILE_FLAG_FIRST_PIPE_INSTANCE` and caller executable verification in `Program Files\ExamProctor`), NTFS junction checks (`_is_link_or_junction()` / `_resolve_safe_done_marker()`) on update markers, manages `recovery_checkpoint.json` & `touchpad_lock_backup.json`, executes `PRECLEAN_SERVICES`, `ENTER_EXAM_LOCK`, `HEARTBEAT_PING`, and `RESTORE_ALL` commands across local (`S-1-5-21-*`) and Entra ID (`S-1-12-1-*`) user hives, detects hung/crashed `ExamProctor.exe` PIDs, and restores OS state automatically on crash or boot. |
| **`client_agent/proctor_agent_posix.py`** | macOS & Linux (`CGEventTap` / X11 / Wayland) | Detached `CGEventTap` + `CFRunLoopRun` hook thread blocking `Cmd+Tab`, `Cmd+Space`, `Mission Control`, `Cmd+Q/H/M`, and top-bezel cursor hovers; foreground app capture; `preclean_posix()` terminating regular non-allowed macOS `.app` bundles; `defaults` snapshot-before-write backup (`dock_state.json`, `bt_state.json`, `volume_state.json`); Bluetooth permission & radio suppression; speaker volume unmute fallback; multi-finger trackpad & Magic Mouse swipe/pinch suppression; MacBook notch detection; `AF_LINK`/`AF_PACKET` hardware MAC filtering (`X-Device-MAC` heartbeat telemetry); macOS `caller_pid` update handling; **5-minute (300s)** server-offline failsafe; and atomic Dock/Trackpad/WindowManager/Hotkeys/BT/Audio restoration (`restore_posix_dock_state`). |
| **`client_agent/posix_daemon.py`** | macOS `LaunchDaemon` (`com.examproctor.daemon`) / Linux `systemd` | Unix domain socket (`/var/run/examproctor.sock`) with caller binary path validation (`proc_pidpath`), checkpoint persistence (`recovery_checkpoint.json`), active console-user session awareness (`gui/<uid>` checks so backups aren't discarded before Aqua login), and crash/reboot auto-restoration. |
| **`scripts/ExamProctor_Restore_Windows.bat` & `scripts/ExamProctor_Restore_macOS.sh`** | Standalone Emergency Recovery | Self-contained offline OS recovery scripts downloadable directly from `/api/kiosk/restore-script/{windows,macos}` and the Student Portal / Unlock UI; replays saved `touchpad_lock_backup.json` / `dock_state.json` / `bt_state.json` / `volume_state.json` snapshots (plus vendor touchpad, Entra ID SIDs, firewall rule preservation, Magic Mouse & WindowManager tiling cleanup) to restore full workstation control even if the native client or daemon was removed or crashed. |

---

## 5. Security Model, Proctoring Policies & Failsafe Architecture

### Authentication, Sessions & Rate Limiting

* **Role Separation (`backend/security.py` & `backend/exam_service.py`):** Distinct signed HMAC tokens across platform `SUPER_ADMIN` (`tenant_id = NULL`) and tenant-scoped staff roles (`ADMIN`, `EXAM_DEPT`, `FACULTY`, `INVIGILATOR`) plus `STUDENT`, `student_portal` (with lockout + password verify before `is_active` check), and `agent_key` scopes. `FACULTY` owners can publish **Marks Only**, whereas releasing **Marks & Transcripts** (slot-wide or per-student) is restricted to `ADMIN`, `EXAM_DEPT`, or faculty explicitly granted `can_publish_transcripts` by Admin. `SUPER_ADMIN` enters tenant workspaces via audited read-only Support View (`403` on mutations). `public_site.py` validates uploads via Pillow `4096×4096` header/magic-byte checks (`<=500 KB`, SVG/HTML/JS rejected) and guards Contact Sales with a honeypot plus `5/hr/IP` rate limiting.
* **Single-Session & `session_epoch` Enforcement:** Student portal login and exam ticket exchange increment `session_epoch`; stale WebSocket connections or HTTP heartbeats from superseded sessions are immediately rejected/evicted. Wrong exam entry passwords inside the portal return `401` retry errors without terminating the student's active session or unfairly incrementing lockouts unless tampered.
* **No Secrets on Disk:** Native desktop launches exchange single-use 60-second tickets (`POST /api/agent/exchange-ticket`) to hold `agent_key` and `kiosk_bootstrap_token` exclusively in volatile memory; Portal APIs strip `entry_password`, `viva_password`, `finish_password`, and test cases.
* **Security Hardening & Observability:** Server-enforced staff idle timeout (`FACULTY_IDLE_TIMEOUT_MINUTES=120`), optional `ENABLE_API_DOCS` gating (`/docs`/`/redoc`/`/openapi.json` disabled in strict prod), **`54/54` strict Pydantic request models** (`extra="forbid"`), **opaque 60s signed download tickets** (`dt1.`, raw session JWTs rejected `401` on `?token=`), **AES-GCM `enc:v1:` encryption at rest** for `exam_slots` PINs (`entry_password`, `viva_password`, `viva_end_password`, `finish_password`; legacy plaintext pass-through; `scripts/reencrypt_slot_pins.py` handles dry-run legacy upgrades & `APP_SECRET_KEY` rotation; `sql_engines.py:300` non-crypto SHA-1 DB ID preserved), **self-hosted Valkey `exam-redis` (`valkey/valkey:9.2-alpine`, `redis==8.2.1`, `192m` limit / `128mb` maxmemory)** via `backend/shared_state.py` for **multi-worker synchronization** (`UVICORN_WORKERS=3`, `MAX_CONCURRENT_PASSWORD_HASHES=2`, `4.5` CPU cap on 6-core host; set `UVICORN_WORKERS=4` for surge headroom): `EventHub` Pub/Sub fan-out (per-instance `_node_id`, reconnect backoff, tenant-scoped delivery), Valkey-backed `AccountLockout`, shared `_eval_jobs`/`_export_jobs` (`1800s` TTL), `_faculty_cache_gen` & tenant cache epoch (`ep:fcgen:__tenant__`) cross-worker invalidation, atomic launch/bootstrap tickets (`ep:tkt:*`, `GETDEL`), and TTL presence sync (zero host-published ports, safe in-memory fallback when `REDIS_URL` unset; `_startup()` allows `UVICORN_WORKERS > 1` only when `REDIS_URL` is configured; `TokenBucketShield` stays O(1) in-memory per worker to shield Valkey from flood amplification), all 4 Compose services enforce `json-file` `10m × 3` log rotation for the `~250 GB` SSD, **opt-in Cloudflare Turnstile** (`TURNSTILE_ENABLED=false` default; strict CSP toggle adding `challenges.cloudflare.com` ONLY when active, `TurnstileWidget.jsx` zero requests when disabled), `X-Robots-Tag: noindex, nofollow, noarchive`, `Vary: Host, Authorization`, `Referrer-Policy: no-referrer`, strict `/api/*` & invoice-print CSP (`default-src 'none'`), `SLOW_QUERY_THRESHOLD_MS=250` JSON logging (PostgREST + SQLite), per-worker `deque(maxlen=2048)` p50/p95/p99 latency rollup (`metrics_scope: "worker"`), and **DPDP Rules 2025** export/anonymize APIs & UI (`StudentsPage` `ADMIN`-only + `StudentPortalDashboard` Profile tab).
* **DDoS & Request Flood Protection:** `TokenBucketShield` separates API, static assets, heavy installer downloads (`_HEAVY_DOWNLOAD_PATHS`), WebSockets, and `/api/health`; `_DownloadGuard` bounds concurrent large binary transfers per IP and globally.

### Telemetry, Camera & Bluetooth Policy

* **Tiered Weighted Anomaly Scoring & Episode-Aware Dedup (`EVENT_RULES`):**
  * **0 pts (`INFO`):** Kiosk-blocked switch/gesture attempts (`ALT_TAB_ATTEMPT`, `CMD_TAB_ATTEMPT`, `TOUCHPAD_GESTURE_ATTEMPT`, `TAB_SWITCH_RETURN`) when `require_agent=True`, silent/headless OS & antivirus background processes (Windows Defender, McAfee `mcshield`/`mfemms`/`mfevtps`/`mcagent`, macOS `VShieldScanner`/`fmpd`/`McAfee Reporter`, etc.), and removed `BULK_INSERT`.
  * **1 pt (`WARN`):** Visible non-cheat / unclassified foreground popups or unknown killed `.exe`/`.app` with per-app cooldown.
  * **2 pts (`HIGH`):** High-risk prohibited apps (external browsers, AI assistants/IDEs, chat/messaging, remote desktop). Episode-aware dedup collapses lingering slow-kill windows (5–20s), Electron helper processes, and `KILLED`-before-`DETECTED` races into **1 anomaly**, while a deliberate relaunch after confirmed exit scores as a **new anomaly**.
* **Zero-Point Exemptions:**
  * Blocked keyboard/shortcut attempts (`KB_SHORTCUT_BLOCKED`) emit informative bottom-left warnings without penalizing student scores.
  * **Hardware Camera Absence (`CAMERA_HARDWARE_ABSENT` = 0 pts):** Lab workstations lacking physical cameras (detected via `enumerateDevices()` / OS probe) or slots with `enable_camera_proctoring = false` never penalize students or trigger camera lockouts.
  * **Bluetooth Blocking (`BLUETOOTH_AUDIO_BLOCKED` = 0 pts):** Bluetooth audio interfaces are disabled during exams to prevent earpiece bypasses (forcing speaker audio announcements) and automatically re-enabled on completion with 0 anomaly penalty.
* **5-Minute Server-Offline Failsafe & MAC Reconnect Forensics:** Both Windows and macOS watchdogs track consecutive missed server health probes (`offline_since >= 300s`, `>= 4` probes, guarded against laptop sleep/wake clock jumps `> 25s`), log to `offline_restore_audit.log`, and automatically execute `RESTORE_ALL` + unlock the UI to an offline recovery summary page so students are never stranded on locked workstations. When connectivity returns, `AGENT_ONLINE` logs `0` anomaly points, audits cleanly, and captures/updates the workstation MAC address (`DEVICE_MAC_CHANGED` adds `+2 HIGH` only if hardware MAC changes mid-exam).

---

## 6. Frontend React SPA Architecture (`frontend/`)

Built with React 19 + Vite 8 (`frontend/src/`) and served locally with zero external network dependencies:

### Primary Application Views

* **Student Portal (`StudentPortalDashboard.jsx`):**
  * Branded split login screen, desktop runtime chip (`Desktop App` vs `Web Portal`), and `/unlock` link.
  * Views: **Overview KPIs**, **My Examinations** (`Live`, `Upcoming`, `Completed`, Rules modal, Entry Password launch, Resume Exam), **Results & Transcripts** (score breakdown, MCQ review, submitted code preview, offline HTML transcript download), **Download App** (platform/architecture-specific installer buttons with dynamic `fetchAppVersion()` `v{version}` label + emergency `.bat`/`.sh` recovery downloads; note `PreExamBriefing.jsx`, `StudentApp.jsx`, and `UnlockPortal.jsx` download links remain queued for dynamic version badge parity), **System Check** (`isStudentNative` desktop-app-only: latency probe + **OS & Hardware Permissions Pre-Flight** granting native OS & `getUserMedia` access before exam start), and **Profile & Password**.
* **Locked Exam Workspace (`StudentApp.jsx`, `StudentView.jsx`, `StudentMCQView.jsx`, `PreExamBriefing.jsx`):**
  * **Coding / SQL IDE (`StudentView.jsx`):** Bundled Monaco Editor (`@monaco-editor/react`), **16-language offline IntelliSense parity** (`src/services/intellisense/` matching exact container runtimes: Python `3.12.8`, Node `18.20.4`/React 18–19 `.d.ts`, GCC/G++ `12.2.0`, OpenJDK `17`, Go `1.19.8`, Rust `1.63.0`, PHP `8.2.37`, Ruby `3.1.2`, R `4.2.2` 14 base pkgs, Bash `5.2.15`, 3-dialect SQL, HTML/CSS; `allow_code_completion=false` disables Emmet, formatting, TS/JS worker nav/inlayHints, and all `suggest.show*` flags), multi-file VS Code-style tree explorer, scoped `localStorage` + FIFO save queue + exponential backoff, interactive `xterm.js` terminal (`@xterm/xterm`, WCAG-compliant ANSI colors, bash/readline shortcuts), SQL result viewer, live output & artifact image/PDF viewers, and custom sample/hidden test runner.
  * **MCQ / MSQ Assessment (`StudentMCQView.jsx`):** TCS iON-style question palette (Answered, Marked for Review, Not Visited), randomized question/option ordering (`shuffle_questions`, `shuffle_options`), instant answer persistence, and configurable negative marking.
  * **Proctoring & Communication (`useProctoring.js`, `WebcamCapture.jsx`, `voice.js`):** Real-time WebSocket command sync (`lock`, `unlock`, `pause`, `resume`, `extend`, `evacuate`, `force-submit`), webcam blacks-out / face presence checks, spoken invigilator/system alerts via Web Speech / native speech bridge, bottom-left 0-pt notices vs top-right anomaly banners, and live server-offline reconnection banner.
* **Workstation Self-Recovery Portal (`UnlockPortal.jsx` at `/unlock`):**
  * Pre-verify quick-download bar + credential verification (`POST /api/unlock/verify`) exposing three recovery paths: One-Click `examproctor://restore` deep link, CLI `ExamProctor --restore`, and direct Windows `.bat` / macOS `.sh` emergency recovery script downloads.
* **Faculty & Platform consoles (`FacultyView.jsx`, `PlatformAdminApp.jsx`, `components/PlatformAdmin/*`, `components/Faculty/pages/*`; note `FacultyBrowserPortal.jsx` is currently unreferenced and queued for cleanup):**
  * **Public Showcase Host (`resolve_host() -> "public"`, `backend/public_site.py`, `components/PublicSite/*`):** Bare `BASE_DOMAIN`, `www.<BASE_DOMAIN>`, and bare LAN/local IPs (when `MULTI_TENANT_STRICT=true`) serve the lazy-loaded pure-CSS 3D Public Showcase Website while blocking tenant/admin APIs (`404`). `BrandingContext.jsx` skips `/api/public/branding` when `ep-host-mode="public"` and preserves `/favicon.png`. CMS copy, connected-college marquee, compressed WebP screenshot/logo assets (`<=500 KB` each, magic-byte checked, SVG/HTML/JS rejected), and contact-sales inquiries (last `200`, Valkey-locked, honeypot, `5/hr/IP` rate limit, optional Turnstile + SMTP) live in global `system_settings` (`public_site_config`, `public_site_partners`, `public_site_asset:*`, `public_site_inquiries`) with zero schema migrations. `X-Robots-Tag` stays `noindex, nofollow, noarchive` unless `PUBLIC_SITE_ALLOW_INDEXING=true` on a public non-private host. Idempotent seeding lives in `scripts/seed_public_site.py` (`--backend sqlite|supabase`).
  * **Platform Founder Console (`PlatformAdminApp.jsx` on `admin.<BASE_DOMAIN>`):** Streamlined **6-item sidebar** (`Overview`, `Colleges`, `Billing & Invoices`, `Audit Log`, `Health & Diagnostics`, `Settings`) with no top-right global college switcher and deduplicated `+ Add College` CTA. Merged **`CollegesHub.jsx`** (default `1:1` square logo card gallery, `Table`, and `Compare Themes` views opening a 5-tab college workspace: `Overview & Details`, read-only `Exams & Students (RO)`, `Branding & Theme` with Favicon vs Logo guidance, full-char `formatShortBadge()` and realistic dual-radial-glow `buildLoginPreviewStyle()` live preview, `Admins & Modules` highlighting the 4 DB-heavy default-OFF modules, and `Billing`). Dedicated **`SettingsPage.jsx`** (`Platform Branding` persisted in global `system_settings` without leaking to college tenants, `Supplier & Bank Details`, `Admin Logins` with sole-`SUPER_ADMIN` `409` + disabled UI guard, **`Public Website`** CMS incl. **`Cards, Steps & FAQs`** sub-tab and **`Displayed at:`** location badges, **`Connected Colleges`** marquee editor, and **`Sales Inquiries`** inbox). **`BillingInvoicesPage.jsx`** (dynamic rate subtitle, amber `Configure in Settings →` banner, college details card, bank-transfer GST invoicing & UTR payment reconciliation, `Void / CN`, and sandboxed iframe **Invoice Preview Modal**). **`HealthDiagnosticsPage.jsx`** (unpadded metric counts, structured diagnostic cards incl. Valkey status, IST monitor timestamp, collapsible raw JSON). **`AuditLogPage.jsx`** (`SUPER_ADMIN_LOGIN` / `PLATFORM_ADMIN_LOGOUT`, clean `Support View` chip, UTF-8 BOM CSV export, and Valkey-debounced `SUPPORT_VIEW_READ` across workers). Portal-rendered **`CustomSelect.jsx`** and **`PortalMenu.jsx`** (`createPortal(..., document.body)` with `position: fixed`, flip/clamp, arrow-key nav).
  * **College Console (`FacultyView.jsx`):** `DashboardPage`, `SlotsPage`, `DownloadsPage` (with dynamic `fetchAppVersion()` `v{version}` badges), `SlotDetailPage` (`MonitorTab` & `CandidateDrawer` gating snapshot polls on `enable_camera_proctoring`, `CandidatesTab`, `PapersTab`, `ResultsTab`, `SimilarityTab`, `SlotAnomaliesTab`, `ActivityTab`), archive-aware `DeleteSlotModal.jsx`, shared `facultyDefaults.js`, `AnomaliesPage`, `SubjectsPage`, `StudentsPage` (paginated `50`/`100`, 5-col read-only UTF-8 BOM CSV for non-`ADMIN`, `ADMIN`-only DPDP Export & typed-roll Anonymize modal), `AuditPage`, and tenant `ADMIN` `SettingsPage` (9 tabs on 1 row at `1440×900`).
  * **Accessibility, SEO & Bundle Splits:** WCAG 2.2 AA (`prefers-reduced-motion`, `:focus-visible`, `<html lang="en">`, zoom-enabled viewport, `aria-label`s across filters/drawers/billing forms, wrapped `26px` MCQ palette filter pills + `<h1>` exam title, **`0` axe-core violations** across scanned Public Site, CMS tabs, Platform Admin, Faculty, Student IDE, and Student MCQ views, plus **`0` `<24x24` targets** in `Student_IDE`), `public/robots.txt`, `index.html` links (`/favicon.png`, `/apple-touch-icon.png`), `themePalettes.js`, `ErrorBoundary.jsx`, and `lazyRetry` splits (offline IDE workers `vendor-monaco`, `vendor-babel`, `vendor-xterm`, `CanvasPdfViewer`).

---

## 7. Database Schema & Indexing (`supabase_schema.sql`)

All structured state resides in **19 normalized PostgreSQL 17 / Supabase tables** (consolidated in [supabase_schema.sql](supabase_schema.sql) with zero extra migrations needed for fresh installs; `migrations/001`–`011` retained for older DB upgrades — upgrade order `006` → `007` → `008` → `009` → `010` → `011`; translated automatically for local SQLite when `DB_BACKEND=sqlite`), plus `2` `security_invoker=true` summary views (`v_slot_overview`, `v_candidate_summary`), `8` locked custom functions (`5` trigger functions: `prevent_billing_ledger_mutation`, `trg_fn_tenant_invoices_no_delete`, `trg_fn_tenant_invoices_protect_issued`, `trg_fn_audit_log_append_only`, `trg_fn_invoice_payments_append_only`; `3` atomic RPCs: `merge_mcq_response`, `increment_candidate_keystrokes`, `rename_candidate_draft` — all `SET search_path = public, pg_temp` and revoked from `PUBLIC`/`anon`/`authenticated`), `6` enabled user triggers (`tgenabled = 'O'`), `74` indexes, `0` permissive policies, and `ALTER DEFAULT PRIVILEGES FOR ROLE postgres`. `008` drops 3 exact-duplicate + 7 prefix-redundant indexes, adds `idx_code_snapshots_slot` & `idx_broadcast_messages_slot`, and enforces validated ISO `YYYY-MM-DD` CHECKs on `tenants.contract_start_date`, `tenants.contract_end_date`, `tenant_invoices.due_date`, and `invoice_payments.payment_date`. `009` defaults DB-heavy toggles & `exam_slots.enable_camera_proctoring` to `false` and adds `candidates.workspace_initialized`. `010_rename_draft_fix.sql` replaces `rename_candidate_draft` for blank/trimmed prefixes. `011_schema_parity_and_fk_idx.sql` sets `tenant_invoices.sac_code` default to `'998315'` and adds composite FK index `idx_code_snapshots_slot_roll` on `code_snapshots (slot_id, roll_number)`.

> **Note:** Linux is supported for **server/Docker hosting** only; the **desktop kiosk client** targets Windows x64 and macOS (`arm64`/`x86_64`).

| Table | Scope & Key Columns |
|---|---|
| **`tenants`** | Global registry (`id` PK, `slug` UNIQUE, branding, `plan_type`, `unit_price_paise`, `gst_rate_bps`, quotas, `contract_start_date`/`contract_end_date` ISO CHECK, `status`, `onboarding_status`, `entitlements` JSON). |
| **`tenant_settings`** | Per-tenant (`tenant_id`, `key` PK; `value`, `updated_at`) config & DPDP retention/notice hooks. |
| **`semester_billing_ledger`** | Tenant-scoped, append-only (`prevent_billing_ledger_mutation`) billable seat records (`UNIQUE(tenant_id, semester_code, student_id)`). |
| **`invoice_sequences`** | Global FY-scoped Rule 46 counter (`financial_year` PK, `last_number`). |
| **`tenant_invoices`** | Tenant-scoped Rule 46 bank-transfer GST invoices (`invoice_number` UNIQUE ≤16 chars, `due_date` ISO CHECK, `uq_tenant_invoices_active_semester`, `DRAFT`/`ISSUED`/`PARTIALLY_PAID`/`PAID`/`VOID`, `amount_paid_paise`, `tds_deducted_paise`, `credit_note_ref`, immutability triggers permitting controlled reconciliation updates). |
| **`invoice_payments`** | Tenant-scoped append-only (`trg_invoice_payments_append_only`) UTR bank-transfer ledger (`utr_reference` UNIQUE, `payment_mode`, `payment_date` ISO CHECK, `amount_received_paise > 0`, `tds_deducted_paise`, `tds_section_note`, `recorded_by`). |
| **`faculty_users`** | Staff accounts (`id` PK, nullable `tenant_id` — `NULL` strictly for `SUPER_ADMIN`, `uq_faculty_platform_email` / `uq_faculty_tenant_email`, `role`, `can_publish_transcripts`, `password_hash`, `token_version`, `is_active`). |
| **`academic_subjects`** | Tenant-scoped course catalog (`id` PK, `tenant_id`, `subject_code`, `subject_name`, `department`). |
| **`academic_students`** | Tenant-scoped student directory (`id` PK, `tenant_id`, `(tenant_id, roll_number)` UNIQUE, `uq_student_tenant_email`, `year`, `section`, `department`, `password_hash`, `is_active`, `is_anonymized`, `anonymized_at`, `archived_at`). |
| **`exam_slots`** | Tenant-scoped exam definitions (`id` PK, `tenant_id`, `(tenant_id, exam_lab_id)` UNIQUE, `semester_code`, `status`, `require_agent`, `auto_lock`, `is_test`, `is_archived`, `results_publish_mode`, shareable PINs). |
| **`question_sets`** | Tenant-scoped question papers (`(slot_id, set_code)`, `tenant_id`, `files`, `test_cases`, `questions`, `total_marks`). |
| **`candidates`** | Tenant-scoped sessions (`(slot_id, roll_number)` UNIQUE, `tenant_id`, `student_id`, `status`, `violation_points`, `mcq_responses`, `first_snapshot_b64`, `latest_snapshot_b64`, `transcript_published`). |
| **`code_drafts`** | Tenant-scoped latest auto-saved files (`(slot_id, roll_number, file_path)` UNIQUE, `tenant_id`, `file_content`). |
| **`code_snapshots`** | Tenant-scoped time-series edit snapshots (`tenant_id`, `slot_id`, `roll_number`, `created_at`; indexed on `slot_id` and composite `idx_code_snapshots_slot_roll` on `(slot_id, roll_number)`). |
| **`security_telemetry`** | Tenant-scoped proctoring events (`tenant_id`, `slot_id`, `roll_number`, `event_type`, `points`, `severity`, `details` JSON, `timestamp`). |
| **`final_submissions`** | Tenant-scoped sealed exam outcomes (`(slot_id, roll_number)`, `tenant_id`, `evaluation` JSON, `score`, `faculty_marks`, `hmac_signature`). |
| **`broadcast_messages`** | Tenant-scoped invigilator announcements (`tenant_id`, `slot_id`, `roll_number`, `message`, `sender`; indexed on `slot_id`). |
| **`audit_log`** | Append-only (`trg_audit_log_append_only`) nullable-`tenant_id` audit trail (`support_view_tenant_id`, `impersonating_tenant_id`, `actor`, `actor_role`, `action`, `slot_id`, `target`, `details` JSON, `ip`, `mac_address`, `created_at`). |
| **`system_settings`** | Global key-value runtime configuration (`platform_branding`, `server_last_alive_at`, `public_site_config`, `public_site_partners`, `public_site_asset:*`, `public_site_inquiries`, supplier bank details JSON, defaults). |

---

## 8. HTTP & WebSocket API Reference

### Public, Recovery & Installer Distribution (`/api/public/*`, `/api/kiosk/*`, `/api/unlock/*`)

* **Total decorated routes:** **`276`** (`main.py`: `227`, `platform_api.py`: `34`, `public_site.py`: `15` [`4` public + `11` platform website admin]).
* `GET /api/health`, `GET /api/health/live`, `GET /api/health/ready` — Liveness & readiness probes (database connectivity, writability, compilers, monitor loop health).
* **Pagination:** 19 list routes (14 in `main.py`, 5 in `platform_api.py`) accept `limit` & `offset` and return `X-Total-Count` with deterministic tie-breaker `ORDER BY`.
* **Platform `SUPER_ADMIN` Router (`/api/platform/*`, 34 routes in `platform_api.py`):** `/config` (dynamic domain/billing/module defaults), `GET|PUT /branding` (global Platform Console branding), `/health` (API currently reports `migration_version: "009"` at `platform_api.py:413,486`), `/entitlements/catalog` (`20` modules; 4 DB-heavy default `false` for new colleges), `/metrics` (`latency_ms_p50/p95/p99`), `/admins`, `/tenants` (CRUD, entitlements, branding, admins, billing, invoices, CSV), `/billing/summary`, `/billing/bank-details`, `/invoices/{id}/{issue,payments,mark-paid,void,print}`, `/audit`.
* **Public Showcase & Website CMS (`public_site.py`, 15 routes):**
  * Public (4): `GET /api/public/website`, `GET /api/public/platform-asset/{kind}`, `GET /api/public/site-assets/{asset_id}`, `POST /api/public/contact-sales` (`201`, honeypot + `5/hr/IP` rate limit).
  * Platform Admin CMS (11, under `/api/platform/website`): `GET|PUT ""`, `GET|PUT /partners`, `GET|POST /assets`, `DELETE /assets/{asset_id}`, `GET /inquiries`, `PATCH|DELETE /inquiries/{inquiry_id}`, `POST /reset-defaults`.
* `GET /api/public/languages`, `GET /api/public/branding`, `GET /api/public/vm-policy`, `GET /api/public/platforms` — Runtime capabilities, institutional branding, VM enforcement metadata, and supported client platforms.
* `GET /api/kiosk/app-manifest?os_name=windows|macos&arch=...&role=student|faculty&current_version=...` — Returns latest bundle fingerprint, `release-meta.json`-backed auto-version (`1.0.<run_number>`), SHA-256 checksum, and semver-aware `update_available` flag (no downgrade banners).
* `GET|HEAD /api/kiosk/installer/{os_name}` — Serves role- and arch-matched native installers (`windows`, `faculty-windows`, `macos?arch=arm64|x86_64`, `faculty-macos?arch=arm64|x86_64`).
* `GET|HEAD /api/kiosk/restore-script/{os_name}` — Serves standalone emergency recovery scripts (`windows` → `ExamProctor_Restore_Windows.bat`, `macos` → `ExamProctor_Restore_macOS.sh`).
* `POST /api/unlock/verify`, `POST /api/student/unlock-verify` — Authenticates student credentials for `/unlock` recovery actions (`examproctor://restore`, `ExamProctor --restore`, script download URLs).
* *(Legacy v1 script/zip routes `/api/kiosk/launcher.*`, `/api/kiosk/restore`, `/api/kiosk/restore_workstation.*`, `/unlock.ps1`, etc. explicitly return `410 Gone`.)*

### Student Portal, Exam Session & Agent Telemetry (`/api/student/*`, `/api/agent/*`, `/ws/*`)

* **Portal, DPDP & Exam:** `POST /api/student/portal-login`, `GET /api/student/portal/exams`, `GET /api/student/portal/exams/{slot_id}`, `GET /api/student/portal/exams/{slot_id}/transcript`, `GET /api/student/portal/exams/{slot_id}/transcript/download`, `GET|POST /api/student/portal/profile`, `GET /api/student/portal/my-data` (DPDP export), `POST /api/student/portal/change-password`, `POST /api/student/portal/launch-exam`, `POST /api/student/launch-ticket`, `POST /api/student/download-ticket` (60s opaque `dt1.` ticket), `GET /api/student/kiosk-launchfile`, `POST /api/student/bootstrap-login`, `GET /api/student/anomalies`, `GET /api/student/paper/pdf`, `POST /api/agent/os-shutdown`.
* **Live Exam Execution & State:** `POST /api/student/login`, `POST /api/student/logout`, `GET /api/student/state`, `POST /api/student/start`, `GET /api/student/paper`, `GET|PUT /api/student/files`, `PUT|POST /api/student/save`, `POST /api/student/files/delete`, `POST /api/student/files/rename`, `POST /api/student/run`, `POST /api/student/tests/run`, `GET /api/student/sql-info`, `POST /api/student/sql/reset`, `GET /api/student/artifacts`, `GET /api/student/artifacts/{file_path:path}`.
* **MCQ, Viva, Integrity & Submit:** `GET /api/student/mcq/questions`, `POST /api/student/mcq/response`, `POST /api/student/mcq/submit`, `POST /api/student/telemetry`, `POST /api/student/viva`, `POST /api/student/submit`, `POST /api/student/unlock`, `GET /api/student/messages`, `POST /api/student/snapshot`.
* **Native Agent Protocol:** `POST /api/agent/exchange-ticket`, `POST /api/agent/register`, `POST /api/agent/heartbeat`, `POST /api/agent/snapshot`.
* **WebSockets:** `WS /ws/student` (real-time notifications, lock/unlock/extend commands), `WS /ws/run` (interactive student PTY sandbox shell), `WS /ws/faculty/run` (faculty test-run PTY shell), `WS /ws/faculty` (live slot telemetry & candidate updates).

### Faculty & Super Admin Endpoints (`/api/faculty/*`)

* **Auth & Profile:** `POST /api/faculty/login`, `GET /api/faculty/me`, `POST /api/faculty/logout`, `POST /api/faculty/download-ticket` (60s opaque `dt1.` ticket), `POST /api/faculty/me/password`, `POST /api/faculty/change-password`, `PATCH /api/faculty/profile`.
* **Overview & Governance (`SUPER_ADMIN`):** `GET /api/faculty/dashboard`, `GET /api/faculty/system`, `GET|PUT /api/faculty/academic-years`, `GET|PUT /api/faculty/departments`, `GET|PUT /api/faculty/designations`, `GET|PUT /api/faculty/settings/branding`, `GET|POST|DELETE /api/faculty/subjects`, `GET|POST|PUT|PATCH|DELETE /api/faculty/users`, `POST /api/faculty/users/{email}/reset-password`.
* **Student Directory, Billing & DPDP:** `GET|POST /api/faculty/students`, `GET /api/faculty/students/export.csv` (UTF-8 BOM, formula-neutralized), `POST /api/faculty/students/bulk`, `POST /api/faculty/students/upload`, `GET /api/faculty/students/template`, `DELETE /api/faculty/students/{roll}`, `POST /api/faculty/students/{roll}/password`, `GET /api/faculty/students/{roll}/dpdp-export` (`ADMIN`, paginated), `POST /api/faculty/students/{roll}/dpdp-anonymize` (`ADMIN`, paginated), `GET|PUT /api/faculty/settings/dpdp`, `GET /api/faculty/billing`, `/billing/ledger`, `/billing/invoices`, `/billing/invoices/{id}/print`, `/institution`, `/entitlements`, `/telemetry`, `/slots/{slot_id}/{telemetry,submissions,export-job/{job_id},export-job/{job_id}/download}`.
* **Slot Lifecycle & Papers:** `GET|POST /api/faculty/slots`, `GET|PUT|DELETE /api/faculty/slots/{slot_id}` (`DELETE` returns `{"success", "archived", "deleted"}` — soft-archives started/completed/billed slots), `POST /api/faculty/slots/{slot_id}/passwords/reveal`, `POST /api/faculty/slots/{slot_id}/{launch,complete,reopen,publish-results,clone}`, `POST /api/faculty/slots/{slot_id}/candidates/{roll}/publish-transcript`, `GET /api/faculty/slots/{slot_id}/papers`, `PUT /api/faculty/slots/{slot_id}/papers/{set_code}`, `POST /api/faculty/slots/{slot_id}/mcq/propagate`, `POST /api/faculty/slots/{slot_id}/papers/{set_code}/test-run`, `POST /api/faculty/slots/{slot_id}/{shuffle,extend,message,broadcast}`, `GET /api/faculty/slots/{slot_id}/messages`.
* **Candidate Control & Proctoring:** `GET|POST /api/faculty/slots/{slot_id}/candidates`, `POST /api/faculty/slots/{slot_id}/candidates/{enroll,bulk-import}`, `DELETE /api/faculty/slots/{slot_id}/candidates/{roll}`, `POST /api/faculty/slots/{slot_id}/candidates/{roll}/{set,lock,unlock,pause,resume,extend,reset-session,evacuate,force-submit,unsubmit,message,warn,incident,incident-note,reset-password}`, `POST /api/faculty/slots/{slot_id}/lock-all`, `GET /api/faculty/slots/{slot_id}/candidates/{roll}/{risk,files,snapshots,telemetry,evidence,snapshot,snapshot-info}`.
* **Evaluation, Similarity & Exports:** `POST /api/faculty/slots/{slot_id}/candidates/{roll}/{evaluate,run}`, `PUT /api/faculty/slots/{slot_id}/candidates/{roll}/marks`, `POST /api/faculty/slots/{slot_id}/evaluate-all`, `GET /api/faculty/slots/{slot_id}/evaluate-job/{job_id}`, `GET /api/faculty/slots/{slot_id}/similarity`, `GET /api/faculty/slots/{slot_id}/results.{csv,xlsx}`, `POST|GET /api/faculty/slots/{slot_id}/export-job`, `GET /api/faculty/slots/{slot_id}/export.zip`, `POST /api/faculty/verify-evidence`, `GET /api/faculty/slots/{slot_id}/audit`, `GET /api/faculty/audit`.

---

## 9. Native Installer Packaging & CI/CD Workflows

### Windows Native Installers (`scripts/build_windows_nuitka.ps1`, `installer/windows/*.wxs`)

* Compiles standalone Nuitka distributions (`ExamProctor.exe`, `ExamProctorService.exe`, and `ExamProctorFaculty.exe`) embedding `PySide6-WebEngine`, `certifi`, stripped unnecessary Chromium locale/debug blobs, and runs `--self-check` integrity verification before WiX packaging.
* WiX Toolset **v5.0.2** produces both silent/enterprise `.msi` packages (`Product.wxs`, `FacultyProduct.wxs`) and branded Burn `.exe` wizards (`Bundle.wxs`, `FacultyBundle.wxs`, `ExamProctorUI.wxs`) auto-versioned to `1.0.max(1, run_number - 39)` (fresh baseline **`1.0.1`** — see [deploy/ubuntu/ROLLBACK_RUNBOOK.md](deploy/ubuntu/ROLLBACK_RUNBOOK.md)) while preserving MSI `UpgradeCode`s so newer `.exe`/`.msi` releases run clean in-place **Upgrades** (not Repair/Uninstall prompts). CI publishes `release-meta.json` alongside `SHA256SUMS.txt` for drift-free **"Restart to Update"** detection (no `.env` `APP_VERSION` pinning needed; no-downgrade semver comparison).

### macOS Native Installers (`scripts/build_macos_installer.sh`, `installer/macos/*`)

* Compiles architecture-locked (`arm64` for M1–M4 or `x86_64` for Intel) `.app` bundles (`ExamProctor.app`, `ExamProctor Faculty.app`) plus root `examproctor-daemon` (`com.examproctor.daemon` LaunchDaemon).
* Applies Hardened Runtime entitlements (`entitlements.plist`, `entitlements-faculty.plist`, and dedicated JIT-enabled `entitlements-webengine.plist` for `QtWebEngineProcess` helper processes), configures `NSScreenCaptureUsageDescription`, camera/microphone/Local Network `Info.plist` keys, `NSSupportsAutomaticGraphicsSwitching`, and `LSArchitecturePriority`.
* Signs inside-out before running `--self-check` and `verify_signed_app`, then packages non-relocatable `.pkg` installers (`preinstall` stopping prior daemon cleanly; `postinstall` enabling `system/com.examproctor.daemon` and launching onboarding into the active Aqua GUI session) and `.dmg` distribution images.

### Continuous Integration & Security Workflows (`.github/workflows/`)

* **`ci.yml`, `docker-publish.yml`, `security-scan.yml`:** Hardened with top-level least-privilege `permissions: contents: read` (write scopes narrowed strictly to packaging/publishing jobs) and **all 33 `uses:` action references pinned to immutable 40-char commit SHAs** (`# vX.Y.Z` tag comments). `ci.yml` runs `oxlint` + `npm test` (`19` tests in `tests/frontend_unit.test.mjs`) + Vite build + `validate_frontend_and_system.py`, `pytest` cross-platform suites (incl. Hypothesis tests; `test_client_agent_and_scripts.py` runs on Windows only), `pg17-schema-verify` (PG 17 schema parity check), Docker Buildx + container verification, native Windows/macOS installer compilation, and automatic pruning of older `ci-build-*` pre-releases. `docker-publish.yml` publishes to `ghcr.io` on `v*` tags / `workflow_dispatch`. `security-scan.yml` runs `bandit -lll` (hard-fails on High; `bandit-report.json` uploaded), **Semgrep CE** (advisory `|| true`), conditional `pip-audit` (hard-fails on non-allowlisted advisories; unfixed `CVE-2026-137940` warned), Trivy (`trivy-report.json`), and `npm audit --audit-level=moderate` (hard-fails). See `tests/load/exam_load.js` for the reusable `k6` load benchmark.
