# Windows -> Ubuntu Multi-Tenant Migration Checklist

> Cutover ONLY after the active university examination concludes.

## 1. Pre-Migration Preparation
1. Freeze live exam slots and take a full backup:
   - Run `python scripts/backup_exam_data.py` (set `SUPABASE_DB_URL` if using external PostgreSQL/Supabase).
   - Export each college logically if needed: `python scripts/backup_exam_data.py --tenant-slug default --sqlite-path <copied-sqlite>`.
2. Fresh databases initialize cleanly from the single consolidated `supabase_schema.sql` (19 tables incl. append-only `invoice_payments`, 3 locked RPCs from `009`, 0 migrations, 0 seeds). For older existing databases, apply `migrations/006` → `007` → `008` → `009_db_toggles_and_atomic_ops.sql` in order (all additive & idempotent; verify on a staging clone first; `migrations/001`–`005` kept for earlier upgrades). Note: `audit_log` uses an append-only trigger (`trg_audit_log_append_only`) + `ON DELETE RESTRICT` on `tenant_id`, so audited test colleges should be `SUSPENDED`/archived rather than hard-deleted.
3. Verify `SUPER_ADMIN` (`PLATFORM_ADMIN_EMAIL` / `PLATFORM_ADMIN_PASSWORD`) is active with `tenant_id = NULL`, `SEED_DEFAULT_ADMIN=false` prevents recreating a `tenant-default` `ADMIN`, `ENABLE_API_DOCS=false` in strict prod, `FACULTY_IDLE_TIMEOUT_MINUTES=120`, `SLOW_QUERY_THRESHOLD_MS=250`, and leave `APP_VERSION` unset in `.env` so `release-meta.json` (`1.0.20` on `20abc19`) drives manifest versioning automatically. See [ROLLBACK_RUNBOOK.md](ROLLBACK_RUNBOOK.md) for installer/Docker/migration rollback steps.
4. Rotate `SESSION_SECRET` and `EVIDENCE_HMAC_KEY` only with a documented transition plan (rotating `EVIDENCE_HMAC_KEY` invalidates verification of historical bundles signed with the old key).

## 2. DNS, TLS & `netsh portproxy` Retirement
1. Point wildcard DNS `*.<BASE_DOMAIN>` and `admin.<BASE_DOMAIN>` to the Ubuntu primary server IP.
2. Check for **DNS rebinding protection** on campus/office routers if testing with `*.<BASE_DOMAIN>` (RFC 1918 replies are sometimes dropped by ISP DNS resolvers; verify from a lab laptop with `nslookup admin.<BASE_DOMAIN>` and `nslookup <college-slug>.<BASE_DOMAIN>`).
3. On the old Windows host (after cutover), retire the portproxy rule:
   ```powershell
   netsh interface portproxy delete v4tov4 listenport=80 listenaddress=0.0.0.0
   ```
4. Verify `MULTI_TENANT_STRICT=true`, `TRUST_PROXY_HEADERS=true`, and `FORCE_HTTPS=true` are set in `.env.prod` on Ubuntu.

## 3. Ubuntu Primary & Standby/Backup Node Strategy
- **Primary Ubuntu Node:** Runs `deploy/ubuntu/docker-compose.prod.yml` with Caddy TLS termination, `exam-server`, `exam-redis` (Valkey 9.2), `exam-mysql`, `exam-postgres`, and `exam_data` volume.
- **Standby / Backup Node:**
  - Nightly (or hourly during exam week) `rsync` of `exam_data` volume snapshots (`DATA_DIR/snapshots`, `DATA_DIR/branding`, `DATA_DIR/exports_tmp` excluded).
  - Automated `pg_dump` / Supabase PITR + MariaDB `mysqldump` shipped to off-host encrypted storage.
  - Keep `deploy/ubuntu/docker-compose.prod.yml` pre-pulled on the standby host so DNS failover to the standby IP restores service in minutes.
- **Firewall (UFW):** Allow only `22/tcp` (restricted SSH), `80/tcp`, and `443/tcp+udp`. Never expose `8000`, `3306`, or `5432` publicly.

## 4. Desktop / macOS Handoff Checklist (After macOS Team Merges)
- Desktop/macOS `web_shell.py` (`_LocalhostTcpBridge` Host rewrite), `app_main.py` (neutral `DEFAULT_SERVER_URL`, `is_trusted_server_url()` allowlist, logo SSRF guard, and `GetSystemWindowsDirectoryW` hardening), and `build_macos_installer.sh` are integrated on `develop` (auto-versioned **`1.0.20`** via `release-meta.json`; rollback archives in `backups/release-assets-1.0.13/` and `backups/release-assets-1.0.15/`). **Public-Domain Cutover Requirement:** `client_agent/app_main.py` `_trusted_domain_patterns()` hardcodes `10.0.11.155` / `10.0.11.155.sslip.io` for LAN testing — before retiring `10.0.11.155.sslip.io`, rebuild/re-stamp fresh desktop installers with the public domain added (or `EXAMPROCTOR_ALLOWED_DOMAINS` / `EXAMPROCTOR_DEFAULT_SERVER_URL` configured) so pre-installed clients do not hit the blocked-domain dialog. Note: Linux is supported for **server/Docker only**, not as a desktop kiosk client.

## 5. Post-Cutover Smoke Tests
- `https://admin.<BASE_DOMAIN>` loads Founder Console (`PlatformAdminApp`).
- `https://<uai>.<BASE_DOMAIN>` and `https://<collegeb>.<BASE_DOMAIN>` load distinct logos, titles, themes, and login backgrounds.
- Unknown host (e.g. `https://unknown.<BASE_DOMAIN>`) returns `404`.
- Verify `GET /api/health` returns minimal `{"status": "ok", "time": "..."}` and `GET /api/platform/health` returns full diagnostics (`migration_version: "009"`) only to platform `SUPER_ADMIN`.
- Run one sandbox exam start/finish and verify `semester_billing_ledger` skips `is_sandbox=true` tenants.
- Verify read-only Support View logs `SUPPORT_VIEW_READ` with `support_view_tenant_id` in `audit_log` and returns `403` on mutations.
