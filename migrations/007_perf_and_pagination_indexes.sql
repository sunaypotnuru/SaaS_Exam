CREATE INDEX IF NOT EXISTS idx_audit_log_tenant_slot_created
    ON public.audit_log (tenant_id, slot_id, created_at DESC, id DESC);

CREATE INDEX IF NOT EXISTS idx_tenant_invoices_tenant_created_id
    ON public.tenant_invoices (tenant_id, created_at DESC, id DESC);

NOTIFY pgrst, 'reload schema';
