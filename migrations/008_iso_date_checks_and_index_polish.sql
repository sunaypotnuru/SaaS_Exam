DROP INDEX IF EXISTS public.idx_academic_students_tenant_roll;
DROP INDEX IF EXISTS public.idx_code_drafts_slot_roll_file;
DROP INDEX IF EXISTS public.idx_exam_slots_tenant_lab_id;

DROP INDEX IF EXISTS public.idx_academic_subjects_tenant;
DROP INDEX IF EXISTS public.idx_candidates_tenant_slot;
DROP INDEX IF EXISTS public.idx_exam_slots_tenant_faculty;
DROP INDEX IF EXISTS public.idx_submissions_tenant_slot;
DROP INDEX IF EXISTS public.idx_billing_tenant_sem;
DROP INDEX IF EXISTS public.idx_tenant_invoices_tenant_created;
DROP INDEX IF EXISTS public.idx_tenant_settings_tenant;

CREATE INDEX IF NOT EXISTS idx_code_snapshots_slot
    ON public.code_snapshots (slot_id);
CREATE INDEX IF NOT EXISTS idx_broadcast_messages_slot
    ON public.broadcast_messages (slot_id);

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.tenants'::regclass
          AND conname = 'tenants_contract_start_date_fmt_check'
    ) THEN
        ALTER TABLE public.tenants
            ADD CONSTRAINT tenants_contract_start_date_fmt_check
            CHECK (contract_start_date = '' OR contract_start_date ~ '^\d{4}-\d{2}-\d{2}$');
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.tenants'::regclass
          AND conname = 'tenants_contract_end_date_fmt_check'
    ) THEN
        ALTER TABLE public.tenants
            ADD CONSTRAINT tenants_contract_end_date_fmt_check
            CHECK (contract_end_date = '' OR contract_end_date ~ '^\d{4}-\d{2}-\d{2}$');
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.tenant_invoices'::regclass
          AND conname = 'tenant_invoices_due_date_fmt_check'
    ) THEN
        ALTER TABLE public.tenant_invoices
            ADD CONSTRAINT tenant_invoices_due_date_fmt_check
            CHECK (due_date = '' OR due_date ~ '^\d{4}-\d{2}-\d{2}$');
    END IF;

    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conrelid = 'public.invoice_payments'::regclass
          AND conname = 'invoice_payments_payment_date_fmt_check'
    ) THEN
        ALTER TABLE public.invoice_payments
            ADD CONSTRAINT invoice_payments_payment_date_fmt_check
            CHECK (payment_date ~ '^\d{4}-\d{2}-\d{2}$');
    END IF;
END $$;

NOTIFY pgrst, 'reload schema';
