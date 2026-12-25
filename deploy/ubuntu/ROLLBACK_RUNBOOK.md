# ExamProctor SaaS — Rollback Runbook

> **Deployment Note:** Active LAN & multi-college testing currently runs on **Windows + Docker Desktop (WSL2)** (6c/12t, 16 GB RAM, `~250 GB` SSD with `json-file` `10m × 3` log rotation, `UVICORN_WORKERS=3`, `MAX_CONCURRENT_PASSWORD_HASHES=2`, `cap_drop: [ALL]` + 8 minimal `cap_add`, Compose default `4.5` CPUs / `6g` RAM — Desktop A `.env` tuned to `5.0` CPUs / `7g` RAM; Valkey `exam-redis` runs `maxmemory-policy noeviction` and backs Pub/Sub, lockouts, jobs, tenant cache epoch, and launch/bootstrap tickets; unused secondary `1 TB` HDD reserved for future backup/archive automation). Ubuntu files under `deploy/ubuntu/` are kept as future post-testing production reference.

Use this runbook to roll back an application release, desktop installer bundle, Docker image, `APP_SECRET_KEY` slot-PIN encryption, or database migration cleanly without losing immutable audit or billing records.

## 1. Desktop Installer Rollback

Fresh **`1.0.1`** baseline assets live in `release-assets/` (all prior `1.0.13`/`1.0.15`/`1.0.20` archives purged after `1.0.1` verification). Before future `1.0.2+` refreshes, back up `release-assets/` to `backups/release-assets-<prev-ver>/`:

To roll back installers:
```powershell
Copy-Item C:\exam-portal\backups\release-assets-<prev-ver>\* C:\exam-portal\release-assets\ -Force
Get-Content C:\exam-portal\release-assets\SHA256SUMS.txt
docker compose restart exam-server
```
Clients already running a newer version will **not** be forced to downgrade because `/api/kiosk/app-manifest` enforces no-downgrade semver comparison. **One-time note:** If a test workstation previously installed `1.0.20`, uninstall it before installing the clean `1.0.1` baseline (installers intentionally refuse downgrades).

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

## 3. Database Migration Notes (`006`–`011`)

All six migrations are **additive and idempotent** (safe to re-run):
- **`migrations/006_bank_transfer_invoicing_and_indexes.sql`**: adds Rule 46 / bank-transfer columns to `tenant_invoices`, adds `is_anonymized`/`anonymized_at` to `academic_students`, creates append-only `invoice_payments` table + RLS/REVOKE, updates `trg_fn_tenant_invoices_protect_issued()`, and drops duplicate `idx_tenants_slug`.
- **`migrations/007_perf_and_pagination_indexes.sql`**: adds `idx_audit_log_tenant_slot_created` and `idx_tenant_invoices_tenant_created_id`.
- **`migrations/008_iso_date_checks_and_index_polish.sql`**: drops 3 exact-duplicate + 7 prefix-redundant indexes, adds `idx_code_snapshots_slot` & `idx_broadcast_messages_slot`, and enforces ISO `YYYY-MM-DD` CHECK constraints on contract/invoice/payment dates.
- **`migrations/009_db_toggles_and_atomic_ops.sql`**: sets DB-heavy tenant toggles (`camera_proctoring`, `code_history_snapshots`, `student_avatars`, `store_info_telemetry`) default `false` for new colleges, adds `exam_slots.enable_camera_proctoring` default `false` and `candidates.workspace_initialized`, and installs 3 locked atomic RPCs (`merge_mcq_response`, `increment_candidate_keystrokes`, `rename_candidate_draft`).
- **`migrations/010_rename_draft_fix.sql`**: forward-only replacement of `public.rename_candidate_draft(...)` handling blank/trimmed prefixes cleanly with `SECURITY INVOKER` and `SET search_path = public, pg_temp`.
- **`migrations/011_schema_parity_and_fk_idx.sql`**: updates `tenant_invoices.sac_code` default from `'998314'` → `'998315'` and adds composite FK index `idx_code_snapshots_slot_roll` on `code_snapshots (slot_id, roll_number)`, followed by `NOTIFY pgrst, 'reload schema'`.

### Safe Rollback Policy
- Do **NOT** disable `trg_audit_log_append_only`, `trg_tenant_invoices_no_delete`, or `trg_invoice_payments_append_only` in production.
- If an app rollback is needed after `006`–`011` are applied, the older app code **ignores** the extra nullable/defaulted columns, extra indexes, and RPCs safely — roll back the **app container** first before touching schema (`010` is a forward-only function replacement; `011`'s `sac_code` default change only affects newly inserted draft rows).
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
4. Do NOT print or commit `.env` or any credential/secret files.

## 5. Rotating `APP_SECRET_KEY` / Slot PINs (`enc:v1:`)

To rotate `APP_SECRET_KEY` without losing access to encrypted `exam_slots` PINs (`entry_password`, `viva_password`, `viva_end_password`, `finish_password`), run `scripts/reencrypt_slot_pins.py` first with `--dry-run`, then live, keeping secrets solely in environment variables (or interactive `getpass`):

```powershell
$env:OLD_APP_SECRET_KEY = "<old-secret>"
$env:NEW_APP_SECRET_KEY = "<new-secret>"
python scripts/reencrypt_slot_pins.py --backend supabase --old-secret-env OLD_APP_SECRET_KEY --new-secret-env NEW_APP_SECRET_KEY --dry-run
python scripts/reencrypt_slot_pins.py --backend supabase --old-secret-env OLD_APP_SECRET_KEY --new-secret-env NEW_APP_SECRET_KEY
```

After updating `.env` with the new `APP_SECRET_KEY`, restart `exam-server`. Keep `OLD_APP_SECRET_KEY` out of git and clear both env vars immediately.

> **Do NOT rotate `EXAM_HMAC_SECRET` casually:** Changing `EXAM_HMAC_SECRET` breaks HMAC-SHA256 verification of all historical sealed evidence ZIP bundles signed with the previous secret. Always store `EXAM_HMAC_SECRET` explicitly in `.env` / `.env.prod` and keep an offline backup when migrating servers.
