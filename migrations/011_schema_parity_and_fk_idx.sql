ALTER TABLE public.tenant_invoices
    ALTER COLUMN sac_code SET DEFAULT '998315';

CREATE INDEX IF NOT EXISTS idx_code_snapshots_slot_roll
    ON public.code_snapshots (slot_id, roll_number);

NOTIFY pgrst, 'reload schema';
