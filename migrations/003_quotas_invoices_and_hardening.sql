-- =============================================================================
-- EXAMPROCTOR — MIGRATION 003: GST INVOICES, SEQUENCES & HARDENING
-- =============================================================================
-- Additive, idempotent migration on top of `002_tenant_entitlements_and_profile.sql`.
-- Safe to run multiple times on PostgreSQL 15/16 / Supabase.
-- Does NOT modify `001_multitenant_option_b.sql` or `002_tenant_entitlements_and_profile.sql`.
-- =============================================================================

-- 1. FY-scoped atomic invoice sequence counter table (no gaps under rollback)
CREATE TABLE IF NOT EXISTS public.invoice_sequences (
    financial_year  TEXT PRIMARY KEY,
    last_number     INTEGER NOT NULL DEFAULT 0 CHECK (last_number >= 0),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 2. GST Invoices table (immutable once ISSUED/PAID/VOID; DELETE always blocked)
CREATE TABLE IF NOT EXISTS public.tenant_invoices (
    id                      TEXT PRIMARY KEY,
    tenant_id               TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    invoice_number          TEXT NOT NULL UNIQUE,
    financial_year          TEXT NOT NULL,
    semester_code           TEXT NOT NULL,
    status                  TEXT NOT NULL DEFAULT 'DRAFT'
                            CHECK (status IN ('DRAFT', 'ISSUED', 'PAID', 'VOID')),
    -- Seller snapshot (verify SAC code & seller GSTIN with CA before live invoicing)
    seller_legal_name       TEXT NOT NULL DEFAULT '',
    seller_gstin            TEXT NOT NULL DEFAULT '',
    seller_state_code       TEXT NOT NULL DEFAULT '',
    seller_address          TEXT NOT NULL DEFAULT '',
    sac_code                TEXT NOT NULL DEFAULT '998314',
    -- Buyer snapshot
    buyer_legal_name        TEXT NOT NULL DEFAULT '',
    buyer_gstin             TEXT NOT NULL DEFAULT '',
    buyer_state_code        TEXT NOT NULL DEFAULT '',
    buyer_billing_address   TEXT NOT NULL DEFAULT '',
    -- Exact integer paise amounts (zero floating-point rounding drift)
    billable_students       INTEGER NOT NULL DEFAULT 0 CHECK (billable_students >= 0),
    unit_price_paise        INTEGER NOT NULL DEFAULT 0 CHECK (unit_price_paise >= 0),
    gst_rate_bps            INTEGER NOT NULL DEFAULT 1800 CHECK (gst_rate_bps >= 0),
    base_amount_paise       INTEGER NOT NULL DEFAULT 0 CHECK (base_amount_paise >= 0),
    cgst_paise              INTEGER NOT NULL DEFAULT 0 CHECK (cgst_paise >= 0),
    sgst_paise              INTEGER NOT NULL DEFAULT 0 CHECK (sgst_paise >= 0),
    igst_paise              INTEGER NOT NULL DEFAULT 0 CHECK (igst_paise >= 0),
    gst_amount_paise        INTEGER NOT NULL DEFAULT 0 CHECK (gst_amount_paise >= 0),
    total_amount_paise      INTEGER NOT NULL DEFAULT 0 CHECK (total_amount_paise >= 0),
    -- Lifecycle & audit fields
    issued_at               TIMESTAMPTZ,
    due_date                TEXT NOT NULL DEFAULT '',
    paid_at                 TIMESTAMPTZ,
    payment_reference       TEXT NOT NULL DEFAULT '',
    voided_at               TIMESTAMPTZ,
    void_reason             TEXT NOT NULL DEFAULT '',
    notes                   TEXT NOT NULL DEFAULT '',
    created_by              TEXT NOT NULL DEFAULT '',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_tenant_invoices_tenant_created
    ON public.tenant_invoices (tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_tenant_invoices_tenant_sem
    ON public.tenant_invoices (tenant_id, semester_code);
CREATE INDEX IF NOT EXISTS idx_tenant_invoices_status
    ON public.tenant_invoices (status, financial_year);

-- 3. Immutability trigger: block DELETE always; protect financial fields once issued
CREATE OR REPLACE FUNCTION public.trg_fn_tenant_invoices_no_delete()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'tenant_invoices rows cannot be deleted; void the invoice instead.';
END;
$$;

DROP TRIGGER IF EXISTS trg_tenant_invoices_no_delete ON public.tenant_invoices;
CREATE TRIGGER trg_tenant_invoices_no_delete
    BEFORE DELETE ON public.tenant_invoices
    FOR EACH ROW EXECUTE FUNCTION public.trg_fn_tenant_invoices_no_delete();

CREATE OR REPLACE FUNCTION public.trg_fn_tenant_invoices_protect_issued()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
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
        THEN
            RAISE EXCEPTION 'Issued/paid invoice financial fields are immutable; void and reissue instead.';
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

DROP TRIGGER IF EXISTS trg_tenant_invoices_protect_issued ON public.tenant_invoices;
CREATE TRIGGER trg_tenant_invoices_protect_issued
    BEFORE UPDATE ON public.tenant_invoices
    FOR EACH ROW EXECUTE FUNCTION public.trg_fn_tenant_invoices_protect_issued();

-- 4. Row Level Security (lock from anon/authenticated; service_role enforces tenant_id in app)
ALTER TABLE public.invoice_sequences ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tenant_invoices   ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON public.invoice_sequences, public.tenant_invoices FROM anon, authenticated;
GRANT ALL ON public.invoice_sequences, public.tenant_invoices TO service_role;

NOTIFY pgrst, 'reload schema';
