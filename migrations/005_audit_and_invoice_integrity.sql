-- =============================================================================
-- EXAMPROCTOR — MIGRATION 005: AUDIT LOG APPEND-ONLY & INVOICE INTEGRITY
-- =============================================================================
-- Additive, idempotent migration on top of `004_pg17_security_and_gst_check.sql`.
-- Safe to run multiple times on PostgreSQL 15/16/17 / Supabase.
-- Does NOT modify immutable `001`, `002`, `003`, or `004`.
--
-- Remember: objects created by `supabase_admin` are NOT covered by `postgres`
-- default privileges, so this migration explicitly sets search_path and revokes
-- EXECUTE FROM PUBLIC, anon, authenticated on every function created/updated.
-- =============================================================================

-- 1. Append-only immutability trigger on public.audit_log
--    (Confirmed zero runtime UPDATE/DELETE callers across backend/*.py.)
CREATE OR REPLACE FUNCTION public.trg_fn_audit_log_append_only()
RETURNS TRIGGER LANGUAGE plpgsql
SET search_path = public, pg_temp AS $$
BEGIN
    RAISE EXCEPTION 'audit_log is append-only; % operations are prohibited.', TG_OP;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.trg_fn_audit_log_append_only() FROM PUBLIC, anon, authenticated;

DROP TRIGGER IF EXISTS trg_audit_log_append_only ON public.audit_log;
CREATE TRIGGER trg_audit_log_append_only
    BEFORE UPDATE OR DELETE ON public.audit_log
    FOR EACH ROW EXECUTE FUNCTION public.trg_fn_audit_log_append_only();

-- 2. Arithmetic integrity CHECK constraints on public.tenant_invoices (NOT VALID
--    so any legacy probe rows cannot block migration while all new writes are checked).
ALTER TABLE public.tenant_invoices
    DROP CONSTRAINT IF EXISTS tenant_invoices_total_math_check;
ALTER TABLE public.tenant_invoices
    ADD CONSTRAINT tenant_invoices_total_math_check
    CHECK (base_amount_paise + gst_amount_paise = total_amount_paise) NOT VALID;

ALTER TABLE public.tenant_invoices
    DROP CONSTRAINT IF EXISTS tenant_invoices_gst_split_check;
ALTER TABLE public.tenant_invoices
    ADD CONSTRAINT tenant_invoices_gst_split_check
    CHECK (cgst_paise + sgst_paise + igst_paise = gst_amount_paise) NOT VALID;

-- 3. Strengthen trg_fn_tenant_invoices_protect_issued() to also lock issued_at,
--    created_at, and created_by once an invoice leaves DRAFT.
CREATE OR REPLACE FUNCTION public.trg_fn_tenant_invoices_protect_issued()
RETURNS TRIGGER LANGUAGE plpgsql
SET search_path = public, pg_temp AS $$
BEGIN
    IF OLD.status = 'VOID' THEN
        RAISE EXCEPTION 'VOID invoices are permanently immutable.';
    END IF;
    IF OLD.status IN ('ISSUED', 'PAID') THEN
        IF NEW.invoice_number IS DISTINCT FROM OLD.invoice_number
           OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
           OR NEW.financial_year IS DISTINCT FROM OLD.financial_year
           OR NEW.semester_code IS DISTINCT FROM OLD.semester_code
           OR NEW.seller_legal_name IS DISTINCT FROM OLD.seller_legal_name
           OR NEW.seller_gstin IS DISTINCT FROM OLD.seller_gstin
           OR NEW.seller_state_code IS DISTINCT FROM OLD.seller_state_code
           OR NEW.seller_address IS DISTINCT FROM OLD.seller_address
           OR NEW.sac_code IS DISTINCT FROM OLD.sac_code
           OR NEW.buyer_legal_name IS DISTINCT FROM OLD.buyer_legal_name
           OR NEW.buyer_gstin IS DISTINCT FROM OLD.buyer_gstin
           OR NEW.buyer_state_code IS DISTINCT FROM OLD.buyer_state_code
           OR NEW.buyer_billing_address IS DISTINCT FROM OLD.buyer_billing_address
           OR NEW.billable_students IS DISTINCT FROM OLD.billable_students
           OR NEW.unit_price_paise IS DISTINCT FROM OLD.unit_price_paise
           OR NEW.gst_rate_bps IS DISTINCT FROM OLD.gst_rate_bps
           OR NEW.base_amount_paise IS DISTINCT FROM OLD.base_amount_paise
           OR NEW.cgst_paise IS DISTINCT FROM OLD.cgst_paise
           OR NEW.sgst_paise IS DISTINCT FROM OLD.sgst_paise
           OR NEW.igst_paise IS DISTINCT FROM OLD.igst_paise
           OR NEW.gst_amount_paise IS DISTINCT FROM OLD.gst_amount_paise
           OR NEW.total_amount_paise IS DISTINCT FROM OLD.total_amount_paise
           OR NEW.issued_at IS DISTINCT FROM OLD.issued_at
           OR NEW.created_at IS DISTINCT FROM OLD.created_at
           OR NEW.created_by IS DISTINCT FROM OLD.created_by
        THEN
            RAISE EXCEPTION 'Issued/paid invoice financial/metadata fields are immutable; void and reissue instead.';
        END IF;
        IF OLD.status = 'PAID' AND NEW.status NOT IN ('PAID', 'VOID') THEN
            RAISE EXCEPTION 'Paid invoices cannot revert to %.', NEW.status;
        END IF;
        IF OLD.status = 'ISSUED' AND NEW.status NOT IN ('ISSUED', 'PAID', 'VOID') THEN
            RAISE EXCEPTION 'Issued invoices cannot revert to %.', NEW.status;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.trg_fn_tenant_invoices_protect_issued() FROM PUBLIC, anon, authenticated;

-- 4. Prevent duplicate active (non-VOID) invoices for the same (tenant_id, semester_code).
--    Matches invoice_service.generate_draft_invoice() duplicate guard.
CREATE UNIQUE INDEX IF NOT EXISTS uq_tenant_invoices_active_semester
    ON public.tenant_invoices (tenant_id, semester_code)
    WHERE status IN ('DRAFT', 'ISSUED', 'PAID');

NOTIFY pgrst, 'reload schema';
