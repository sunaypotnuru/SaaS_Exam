# Windows -> Ubuntu Multi-Tenant Migration Checklist

> Cutover ONLY after the active university examination concludes.

## 1. Pre-Migration Preparation
1. Freeze live exam slots and take a full backup:
   - Run `python scripts/backup_exam_data.py` (set `SUPABASE_DB_URL` if using external PostgreSQL/Supabase).
   - Export each college logically if needed: `python scripts/backup_exam_data.py --tenant-slug default --sqlite-path <copied-sqlite>`.
2. Confirm `migrations/001_multitenant_option_b.sql` has been tested against a **staging clone** of the production Supabase/PostgreSQL database first.
3. Verify `SUPER_ADMIN` credentials (`PLATFORM_ADMIN_EMAIL` / `PLATFORM_ADMIN_PASSWORD`) and default college `ADMIN` accounts after migration.
4. Rotate `SESSION_SECRET` and `EVIDENCE_HMAC_KEY` only with a documented transition plan (rotating `EVIDENCE_HMAC_KEY` invalidates verification of historical bundles signed with the old key).

## 2. DNS, TLS & `netsh portproxy` Retirement
1. Point wildcard DNS `*.<BASE_DOMAIN>` and `admin.<BASE_DOMAIN>` to the Ubuntu primary server IP.
2. Check for **DNS rebinding protection** on campus/office routers if testing with `*.10.0.11.155.sslip.io` (RFC 1918 replies are sometimes dropped by ISP DNS resolvers; add split-horizon DNS or router allowlist if needed).
3. On the old Windows host (after cutover), retire the portproxy rule:
   ```powershell
   netsh interface portproxy delete v4tov4 listenport=80 listenaddress=0.0.0.0
   ```
4. Verify `MULTI_TENANT_STRICT=true`, `TRUST_PROXY_HEADERS=true`, and `FORCE_HTTPS=true` are set in `.env.prod` on Ubuntu.

## 3. Ubuntu Primary & Standby/Backup Node Strategy
- **Primary Ubuntu Node:** Runs `deploy/ubuntu/docker-compose.prod.yml` with Caddy TLS termination, `exam-server`, `exam-mysql`, `exam-postgres`, and `exam_data` volume.
- **Standby / Backup Node:**
  - Nightly (or hourly during exam week) `rsync` of `exam_data` volume snapshots (`DATA_DIR/snapshots`, `DATA_DIR/branding`, `DATA_DIR/exports_tmp` excluded).
  - Automated `pg_dump` / Supabase PITR + MariaDB `mysqldump` shipped to off-host encrypted storage.
  - Keep `deploy/ubuntu/docker-compose.prod.yml` pre-pulled on the standby host so DNS failover to the standby IP restores service in minutes.
- **Firewall (UFW):** Allow only `22/tcp` (restricted SSH), `80/tcp`, and `443/tcp+udp`. Never expose `8000`, `3306`, or `5432` publicly.

## 4. Desktop / macOS Handoff Checklist (After macOS Team Merges)
Apply the Desktop Handoff Spec from the Phase 1–6 implementation summary:
- `client_agent/web_shell.py:323-471, 1084-1091` — rewrite HTTP `Host` header inside `_LocalhostTcpBridge` so HTTP LAN `*.sslip.io` testing routes to the right tenant subdomain (HTTPS prod bypasses the TCP bridge).
- `client_agent/app_main.py:63, 93-107, 201-213, 486` — neutral empty `DEFAULT_SERVER_URL`, explicit scheme handling for `*.sslip.io` HTTP testing, and workspace/college selector.
- `scripts/build_macos_installer.sh:24` — replace hardcoded university/IP defaults with empty/env-driven overrides.

## 5. Post-Cutover Smoke Tests
- `https://admin.<BASE_DOMAIN>` loads Founder Console (`PlatformAdminApp`).
- `https://<collegea>.<BASE_DOMAIN>` and `https://<collegeb>.<BASE_DOMAIN>` load distinct logos, titles, themes, and login backgrounds.
- Unknown host (e.g. `https://unknown.<BASE_DOMAIN>`) returns `404`.
- Verify `GET /api/health` returns minimal `{"status": "ok", "time": "..."}` and `GET /api/platform/health` returns full diagnostics only to platform `SUPER_ADMIN`.
- Run one sandbox exam start/finish and verify `semester_billing_ledger` skips `is_sandbox=true` tenants.
- Verify read-only Support View logs `SUPPORT_VIEW_READ` with `support_view_tenant_id` in `audit_log` and returns `403` on mutations.
