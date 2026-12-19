-- =============================================================================
-- EXAMPROCTOR — MIGRATION 002: INSTITUTIONAL PROFILE, QUOTAS & ENTITLEMENTS
-- =============================================================================
-- Additive, idempotent migration on top of `001_multitenant_option_b.sql`.
-- Safe to run multiple times on PostgreSQL 15/16 / Supabase.
-- Does NOT modify `001_multitenant_option_b.sql`.
-- Privacy note: Institutional / business identifiers ONLY (GSTIN, PAN, TAN,
-- AISHE/affiliation code). No personal government IDs (no Aadhaar/SSN/etc.).
-- =============================================================================

-- 1. Institutional Identity
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS legal_name TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS institution_type TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS affiliation_body TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS affiliation_code TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS website_url TEXT NOT NULL DEFAULT '';

-- 2. Registered Address
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS address_line1 TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS address_line2 TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS city TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS district TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS state TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS state_code TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS postal_code TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS country TEXT NOT NULL DEFAULT 'India';

-- 3. Key Contacts (Primary Authorized, Technical/Lab IT, Billing/Accounts)
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS primary_contact_name TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS primary_contact_designation TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS primary_contact_email TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS primary_contact_phone TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS tech_contact_name TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS tech_contact_email TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS tech_contact_phone TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS billing_contact_name TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS billing_contact_email TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS billing_contact_phone TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS billing_same_as_address BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS billing_address TEXT NOT NULL DEFAULT '';

-- 4. Commercial, Tax, Contract & Onboarding Lifecycle
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS gstin TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS pan TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS tan TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS mou_reference TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS contract_start_date TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS contract_end_date TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS auto_expire_to_read_only BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS onboarding_status TEXT NOT NULL DEFAULT 'LIVE';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS approved_by TEXT NOT NULL DEFAULT '';
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS approved_at TIMESTAMPTZ;
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS internal_notes TEXT NOT NULL DEFAULT '';

-- 5. Per-Tenant Quotas (NULL = unlimited / global cap)
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS max_students INTEGER CHECK (max_students IS NULL OR max_students >= 0);
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS max_faculty INTEGER CHECK (max_faculty IS NULL OR max_faculty >= 0);
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS max_concurrent_candidates INTEGER CHECK (max_concurrent_candidates IS NULL OR max_concurrent_candidates >= 0);
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS max_storage_mb INTEGER CHECK (max_storage_mb IS NULL OR max_storage_mb >= 0);

-- 6. Granular Module Entitlements (JSONB; default all enabled for legacy compatibility)
ALTER TABLE public.tenants ADD COLUMN IF NOT EXISTS entitlements JSONB NOT NULL DEFAULT '{}'::jsonb;

-- 7. CHECK constraints (idempotent via DO block)
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_tenants_institution_type'
    ) THEN
        ALTER TABLE public.tenants ADD CONSTRAINT chk_tenants_institution_type
            CHECK (institution_type IN ('', 'UNIVERSITY', 'AUTONOMOUS_COLLEGE', 'AFFILIATED_COLLEGE', 'INSTITUTE', 'COACHING', 'OTHER'));
    END IF;
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_tenants_onboarding_status'
    ) THEN
        ALTER TABLE public.tenants ADD CONSTRAINT chk_tenants_onboarding_status
            CHECK (onboarding_status IN ('PENDING_REVIEW', 'APPROVED', 'LIVE', 'SUSPENDED', 'CHURNED'));
    END IF;
END $$;

-- 8. Backfill existing tenants' empty entitlements to all-enabled defaults
UPDATE public.tenants
SET entitlements = '{
    "coding_lab": true,
    "mcq_exams": true,
    "sql_mariadb": true,
    "sql_postgres": true,
    "sql_sqlite": true,
    "web_preview": true,
    "gpu_cuda": true,
    "camera_proctoring": true,
    "audio_proctoring": true,
    "viva_pause": true,
    "similarity_check": true,
    "transcript_publishing": true,
    "exports_advanced": true,
    "bulk_student_import": true,
    "api_audit_viewer": true,
    "custom_branding": true,
    "custom_login_bg": true
}'::jsonb
WHERE entitlements IS NULL OR entitlements = '{}'::jsonb;

-- 9. Helpful operational indexes
CREATE INDEX IF NOT EXISTS idx_tenants_onboarding_status ON public.tenants(onboarding_status);
CREATE INDEX IF NOT EXISTS idx_tenants_gstin ON public.tenants(gstin) WHERE gstin <> '';
CREATE INDEX IF NOT EXISTS idx_tenants_contract_end ON public.tenants(contract_end_date) WHERE contract_end_date <> '';
