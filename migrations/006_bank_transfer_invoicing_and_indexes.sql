DROP INDEX IF EXISTS public.idx_tenants_slug;

ALTER TABLE public.academic_students
    ADD COLUMN IF NOT EXISTS is_anonymized BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS anonymized_at TIMESTAMPTZ;

ALTER TABLE public.tenant_invoices
    ADD COLUMN IF NOT EXISTS reverse_charge BOOLEAN NOT NULL DEFAULT FALSE,
    ADD COLUMN IF NOT EXISTS amount_in_words TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS authorized_signatory TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS credit_note_ref TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS seller_bank_account_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS seller_bank_name TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS seller_bank_account_no TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS seller_bank_ifsc TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS seller_bank_branch TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS seller_bank_upi TEXT NOT NULL DEFAULT '',
    ADD COLUMN IF NOT EXISTS amount_paid_paise INTEGER NOT NULL DEFAULT 0,
    ADD COLUMN IF NOT EXISTS tds_deducted_paise INTEGER NOT NULL DEFAULT 0;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.tenant_invoices'::regclass
          AND conname = 'tenant_invoices_amount_paid_check'
    ) THEN
        ALTER TABLE public.tenant_invoices
            ADD CONSTRAINT tenant_invoices_amount_paid_check
            CHECK (amount_paid_paise >= 0 AND tds_deducted_paise >= 0);
    END IF;
END $$;

DO $$
DECLARE
    cname TEXT;
BEGIN
    FOR cname IN
        SELECT conname
        FROM pg_constraint
        WHERE conrelid = 'public.tenant_invoices'::regclass
          AND contype = 'c'
          AND pg_get_constraintdef(oid) LIKE '%status%'
          AND pg_get_constraintdef(oid) LIKE '%DRAFT%'
          AND pg_get_constraintdef(oid) NOT LIKE '%PARTIALLY_PAID%'
    LOOP
        EXECUTE format('ALTER TABLE public.tenant_invoices DROP CONSTRAINT IF EXISTS %I', cname);
    END LOOP;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.tenant_invoices'::regclass
          AND conname = 'tenant_invoices_status_check'
    ) THEN
        ALTER TABLE public.tenant_invoices
            ADD CONSTRAINT tenant_invoices_status_check
            CHECK (status IN ('DRAFT', 'ISSUED', 'PARTIALLY_PAID', 'PAID', 'VOID'));
    END IF;
END $$;

DROP INDEX IF EXISTS public.uq_tenant_invoices_active_semester;
CREATE UNIQUE INDEX IF NOT EXISTS uq_tenant_invoices_active_semester
    ON public.tenant_invoices (tenant_id, semester_code)
    WHERE status IN ('DRAFT', 'ISSUED', 'PARTIALLY_PAID', 'PAID');

CREATE TABLE IF NOT EXISTS public.invoice_payments (
    id                      TEXT PRIMARY KEY,
    tenant_id               TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    invoice_id              TEXT NOT NULL REFERENCES public.tenant_invoices(id) ON DELETE RESTRICT,
    utr_reference           TEXT NOT NULL UNIQUE,
    payment_mode            TEXT NOT NULL CHECK (payment_mode IN ('NEFT', 'RTGS', 'IMPS', 'CHEQUE', 'OTHER')),
    payment_date            TEXT NOT NULL,
    amount_received_paise   INTEGER NOT NULL CHECK (amount_received_paise > 0),
    tds_deducted_paise      INTEGER NOT NULL DEFAULT 0 CHECK (tds_deducted_paise >= 0),
    tds_section_note        TEXT NOT NULL DEFAULT '',
    notes                   TEXT NOT NULL DEFAULT '',
    recorded_by             TEXT NOT NULL DEFAULT '',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_invoice_payments_invoice
    ON public.invoice_payments (invoice_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_invoice_payments_tenant
    ON public.invoice_payments (tenant_id, created_at DESC);

CREATE OR REPLACE FUNCTION public.trg_fn_invoice_payments_append_only()
RETURNS TRIGGER LANGUAGE plpgsql
SET search_path = public, pg_temp AS $$
BEGIN
    RAISE EXCEPTION 'invoice_payments is append-only; % operations are prohibited.', TG_OP;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.trg_fn_invoice_payments_append_only() FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.trg_fn_invoice_payments_append_only() SET search_path = public, pg_temp;

DROP TRIGGER IF EXISTS trg_invoice_payments_append_only ON public.invoice_payments;
CREATE TRIGGER trg_invoice_payments_append_only
    BEFORE UPDATE OR DELETE ON public.invoice_payments
    FOR EACH ROW EXECUTE FUNCTION public.trg_fn_invoice_payments_append_only();

CREATE OR REPLACE FUNCTION public.trg_fn_tenant_invoices_protect_issued()
RETURNS TRIGGER LANGUAGE plpgsql
SET search_path = public, pg_temp AS $$
BEGIN
    IF OLD.status = 'VOID' THEN
        RAISE EXCEPTION 'VOID invoices are permanently immutable.';
    END IF;
    IF OLD.status IN ('ISSUED', 'PARTIALLY_PAID', 'PAID') THEN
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
           OR NEW.reverse_charge IS DISTINCT FROM OLD.reverse_charge
           OR NEW.amount_in_words IS DISTINCT FROM OLD.amount_in_words
           OR NEW.authorized_signatory IS DISTINCT FROM OLD.authorized_signatory
           OR NEW.seller_bank_account_name IS DISTINCT FROM OLD.seller_bank_account_name
           OR NEW.seller_bank_name IS DISTINCT FROM OLD.seller_bank_name
           OR NEW.seller_bank_account_no IS DISTINCT FROM OLD.seller_bank_account_no
           OR NEW.seller_bank_ifsc IS DISTINCT FROM OLD.seller_bank_ifsc
           OR NEW.seller_bank_branch IS DISTINCT FROM OLD.seller_bank_branch
           OR NEW.seller_bank_upi IS DISTINCT FROM OLD.seller_bank_upi
           OR NEW.issued_at IS DISTINCT FROM OLD.issued_at
           OR NEW.created_at IS DISTINCT FROM OLD.created_at
           OR NEW.created_by IS DISTINCT FROM OLD.created_by
        THEN
            RAISE EXCEPTION 'Issued/paid invoice financial/metadata fields are immutable; void and reissue instead.';
        END IF;
        IF OLD.status = 'PAID' AND NEW.status NOT IN ('PAID', 'VOID') THEN
            RAISE EXCEPTION 'Paid invoices cannot revert to %.', NEW.status;
        END IF;
        IF OLD.status = 'PARTIALLY_PAID' AND NEW.status NOT IN ('PARTIALLY_PAID', 'PAID', 'VOID') THEN
            RAISE EXCEPTION 'Partially paid invoices cannot revert to %.', NEW.status;
        END IF;
        IF OLD.status = 'ISSUED' AND NEW.status NOT IN ('ISSUED', 'PARTIALLY_PAID', 'PAID', 'VOID') THEN
            RAISE EXCEPTION 'Issued invoices cannot revert to %.', NEW.status;
        END IF;
    END IF;
    RETURN NEW;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.trg_fn_tenant_invoices_protect_issued() FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.trg_fn_tenant_invoices_protect_issued() SET search_path = public, pg_temp;

ALTER TABLE public.invoice_payments ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.invoice_payments FROM anon, authenticated;
GRANT ALL ON public.invoice_payments TO service_role;

NOTIFY pgrst, 'reload schema';
