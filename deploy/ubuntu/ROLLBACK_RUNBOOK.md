# ExamProctor SaaS — Rollback Runbook

> **Deployment Note:** Active LAN & multi-college testing currently runs on **Windows + Docker Desktop (WSL2)** (6c/12t, 16 GB RAM, `~250 GB` SSD with `json-file` `10m × 3` log rotation, `UVICORN_WORKERS=3`, `MAX_CONCURRENT_PASSWORD_HASHES=2`, `4.5` CPUs; unused secondary `1 TB` HDD reserved for future backup/archive automation). Ubuntu files under `deploy/ubuntu/` are kept as future post-testing production reference.

Use this runbook to roll back an application release, desktop installer bundle, Docker image, `APP_SECRET_KEY` slot-PIN encryption, or database migration cleanly without losing immutable audit or billing records.

## 1. Desktop Installer Rollback

Rollback copies are kept gitignored on Desktop A:
- `backups/release-assets-1.0.13/` (previous baseline)
- `backups/release-assets-1.0.15/` (pre-Prompt-4 baseline)

To roll back installers:
```powershell
Copy-Item C:\exam-portal\backups\release-assets-1.0.15\* C:\exam-portal\release-assets\ -Force
Get-Content C:\exam-portal\release-assets\SHA256SUMS.txt
docker compose restart exam-server
```
Clients already running a newer version will **not** be forced to downgrade because `/api/kiosk/app-manifest` enforces no-downgrade semver comparison.

## 2. Docker Server Image Rollback

Tag the current working image before deploying a new build:
```powershell
docker tag examproctor-cloud:v1 examproctor-cloud:rollback
```
To roll back:
```powershell
docker tag examproctor-cloud:rollback examproctor-cloud:v1
docker compose up -d --no-build exam-server
docker compose ps
docker logs --tail 100 exam-server
```
Verify:
- `GET http://admin.10.0.11.155.sslip.io/api/health/live` -> `200`
- `GET http://admin.10.0.11.155.sslip.io/api/health/ready` -> `200`

## 3. Database Migration Notes (`006` & `007`)

Both migrations are **additive and idempotent** (safe to re-run):
- **`migrations/006_bank_transfer_invoicing_and_indexes.sql`**: adds Rule 46 / bank-transfer columns to `tenant_invoices`, adds `is_anonymized`/`anonymized_at` to `academic_students`, creates append-only `invoice_payments` table + RLS/REVOKE, updates `trg_fn_tenant_invoices_protect_issued()`, and drops duplicate `idx_tenants_slug`.
- **`migrations/007_perf_and_pagination_indexes.sql`**: adds `idx_audit_log_tenant_slot_created` and `idx_tenant_invoices_tenant_created_id`.

### Safe Rollback Policy
- Do **NOT** disable `trg_audit_log_append_only`, `trg_tenant_invoices_no_delete`, or `trg_invoice_payments_append_only` in production.
- If an app rollback is needed after `006`/`007` are applied, the older app code **ignores** the extra nullable/defaulted columns and extra indexes safely — roll back the **app container** first before touching schema.
- Only if `007` indexes ever need removal:
  ```sql
  DROP INDEX IF EXISTS public.idx_audit_log_tenant_slot_created;
  DROP INDEX IF EXISTS public.idx_tenant_invoices_tenant_created_id;
  ```
- Only on a **non-production empty DB** where `invoice_payments` has 0 rows:
  ```sql
  DROP TABLE IF EXISTS public.invoice_payments;
  ```
- Never drop `invoice_payments` once real UTR payment records exist; use Credit Note / `VOID` workflows instead.

## 4. Emergency Restore Verification

Confirm post-rollback state:
1. `public.faculty_users` still contains the active `SUPER_ADMIN`.
2. `public.tenants` and `public.invoice_sequences` are intact.
3. Unauthenticated publishable-key probes remain denied across all public tables (`RLS=true`).
4. Do NOT print or commit `.env` or `uai_admin_credentials.txt`.

## 5. Rotating `APP_SECRET_KEY` / Slot PINs (`enc:v1:`)

To rotate `APP_SECRET_KEY` without losing access to encrypted `exam_slots` PINs (`entry_password`, `viva_password`, `viva_end_password`, `finish_password`), run `scripts/reencrypt_slot_pins.py` first with `--dry-run`, then live, keeping secrets solely in environment variables (or interactive `getpass`):

```powershell
$env:OLD_APP_SECRET_KEY = "<old-secret>"
$env:NEW_APP_SECRET_KEY = "<new-secret>"
python scripts/reencrypt_slot_pins.py --backend supabase --old-secret-env OLD_APP_SECRET_KEY --new-secret-env NEW_APP_SECRET_KEY --dry-run
python scripts/reencrypt_slot_pins.py --backend supabase --old-secret-env OLD_APP_SECRET_KEY --new-secret-env NEW_APP_SECRET_KEY
```

After updating `.env` with the new `APP_SECRET_KEY`, restart `exam-server`. Keep `OLD_APP_SECRET_KEY` out of git and clear both env vars immediately.
