-- =============================================================================
-- EXAMPROCTOR — MIGRATION 004: PG17 SECURITY HARDENING & GST RATE CHECK
-- =============================================================================
-- Additive, idempotent migration on top of `003_quotas_invoices_and_hardening.sql`.
-- Safe to run multiple times on PostgreSQL 15/16/17 / Supabase.
-- Does NOT modify `001`, `002`, or `003`.
--
-- IMPORTANT NOTE ON `supabase_admin` DEFAULT PRIVILEGES:
-- `ALTER DEFAULT PRIVILEGES FOR ROLE postgres ...` below covers future objects
-- created by role `postgres` only. Objects created by `supabase_admin` (for
-- example via Supabase Dashboard or managed extensions) are NOT governed by
-- `postgres`'s default privileges. Every future migration MUST therefore
-- explicitly run `ENABLE ROW LEVEL SECURITY` and `REVOKE ... FROM PUBLIC, anon,
-- authenticated` on all newly created tables, sequences, and functions.
-- =============================================================================

-- 1. Enforce GST rate upper bound (<= 10000 bps = 100%) on tenant_invoices.
--    Uses NOT VALID so existing legacy/VOID rows (e.g. probe row `inv-chk-bad` /
--    `CHK/BAD/0001` with gst_rate_bps = 15000) do not block migration while every
--    new INSERT and UPDATE is strictly validated.
ALTER TABLE public.tenant_invoices
    DROP CONSTRAINT IF EXISTS tenant_invoices_gst_rate_bps_check;
ALTER TABLE public.tenant_invoices
    ADD CONSTRAINT tenant_invoices_gst_rate_bps_check
    CHECK (gst_rate_bps >= 0 AND gst_rate_bps <= 10000) NOT VALID;

-- 2. Lock down trigger functions: revoke EXECUTE from PUBLIC/anon/authenticated
--    and pin search_path to prevent schema-poisoning / search_path hijacking.
REVOKE EXECUTE ON FUNCTION public.prevent_billing_ledger_mutation() FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.prevent_billing_ledger_mutation() SET search_path = public, pg_temp;

REVOKE EXECUTE ON FUNCTION public.trg_fn_tenant_invoices_no_delete() FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.trg_fn_tenant_invoices_no_delete() SET search_path = public, pg_temp;

REVOKE EXECUTE ON FUNCTION public.trg_fn_tenant_invoices_protect_issued() FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.trg_fn_tenant_invoices_protect_issued() SET search_path = public, pg_temp;

-- 3. Harden default privileges for future objects created by role `postgres` in `public`.
--    (Reminder: still emit explicit REVOKE / ENABLE ROW LEVEL SECURITY per migration
--     in case objects are ever created under `supabase_admin` or another owner role.)
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    REVOKE ALL ON TABLES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    REVOKE ALL ON SEQUENCES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC, anon, authenticated;

NOTIFY pgrst, 'reload schema';
