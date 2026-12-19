-- =============================================================================
-- MIGRATION 001: OPTION B MULTI-TENANCY, BRANDING LOCKDOWN & IMMUTABLE BILLING
-- =============================================================================
-- Safe, idempotent, additive migration for existing single-tenant Supabase /
-- PostgreSQL deployments. Backfills all existing rows into tenant `slug='default'`.
-- DO NOT run against a live exam database during exam week — schedule maintenance
-- window AFTER exams conclude and take a verified pg_dump backup first.
-- =============================================================================

BEGIN;

-- 1. Create tenants & default tenant row
CREATE TABLE IF NOT EXISTS public.tenants (
    id                   TEXT PRIMARY KEY,
    slug                 TEXT UNIQUE NOT NULL CHECK (slug ~ '^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$'),
    display_name         TEXT NOT NULL DEFAULT '',
    portal_title         TEXT NOT NULL DEFAULT 'Online Examination System',
    short_name           TEXT NOT NULL DEFAULT 'EXAM',
    logo_url             TEXT NOT NULL DEFAULT '',
    favicon_url          TEXT NOT NULL DEFAULT '',
    theme_colors         JSONB NOT NULL DEFAULT '{}'::jsonb,
    login_bg_mode        TEXT NOT NULL DEFAULT 'default' CHECK (login_bg_mode IN ('default', 'color', 'image')),
    login_bg_url         TEXT NOT NULL DEFAULT '',
    login_bg_color       TEXT NOT NULL DEFAULT '',
    status               TEXT NOT NULL DEFAULT 'ACTIVE' CHECK (status IN ('ACTIVE', 'GRACE', 'READ_ONLY', 'SUSPENDED')),
    plan_type            TEXT NOT NULL DEFAULT 'PAYG' CHECK (plan_type IN ('PAYG', 'SEAT_PACK')),
    unit_price_paise     INTEGER NOT NULL DEFAULT 10000 CHECK (unit_price_paise >= 0),
    gst_rate_bps         INTEGER NOT NULL DEFAULT 1800 CHECK (gst_rate_bps >= 0 AND gst_rate_bps <= 10000),
    seat_quota           INTEGER CHECK (seat_quota IS NULL OR seat_quota >= 0),
    active_semester_code TEXT NOT NULL DEFAULT '2026-ODD',
    is_sandbox           BOOLEAN NOT NULL DEFAULT FALSE,
    custom_domain        TEXT UNIQUE,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Seed default tenant using legacy system_settings branding if present
INSERT INTO public.tenants (id, slug, display_name, portal_title, short_name, logo_url)
VALUES (
    'tenant-default',
    'default',
    COALESCE((SELECT value FROM public.system_settings WHERE key = 'institution_name' LIMIT 1), ''),
    COALESCE((SELECT NULLIF(value, '') FROM public.system_settings WHERE key = 'portal_title' LIMIT 1), 'Online Examination System'),
    COALESCE((SELECT NULLIF(value, '') FROM public.system_settings WHERE key = 'short_name' LIMIT 1), 'EXAM'),
    COALESCE((SELECT value FROM public.system_settings WHERE key = 'logo_url' LIMIT 1), '')
)
ON CONFLICT (slug) DO NOTHING;

-- 2. Per-tenant settings & migrate college-editable keys
CREATE TABLE IF NOT EXISTS public.tenant_settings (
    tenant_id   TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    key         TEXT NOT NULL,
    value       TEXT NOT NULL DEFAULT '',
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, key)
);

INSERT INTO public.tenant_settings (tenant_id, key, value, updated_at)
SELECT 'tenant-default', key, value, updated_at
FROM public.system_settings
WHERE key IN ('academic_years', 'departments', 'designations')
   OR key LIKE 'faculty_avatar:%'
ON CONFLICT (tenant_id, key) DO NOTHING;

-- 3. Immutable billing ledger
CREATE TABLE IF NOT EXISTS public.semester_billing_ledger (
    id                   TEXT PRIMARY KEY,
    tenant_id            TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    semester_code        TEXT NOT NULL,
    student_id           TEXT NOT NULL,
    roll_number_snapshot TEXT NOT NULL,
    first_slot_id        TEXT NOT NULL,
    billable_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    unit_price_paise     INTEGER NOT NULL DEFAULT 10000 CHECK (unit_price_paise >= 0),
    gst_rate_bps         INTEGER NOT NULL DEFAULT 1800 CHECK (gst_rate_bps >= 0 AND gst_rate_bps <= 10000),
    CONSTRAINT uq_billing_tenant_sem_student UNIQUE (tenant_id, semester_code, student_id)
);

CREATE OR REPLACE FUNCTION public.prevent_billing_ledger_mutation()
RETURNS TRIGGER LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'semester_billing_ledger is append-only; % is prohibited', TG_OP;
END;
$$;

DROP TRIGGER IF EXISTS trg_billing_ledger_no_update ON public.semester_billing_ledger;
CREATE TRIGGER trg_billing_ledger_no_update
    BEFORE UPDATE ON public.semester_billing_ledger
    FOR EACH ROW EXECUTE FUNCTION public.prevent_billing_ledger_mutation();

DROP TRIGGER IF EXISTS trg_billing_ledger_no_delete ON public.semester_billing_ledger;
CREATE TRIGGER trg_billing_ledger_no_delete
    BEFORE DELETE ON public.semester_billing_ledger
    FOR EACH ROW EXECUTE FUNCTION public.prevent_billing_ledger_mutation();

-- 4. faculty_users -> surrogate id PK, tenant_id, migrate in-college SUPER_ADMIN -> ADMIN
ALTER TABLE public.faculty_users ADD COLUMN IF NOT EXISTS id TEXT;
ALTER TABLE public.faculty_users ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
ALTER TABLE public.faculty_users ADD COLUMN IF NOT EXISTS can_publish_transcripts BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.faculty_users ADD COLUMN IF NOT EXISTS designation TEXT NOT NULL DEFAULT 'Assistant Professor';
ALTER TABLE public.faculty_users ADD COLUMN IF NOT EXISTS profile_pic_b64 TEXT NOT NULL DEFAULT '';
UPDATE public.faculty_users SET id = 'fac-' || md5(LOWER(email)) WHERE id IS NULL OR id = '';
ALTER TABLE public.faculty_users DROP CONSTRAINT IF EXISTS faculty_users_role_check;
UPDATE public.faculty_users SET role = 'EXAM_DEPT', can_publish_transcripts = TRUE WHERE UPPER(role) = 'DEAN';
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint WHERE conname = 'chk_faculty_role_tenant'
    ) THEN
        UPDATE public.faculty_users SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL;
        UPDATE public.faculty_users SET role = 'ADMIN' WHERE UPPER(role) = 'SUPER_ADMIN' AND tenant_id IS NOT NULL;
    END IF;
END $$;
ALTER TABLE public.faculty_users ALTER COLUMN id SET NOT NULL;

ALTER TABLE public.faculty_users DROP CONSTRAINT IF EXISTS faculty_users_pkey;
ALTER TABLE public.faculty_users ADD CONSTRAINT faculty_users_pkey PRIMARY KEY (id);
ALTER TABLE public.faculty_users ADD CONSTRAINT faculty_users_role_check
    CHECK (role IN ('SUPER_ADMIN', 'ADMIN', 'EXAM_DEPT', 'FACULTY', 'INVIGILATOR'));
ALTER TABLE public.faculty_users DROP CONSTRAINT IF EXISTS chk_faculty_role_tenant;
ALTER TABLE public.faculty_users ADD CONSTRAINT chk_faculty_role_tenant CHECK (
    (role = 'SUPER_ADMIN' AND tenant_id IS NULL)
    OR (role IN ('ADMIN', 'EXAM_DEPT', 'FACULTY', 'INVIGILATOR') AND tenant_id IS NOT NULL)
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_faculty_tenant_email
    ON public.faculty_users(tenant_id, LOWER(email)) WHERE tenant_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_faculty_platform_email
    ON public.faculty_users(LOWER(email)) WHERE tenant_id IS NULL;
CREATE INDEX IF NOT EXISTS idx_faculty_tenant_role ON public.faculty_users(tenant_id, role);

-- 5. Add tenant_id + soft-archive/billing columns to domain tables
ALTER TABLE public.academic_subjects ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
UPDATE public.academic_subjects SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL;
ALTER TABLE public.academic_subjects ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE public.academic_subjects DROP CONSTRAINT IF EXISTS academic_subjects_subject_code_key;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_subject_tenant_code') THEN
        ALTER TABLE public.academic_subjects ADD CONSTRAINT uq_subject_tenant_code UNIQUE (tenant_id, subject_code);
    END IF;
END$$;

ALTER TABLE public.academic_students ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
ALTER TABLE public.academic_students ADD COLUMN IF NOT EXISTS is_active BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE public.academic_students ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ;
ALTER TABLE public.academic_students ADD COLUMN IF NOT EXISTS last_login_ip TEXT NOT NULL DEFAULT '';
ALTER TABLE public.academic_students ADD COLUMN IF NOT EXISTS login_count INTEGER NOT NULL DEFAULT 0;
UPDATE public.academic_students SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL;
ALTER TABLE public.academic_students ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE public.academic_students DROP CONSTRAINT IF EXISTS academic_students_roll_number_key;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_student_tenant_roll') THEN
        ALTER TABLE public.academic_students ADD CONSTRAINT uq_student_tenant_roll UNIQUE (tenant_id, roll_number);
    END IF;
END$$;
CREATE UNIQUE INDEX IF NOT EXISTS uq_student_tenant_email
    ON public.academic_students(tenant_id, LOWER(email)) WHERE email <> '';
-- Remove plaintext student passwords column
ALTER TABLE public.academic_students DROP COLUMN IF EXISTS password_plain;

ALTER TABLE public.exam_slots ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
ALTER TABLE public.exam_slots ADD COLUMN IF NOT EXISTS semester_code TEXT NOT NULL DEFAULT '2026-ODD';
ALTER TABLE public.exam_slots ADD COLUMN IF NOT EXISTS is_test BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.exam_slots ADD COLUMN IF NOT EXISTS is_archived BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.exam_slots ADD COLUMN IF NOT EXISTS archived_at TIMESTAMPTZ;
UPDATE public.exam_slots SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL;
ALTER TABLE public.exam_slots ALTER COLUMN tenant_id SET NOT NULL;
ALTER TABLE public.exam_slots DROP CONSTRAINT IF EXISTS exam_slots_exam_lab_id_key;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'uq_exam_slots_tenant_lab') THEN
        ALTER TABLE public.exam_slots ADD CONSTRAINT uq_exam_slots_tenant_lab UNIQUE (tenant_id, exam_lab_id);
    END IF;
END$$;

ALTER TABLE public.question_sets ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
UPDATE public.question_sets qs SET tenant_id = s.tenant_id FROM public.exam_slots s WHERE qs.slot_id = s.id AND qs.tenant_id IS NULL;
UPDATE public.question_sets SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL;
ALTER TABLE public.question_sets ALTER COLUMN tenant_id SET NOT NULL;

ALTER TABLE public.candidates ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
ALTER TABLE public.candidates ADD COLUMN IF NOT EXISTS student_id TEXT REFERENCES public.academic_students(id) ON DELETE SET NULL;
UPDATE public.candidates c SET tenant_id = s.tenant_id FROM public.exam_slots s WHERE c.slot_id = s.id AND c.tenant_id IS NULL;
UPDATE public.candidates SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL;
UPDATE public.candidates c SET student_id = st.id
FROM public.academic_students st
WHERE st.tenant_id = c.tenant_id AND UPPER(st.roll_number) = UPPER(c.roll_number) AND c.student_id IS NULL;
ALTER TABLE public.candidates ALTER COLUMN tenant_id SET NOT NULL;

ALTER TABLE public.code_drafts ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
UPDATE public.code_drafts d SET tenant_id = s.tenant_id FROM public.exam_slots s WHERE d.slot_id = s.id AND d.tenant_id IS NULL;
UPDATE public.code_drafts SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL;
ALTER TABLE public.code_drafts ALTER COLUMN tenant_id SET NOT NULL;

ALTER TABLE public.code_snapshots ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
UPDATE public.code_snapshots cs SET tenant_id = s.tenant_id FROM public.exam_slots s WHERE cs.slot_id = s.id AND cs.tenant_id IS NULL;
UPDATE public.code_snapshots SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL;
ALTER TABLE public.code_snapshots ALTER COLUMN tenant_id SET NOT NULL;

ALTER TABLE public.security_telemetry ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
UPDATE public.security_telemetry st SET tenant_id = s.tenant_id FROM public.exam_slots s WHERE st.slot_id = s.id AND st.tenant_id IS NULL;
UPDATE public.security_telemetry SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL;
ALTER TABLE public.security_telemetry ALTER COLUMN tenant_id SET NOT NULL;

ALTER TABLE public.final_submissions ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
UPDATE public.final_submissions fs SET tenant_id = s.tenant_id FROM public.exam_slots s WHERE fs.slot_id = s.id AND fs.tenant_id IS NULL;
UPDATE public.final_submissions SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL;
ALTER TABLE public.final_submissions ALTER COLUMN tenant_id SET NOT NULL;

ALTER TABLE public.broadcast_messages ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
UPDATE public.broadcast_messages bm SET tenant_id = s.tenant_id FROM public.exam_slots s WHERE bm.slot_id = s.id AND bm.tenant_id IS NULL;
UPDATE public.broadcast_messages SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL;
ALTER TABLE public.broadcast_messages ALTER COLUMN tenant_id SET NOT NULL;

ALTER TABLE public.audit_log ADD COLUMN IF NOT EXISTS tenant_id TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT;
ALTER TABLE public.audit_log ADD COLUMN IF NOT EXISTS support_view_tenant_id TEXT;
ALTER TABLE public.audit_log ADD COLUMN IF NOT EXISTS impersonating_tenant_id TEXT;
UPDATE public.audit_log a SET tenant_id = s.tenant_id FROM public.exam_slots s WHERE a.slot_id = s.id AND a.tenant_id IS NULL;
UPDATE public.audit_log SET tenant_id = 'tenant-default' WHERE tenant_id IS NULL AND actor_role <> 'SUPER_ADMIN';

-- 6. Tenant-leading composite indexes
CREATE INDEX IF NOT EXISTS idx_academic_students_tenant_year ON public.academic_students(tenant_id, year);
CREATE INDEX IF NOT EXISTS idx_academic_students_tenant_roll ON public.academic_students(tenant_id, roll_number);
CREATE INDEX IF NOT EXISTS idx_academic_students_tenant_active ON public.academic_students(tenant_id, is_active);
CREATE INDEX IF NOT EXISTS idx_exam_slots_tenant_status ON public.exam_slots(tenant_id, status);
CREATE INDEX IF NOT EXISTS idx_exam_slots_tenant_faculty ON public.exam_slots(tenant_id, faculty_email);
CREATE INDEX IF NOT EXISTS idx_exam_slots_tenant_archived ON public.exam_slots(tenant_id, is_archived);
CREATE INDEX IF NOT EXISTS idx_candidates_tenant_slot ON public.candidates(tenant_id, slot_id);
CREATE INDEX IF NOT EXISTS idx_candidates_tenant_roll ON public.candidates(tenant_id, roll_number);
CREATE INDEX IF NOT EXISTS idx_billing_tenant_sem ON public.semester_billing_ledger(tenant_id, semester_code);
CREATE INDEX IF NOT EXISTS idx_audit_tenant_time ON public.audit_log(tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_support_view ON public.audit_log(support_view_tenant_id, created_at DESC);

-- 6b. Ensure legacy columns referenced by views exist on older single-tenant DBs
ALTER TABLE public.exam_slots ADD COLUMN IF NOT EXISTS auto_lock BOOLEAN NOT NULL DEFAULT TRUE;
ALTER TABLE public.exam_slots ADD COLUMN IF NOT EXISTS max_violations INTEGER NOT NULL DEFAULT 5;
ALTER TABLE public.exam_slots ADD COLUMN IF NOT EXISTS audio_proctoring BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE public.candidates ADD COLUMN IF NOT EXISTS first_snapshot_b64 TEXT;
ALTER TABLE public.candidates ADD COLUMN IF NOT EXISTS latest_snapshot_b64 TEXT;
ALTER TABLE public.candidates ADD COLUMN IF NOT EXISTS first_snapshot_at TIMESTAMPTZ;
ALTER TABLE public.candidates ADD COLUMN IF NOT EXISTS latest_snapshot_at TIMESTAMPTZ;

-- 7. Views
DROP VIEW IF EXISTS public.v_candidate_summary;
DROP VIEW IF EXISTS public.v_slot_overview;

CREATE OR REPLACE VIEW public.v_slot_overview WITH (security_invoker = true) AS
SELECT s.*,
       COALESCE(c.total, 0)      AS total_candidates,
       COALESCE(c.active, 0)     AS active_candidates,
       COALESCE(c.submitted, 0)  AS submitted_candidates,
       COALESCE(c.locked, 0)     AS locked_candidates,
       COALESCE(t.violations, 0) AS total_violations
FROM public.exam_slots s
LEFT JOIN (
    SELECT slot_id,
           COUNT(*) AS total,
           COUNT(*) FILTER (WHERE status = 'ACTIVE') AS active,
           COUNT(*) FILTER (WHERE status = 'SUBMITTED') AS submitted,
           COUNT(*) FILTER (WHERE is_locked) AS locked
    FROM public.candidates GROUP BY slot_id
) c ON c.slot_id = s.id
LEFT JOIN (
    SELECT slot_id, COUNT(*) AS violations
    FROM public.security_telemetry WHERE severity != 'INFO' OR points > 0 GROUP BY slot_id
) t ON t.slot_id = s.id;

CREATE OR REPLACE VIEW public.v_candidate_summary WITH (security_invoker = true) AS
SELECT c.id, c.tenant_id, c.slot_id, c.student_id, c.roll_number, c.full_name, c.assigned_set, c.status,
       c.is_locked, c.lock_reason, c.is_paused, c.pause_started_at, c.paused_total_secs,
       c.extra_mins, c.start_time, c.end_time, c.login_count, c.last_ip, c.mac_address, c.last_user_agent,
       c.last_seen_at, c.agent_last_seen_at, c.agent_info, c.violation_points,
       c.strike_reset_at, c.mcq_responses, c.keystrokes,
       (c.first_snapshot_b64 <> '')  AS has_first_snapshot,
       (c.latest_snapshot_b64 <> '') AS has_latest_snapshot,
       c.first_snapshot_at, c.latest_snapshot_at,
       c.transcript_published, c.transcript_published_at, c.transcript_published_by,
       c.created_at, c.updated_at,
       COALESCE(d.files, 0)        AS total_draft_files,
       COALESCE(d.chars, 0)        AS total_draft_chars,
       COALESCE(t.violations, 0)   AS total_violations,
       COALESCE(t.critical, 0)     AS critical_violations,
       t.last_event_at,
       (fs.id IS NOT NULL)         AS has_submitted,
       fs.submitted_at             AS submission_time,
       fs.status                   AS submission_status,
       fs.submit_mode              AS submit_mode,
       fs.score                    AS score,
       fs.max_score                AS max_score,
       fs.faculty_marks            AS faculty_marks,
       fs.faculty_remarks          AS faculty_remarks,
       fs.graded_at                AS graded_at,
       fs.graded_by                AS graded_by
FROM public.candidates c
LEFT JOIN (
    SELECT slot_id, roll_number, COUNT(*) AS files, SUM(LENGTH(file_content)) AS chars
    FROM public.code_drafts WHERE NOT is_directory GROUP BY slot_id, roll_number
) d ON d.slot_id = c.slot_id AND d.roll_number = c.roll_number
LEFT JOIN (
    SELECT slot_id, roll_number,
           COUNT(*) FILTER (WHERE severity != 'INFO' OR points > 0) AS violations,
           COUNT(*) FILTER (WHERE severity = 'CRITICAL') AS critical,
           MAX(timestamp) AS last_event_at
    FROM public.security_telemetry GROUP BY slot_id, roll_number
) t ON t.slot_id = c.slot_id AND t.roll_number = c.roll_number
LEFT JOIN public.final_submissions fs ON fs.slot_id = c.slot_id AND fs.roll_number = c.roll_number;

-- 8. RLS lockdown (service_role bypasses RLS; backend enforces tenant_id!)
ALTER TABLE public.tenants                 ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tenant_settings         ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.semester_billing_ledger ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON public.tenants, public.tenant_settings, public.semester_billing_ledger FROM anon, authenticated;
GRANT ALL ON public.tenants, public.tenant_settings, public.semester_billing_ledger TO service_role;

COMMIT;

NOTIFY pgrst, 'reload schema';
