-- =============================================================================
-- EXAMPROCTOR — CONSOLIDATED SUPABASE / POSTGRESQL 17 MULTI-TENANT SCHEMA
-- =============================================================================
-- Single authoritative schema for fresh installations (0 separate migrations
-- needed, 0 seed rows, non-destructive — no DROP wipe statements).
-- For upgrading older existing databases, see `migrations/001`–`005`.
--
-- IMPORTANT SECURITY NOTE ON RLS & `supabase_admin`:
--   The FastAPI backend connects ONLY with the `service_role` key, which
--   BYPASSES PostgreSQL Row Level Security (RLS). Every table has RLS enabled
--   with NO public/anon policies to block direct client access, AND the
--   backend enforces `tenant_id` filtering on every repository query.
--   `ALTER DEFAULT PRIVILEGES FOR ROLE postgres ...` below covers objects
--   created by role `postgres` only — objects created by `supabase_admin`
--   (e.g., Supabase Dashboard) still require explicit `ENABLE ROW LEVEL
--   SECURITY` and `REVOKE ... FROM PUBLIC, anon, authenticated` in every
--   future migration.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- -----------------------------------------------------------------------------
-- Tenants (one row per college / institution)
-- -----------------------------------------------------------------------------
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
    -- Institutional Onboarding & Reference Profile (no personal gov IDs)
    legal_name                  TEXT NOT NULL DEFAULT '',
    institution_type            TEXT NOT NULL DEFAULT '' CHECK (institution_type IN ('', 'UNIVERSITY', 'AUTONOMOUS_COLLEGE', 'AFFILIATED_COLLEGE', 'INSTITUTE', 'COACHING', 'OTHER')),
    affiliation_body            TEXT NOT NULL DEFAULT '',
    affiliation_code            TEXT NOT NULL DEFAULT '',
    website_url                 TEXT NOT NULL DEFAULT '',
    address_line1               TEXT NOT NULL DEFAULT '',
    address_line2               TEXT NOT NULL DEFAULT '',
    city                        TEXT NOT NULL DEFAULT '',
    district                    TEXT NOT NULL DEFAULT '',
    state                       TEXT NOT NULL DEFAULT '',
    state_code                  TEXT NOT NULL DEFAULT '',
    postal_code                 TEXT NOT NULL DEFAULT '',
    country                     TEXT NOT NULL DEFAULT 'India',
    primary_contact_name        TEXT NOT NULL DEFAULT '',
    primary_contact_designation TEXT NOT NULL DEFAULT '',
    primary_contact_email       TEXT NOT NULL DEFAULT '',
    primary_contact_phone       TEXT NOT NULL DEFAULT '',
    tech_contact_name           TEXT NOT NULL DEFAULT '',
    tech_contact_email          TEXT NOT NULL DEFAULT '',
    tech_contact_phone          TEXT NOT NULL DEFAULT '',
    billing_contact_name        TEXT NOT NULL DEFAULT '',
    billing_contact_email       TEXT NOT NULL DEFAULT '',
    billing_contact_phone       TEXT NOT NULL DEFAULT '',
    billing_same_as_address     BOOLEAN NOT NULL DEFAULT TRUE,
    billing_address             TEXT NOT NULL DEFAULT '',
    gstin                       TEXT NOT NULL DEFAULT '',
    pan                         TEXT NOT NULL DEFAULT '',
    tan                         TEXT NOT NULL DEFAULT '',
    mou_reference               TEXT NOT NULL DEFAULT '',
    contract_start_date         TEXT NOT NULL DEFAULT '' CONSTRAINT tenants_contract_start_date_fmt_check CHECK (contract_start_date = '' OR contract_start_date ~ '^\d{4}-\d{2}-\d{2}$'),
    contract_end_date           TEXT NOT NULL DEFAULT '' CONSTRAINT tenants_contract_end_date_fmt_check CHECK (contract_end_date = '' OR contract_end_date ~ '^\d{4}-\d{2}-\d{2}$'),
    auto_expire_to_read_only    BOOLEAN NOT NULL DEFAULT FALSE,
    onboarding_status           TEXT NOT NULL DEFAULT 'LIVE' CHECK (onboarding_status IN ('PENDING_REVIEW', 'APPROVED', 'LIVE', 'SUSPENDED', 'CHURNED')),
    approved_by                 TEXT NOT NULL DEFAULT '',
    approved_at                 TIMESTAMPTZ,
    internal_notes              TEXT NOT NULL DEFAULT '',
    max_students                INTEGER CHECK (max_students IS NULL OR max_students >= 0),
    max_faculty                 INTEGER CHECK (max_faculty IS NULL OR max_faculty >= 0),
    max_concurrent_candidates   INTEGER CHECK (max_concurrent_candidates IS NULL OR max_concurrent_candidates >= 0),
    max_storage_mb              INTEGER CHECK (max_storage_mb IS NULL OR max_storage_mb >= 0),
    entitlements                JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at           TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_tenants_status ON public.tenants(status);
CREATE INDEX IF NOT EXISTS idx_tenants_onboarding_status ON public.tenants(onboarding_status);
CREATE INDEX IF NOT EXISTS idx_tenants_gstin ON public.tenants(gstin) WHERE gstin <> '';
CREATE INDEX IF NOT EXISTS idx_tenants_contract_end ON public.tenants(contract_end_date) WHERE contract_end_date <> '';

-- -----------------------------------------------------------------------------
-- Per-tenant settings (college-editable academic config & faculty avatars)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.tenant_settings (
    tenant_id   TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    key         TEXT NOT NULL,
    value       TEXT NOT NULL DEFAULT '',
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (tenant_id, key)
);

-- -----------------------------------------------------------------------------
-- Faculty & platform staff accounts (surrogate PK for multi-college emails)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.faculty_users (
    id                      TEXT PRIMARY KEY,
    tenant_id               TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT,
    email                   TEXT NOT NULL,
    password_hash           TEXT NOT NULL,
    full_name               TEXT NOT NULL,
    designation             TEXT NOT NULL DEFAULT 'Assistant Professor',
    department              TEXT NOT NULL DEFAULT 'Computer Science & AI',
    role                    TEXT NOT NULL DEFAULT 'FACULTY' CHECK (role IN ('SUPER_ADMIN', 'ADMIN', 'EXAM_DEPT', 'FACULTY', 'INVIGILATOR')),
    can_publish_transcripts BOOLEAN NOT NULL DEFAULT FALSE,
    profile_pic_b64         TEXT NOT NULL DEFAULT '',
    is_active               BOOLEAN NOT NULL DEFAULT TRUE,
    token_version           INTEGER NOT NULL DEFAULT 1,
    created_by              TEXT,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    last_login_at           TIMESTAMPTZ,
    password_changed_at     TIMESTAMPTZ,
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT chk_faculty_role_tenant CHECK (
        (role = 'SUPER_ADMIN' AND tenant_id IS NULL)
        OR (role IN ('ADMIN', 'EXAM_DEPT', 'FACULTY', 'INVIGILATOR') AND tenant_id IS NOT NULL)
    )
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_faculty_tenant_email
    ON public.faculty_users(tenant_id, LOWER(email)) WHERE tenant_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS uq_faculty_platform_email
    ON public.faculty_users(LOWER(email)) WHERE tenant_id IS NULL;
CREATE INDEX IF NOT EXISTS idx_faculty_tenant_role ON public.faculty_users(tenant_id, role);

-- -----------------------------------------------------------------------------
-- Academic registry
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.academic_subjects (
    id            TEXT PRIMARY KEY,
    tenant_id     TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    subject_code  TEXT NOT NULL,
    subject_name  TEXT NOT NULL,
    department    TEXT NOT NULL DEFAULT 'Computer Science & AI',
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_subject_tenant_code UNIQUE (tenant_id, subject_code)
);

CREATE TABLE IF NOT EXISTS public.academic_students (
    id                  TEXT PRIMARY KEY,
    tenant_id           TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    roll_number         TEXT NOT NULL,
    full_name           TEXT NOT NULL,
    year                TEXT NOT NULL,
    department          TEXT NOT NULL DEFAULT 'Computer Science & AI',
    section             TEXT NOT NULL DEFAULT '',
    email               TEXT NOT NULL DEFAULT '',
    password_hash       TEXT NOT NULL,
    profile_pic_b64     TEXT NOT NULL DEFAULT '',
    is_active           BOOLEAN NOT NULL DEFAULT TRUE,
    is_anonymized       BOOLEAN NOT NULL DEFAULT FALSE,
    anonymized_at       TIMESTAMPTZ,
    archived_at         TIMESTAMPTZ,
    last_login_at       TIMESTAMPTZ,
    last_login_ip       TEXT NOT NULL DEFAULT '',
    login_count         INTEGER NOT NULL DEFAULT 0,
    password_changed_at TIMESTAMPTZ,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_student_tenant_roll UNIQUE (tenant_id, roll_number)
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_student_tenant_email
    ON public.academic_students(tenant_id, LOWER(email)) WHERE email <> '';
CREATE INDEX IF NOT EXISTS idx_academic_students_tenant_year ON public.academic_students(tenant_id, year);
CREATE INDEX IF NOT EXISTS idx_academic_students_tenant_email ON public.academic_students(tenant_id, email);
CREATE INDEX IF NOT EXISTS idx_academic_students_tenant_active ON public.academic_students(tenant_id, is_active);

-- -----------------------------------------------------------------------------
-- Exam slots
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.exam_slots (
    id                       TEXT PRIMARY KEY,
    tenant_id                TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    exam_lab_id              TEXT NOT NULL,
    exam_title               TEXT NOT NULL,
    semester_code            TEXT NOT NULL DEFAULT '2026-ODD',
    is_test                  BOOLEAN NOT NULL DEFAULT FALSE,
    is_archived              BOOLEAN NOT NULL DEFAULT FALSE,
    archived_at              TIMESTAMPTZ,
    subject_id               TEXT NOT NULL DEFAULT '',
    subject_code             TEXT NOT NULL DEFAULT '',
    subject_name             TEXT NOT NULL DEFAULT '',
    faculty_in_charge        TEXT NOT NULL DEFAULT '',
    faculty_email            TEXT NOT NULL DEFAULT '',
    created_by               TEXT NOT NULL DEFAULT '',
    target_year              TEXT NOT NULL DEFAULT '',
    department               TEXT NOT NULL DEFAULT 'Computer Science & AI',
    room                     TEXT NOT NULL DEFAULT '',
    instructions             TEXT NOT NULL DEFAULT '',
    entry_password           TEXT NOT NULL,
    viva_password            TEXT NOT NULL,
    viva_end_password        TEXT NOT NULL DEFAULT '',
    finish_password          TEXT NOT NULL,
    duration_mins            INTEGER NOT NULL DEFAULT 180 CHECK (duration_mins BETWEEN 5 AND 1440),
    num_sets                 INTEGER NOT NULL DEFAULT 4 CHECK (num_sets BETWEEN 1 AND 8),
    allowed_languages        JSONB NOT NULL DEFAULT '[]'::jsonb,
    sql_dialect              TEXT NOT NULL DEFAULT 'mysql' CHECK (sql_dialect IN ('mysql', 'postgresql', 'sqlite')),
    require_agent            BOOLEAN NOT NULL DEFAULT TRUE,
    block_vm                 BOOLEAN NOT NULL DEFAULT TRUE,
    auto_lock                BOOLEAN NOT NULL DEFAULT TRUE,
    max_violations           INTEGER NOT NULL DEFAULT 10 CHECK (max_violations BETWEEN 1 AND 1000),
    enable_camera_proctoring BOOLEAN NOT NULL DEFAULT FALSE,
    audio_proctoring         BOOLEAN NOT NULL DEFAULT FALSE,
    allow_file_create        BOOLEAN NOT NULL DEFAULT TRUE,
    allow_code_completion    BOOLEAN NOT NULL DEFAULT TRUE,
    assigned_invigilators    JSONB NOT NULL DEFAULT '[]'::jsonb,
    late_entry_mins          INTEGER NOT NULL DEFAULT 0 CHECK (late_entry_mins >= 0),
    scheduled_start          TIMESTAMPTZ,
    exam_type                TEXT NOT NULL DEFAULT 'LAB' CHECK (exam_type IN ('LAB', 'MCQ')),
    allow_viva_pause         BOOLEAN NOT NULL DEFAULT TRUE,
    shuffle_questions        BOOLEAN NOT NULL DEFAULT TRUE,
    shuffle_options          BOOLEAN NOT NULL DEFAULT TRUE,
    negative_marking         BOOLEAN NOT NULL DEFAULT FALSE,
    negative_factor          NUMERIC NOT NULL DEFAULT 0.25,
    status                   TEXT NOT NULL DEFAULT 'DRAFT' CHECK (status IN ('DRAFT', 'LAUNCHED', 'COMPLETED')),
    marks_published          BOOLEAN NOT NULL DEFAULT FALSE,
    marks_published_at       TIMESTAMPTZ,
    marks_published_by       TEXT NOT NULL DEFAULT '',
    results_published        BOOLEAN NOT NULL DEFAULT FALSE,
    results_published_at     TIMESTAMPTZ,
    results_published_by     TEXT NOT NULL DEFAULT '',
    results_publish_mode     TEXT NOT NULL DEFAULT 'NONE',
    created_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    launched_at              TIMESTAMPTZ,
    completed_at             TIMESTAMPTZ,
    updated_at               TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_exam_slots_tenant_lab UNIQUE (tenant_id, exam_lab_id)
);
CREATE INDEX IF NOT EXISTS idx_exam_slots_tenant_status ON public.exam_slots(tenant_id, status);
CREATE INDEX IF NOT EXISTS idx_exam_slots_tenant_faculty_status ON public.exam_slots(tenant_id, faculty_email, status);
CREATE INDEX IF NOT EXISTS idx_exam_slots_tenant_archived ON public.exam_slots(tenant_id, is_archived);

-- -----------------------------------------------------------------------------
-- Question paper sets (one row per slot x set)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.question_sets (
    id           TEXT PRIMARY KEY,
    tenant_id    TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    slot_id      TEXT NOT NULL REFERENCES public.exam_slots(id) ON DELETE CASCADE,
    set_code     TEXT NOT NULL,
    title        TEXT NOT NULL DEFAULT '',
    description  TEXT NOT NULL DEFAULT '',
    files        JSONB NOT NULL DEFAULT '[]'::jsonb,
    test_cases   JSONB NOT NULL DEFAULT '[]'::jsonb,
    questions    JSONB NOT NULL DEFAULT '[]'::jsonb,
    total_marks  NUMERIC NOT NULL DEFAULT 0,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_question_set UNIQUE (slot_id, set_code)
);
CREATE INDEX IF NOT EXISTS idx_question_sets_tenant_slot ON public.question_sets(tenant_id, slot_id);

-- -----------------------------------------------------------------------------
-- Candidates (a student's enrolment in one slot)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.candidates (
    id                      TEXT PRIMARY KEY,
    tenant_id               TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    slot_id                 TEXT NOT NULL REFERENCES public.exam_slots(id) ON DELETE CASCADE,
    student_id              TEXT REFERENCES public.academic_students(id) ON DELETE SET NULL,
    roll_number             TEXT NOT NULL,
    full_name               TEXT NOT NULL,
    password_hash           TEXT NOT NULL,
    assigned_set            TEXT NOT NULL DEFAULT 'SET_A',
    status                  TEXT NOT NULL DEFAULT 'REGISTERED' CHECK (status IN ('REGISTERED', 'ACTIVE', 'SUBMITTED')),
    is_locked               BOOLEAN NOT NULL DEFAULT FALSE,
    lock_reason             TEXT NOT NULL DEFAULT '',
    is_paused               BOOLEAN NOT NULL DEFAULT FALSE,
    pause_started_at        TIMESTAMPTZ,
    paused_total_secs       INTEGER NOT NULL DEFAULT 0,
    extra_mins              INTEGER NOT NULL DEFAULT 0,
    start_time              TIMESTAMPTZ,
    end_time                TIMESTAMPTZ,
    active_session_id       TEXT NOT NULL DEFAULT '',
    login_count             INTEGER NOT NULL DEFAULT 0,
    last_ip                 TEXT NOT NULL DEFAULT '',
    mac_address             TEXT NOT NULL DEFAULT '',
    last_user_agent         TEXT NOT NULL DEFAULT '',
    client_fingerprint      TEXT NOT NULL DEFAULT '',
    last_seen_at            TIMESTAMPTZ,
    agent_last_seen_at      TIMESTAMPTZ,
    agent_info              JSONB NOT NULL DEFAULT '{}'::jsonb,
    violation_points        INTEGER NOT NULL DEFAULT 0,
    strike_reset_at         TIMESTAMPTZ,
    mcq_responses           JSONB NOT NULL DEFAULT '{}'::jsonb,
    keystrokes              INTEGER NOT NULL DEFAULT 0,
    first_snapshot_b64      TEXT NOT NULL DEFAULT '',
    latest_snapshot_b64     TEXT NOT NULL DEFAULT '',
    first_snapshot_at       TIMESTAMPTZ,
    latest_snapshot_at      TIMESTAMPTZ,
    transcript_published    BOOLEAN NOT NULL DEFAULT FALSE,
    transcript_published_at TIMESTAMPTZ,
    transcript_published_by TEXT NOT NULL DEFAULT '',
    workspace_initialized   BOOLEAN NOT NULL DEFAULT FALSE,
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_candidate_slot_roll UNIQUE (slot_id, roll_number)
);
CREATE INDEX IF NOT EXISTS idx_candidates_tenant_roll ON public.candidates(tenant_id, roll_number);
CREATE INDEX IF NOT EXISTS idx_candidates_tenant_status ON public.candidates(tenant_id, status);
CREATE INDEX IF NOT EXISTS idx_candidates_tenant_slot_roll ON public.candidates(tenant_id, slot_id, roll_number);
CREATE INDEX IF NOT EXISTS idx_candidates_tenant_slot_status ON public.candidates(tenant_id, slot_id, status);
CREATE INDEX IF NOT EXISTS idx_candidates_student_id ON public.candidates(student_id);

-- -----------------------------------------------------------------------------
-- Immutable Semester Billing Ledger (NO cascade delete; UPDATE/DELETE blocked)
-- -----------------------------------------------------------------------------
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
CREATE INDEX IF NOT EXISTS idx_billing_billable_at ON public.semester_billing_ledger(billable_at DESC);

-- -----------------------------------------------------------------------------
-- Live workspace drafts & periodic snapshots
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.code_drafts (
    id            TEXT PRIMARY KEY,
    tenant_id     TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    slot_id       TEXT NOT NULL,
    roll_number   TEXT NOT NULL,
    file_path     TEXT NOT NULL,
    file_content  TEXT NOT NULL DEFAULT '',
    is_directory  BOOLEAN NOT NULL DEFAULT FALSE,
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_draft UNIQUE (slot_id, roll_number, file_path),
    CONSTRAINT fk_draft_candidate FOREIGN KEY (slot_id, roll_number)
        REFERENCES public.candidates(slot_id, roll_number) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_code_drafts_tenant_owner ON public.code_drafts(tenant_id, slot_id, roll_number);

CREATE TABLE IF NOT EXISTS public.code_snapshots (
    id            TEXT PRIMARY KEY,
    tenant_id     TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    slot_id       TEXT NOT NULL,
    roll_number   TEXT NOT NULL,
    file_path     TEXT NOT NULL,
    file_content  TEXT NOT NULL DEFAULT '',
    size_chars    INTEGER NOT NULL DEFAULT 0,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_snapshot_candidate FOREIGN KEY (slot_id, roll_number)
        REFERENCES public.candidates(slot_id, roll_number) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_code_snapshots_tenant_owner ON public.code_snapshots(tenant_id, slot_id, roll_number, created_at);
CREATE INDEX IF NOT EXISTS idx_code_snapshots_slot ON public.code_snapshots(slot_id);
CREATE INDEX IF NOT EXISTS idx_code_snapshots_slot_roll ON public.code_snapshots(slot_id, roll_number);

-- -----------------------------------------------------------------------------
-- Security telemetry (append-only evidence)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.security_telemetry (
    id           TEXT PRIMARY KEY,
    tenant_id    TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    slot_id      TEXT NOT NULL,
    roll_number  TEXT NOT NULL,
    event_type   TEXT NOT NULL,
    severity     TEXT NOT NULL DEFAULT 'MEDIUM' CHECK (severity IN ('INFO', 'LOW', 'MEDIUM', 'HIGH', 'CRITICAL')),
    points       INTEGER NOT NULL DEFAULT 0,
    source       TEXT NOT NULL DEFAULT 'BROWSER',
    details      JSONB NOT NULL DEFAULT '{}'::jsonb,
    client_ip    TEXT NOT NULL DEFAULT '',
    timestamp    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT fk_telemetry_candidate FOREIGN KEY (slot_id, roll_number)
        REFERENCES public.candidates(slot_id, roll_number) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_telemetry_tenant_slot_time ON public.security_telemetry(tenant_id, slot_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_telemetry_tenant_owner ON public.security_telemetry(tenant_id, slot_id, roll_number);
CREATE INDEX IF NOT EXISTS idx_telemetry_tenant_time ON public.security_telemetry(tenant_id, timestamp DESC);
CREATE INDEX IF NOT EXISTS idx_telemetry_owner_time ON public.security_telemetry(slot_id, roll_number, timestamp DESC);

-- -----------------------------------------------------------------------------
-- Sealed final submissions
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.final_submissions (
    id              TEXT PRIMARY KEY,
    tenant_id       TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    slot_id         TEXT NOT NULL,
    roll_number     TEXT NOT NULL,
    exam_lab_id     TEXT NOT NULL DEFAULT '',
    student_name    TEXT NOT NULL,
    assigned_set    TEXT NOT NULL DEFAULT 'SET_A',
    total_files     INTEGER NOT NULL DEFAULT 0,
    layer1_preview  TEXT NOT NULL DEFAULT '',
    layer2_zip_b64  TEXT NOT NULL DEFAULT '',
    metadata_json   JSONB NOT NULL DEFAULT '{}'::jsonb,
    hmac_signature  TEXT NOT NULL,
    raw_container   TEXT NOT NULL,
    submit_mode     TEXT NOT NULL DEFAULT 'MANUAL' CHECK (submit_mode IN ('MANUAL', 'TIMEOUT', 'FORCED', 'SLOT_COMPLETED')),
    submitted_by    TEXT NOT NULL DEFAULT '',
    status          TEXT NOT NULL DEFAULT 'VERIFIED',
    evaluation      JSONB NOT NULL DEFAULT '{}'::jsonb,
    score           NUMERIC,
    max_score       NUMERIC,
    faculty_marks   NUMERIC,
    faculty_remarks TEXT NOT NULL DEFAULT '',
    graded_at       TIMESTAMPTZ,
    graded_by       TEXT NOT NULL DEFAULT '',
    submitted_at    TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_submission UNIQUE (slot_id, roll_number),
    CONSTRAINT fk_submission_candidate FOREIGN KEY (slot_id, roll_number)
        REFERENCES public.candidates(slot_id, roll_number) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS idx_submissions_tenant_slot_roll ON public.final_submissions(tenant_id, slot_id, roll_number);
CREATE INDEX IF NOT EXISTS idx_submissions_submitted_at ON public.final_submissions(submitted_at);

-- -----------------------------------------------------------------------------
-- Broadcast messages
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.broadcast_messages (
    id           TEXT PRIMARY KEY,
    tenant_id    TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    slot_id      TEXT NOT NULL REFERENCES public.exam_slots(id) ON DELETE CASCADE,
    roll_number  TEXT NOT NULL DEFAULT '',
    message      TEXT NOT NULL,
    sender       TEXT NOT NULL DEFAULT '',
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_broadcast_tenant_slot ON public.broadcast_messages(tenant_id, slot_id, created_at);
CREATE INDEX IF NOT EXISTS idx_broadcast_messages_slot ON public.broadcast_messages(slot_id);

-- -----------------------------------------------------------------------------
-- Audit log (nullable tenant_id for platform actions + Support View tracking)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.audit_log (
    id                      TEXT PRIMARY KEY,
    tenant_id               TEXT REFERENCES public.tenants(id) ON DELETE RESTRICT,
    support_view_tenant_id  TEXT,
    impersonating_tenant_id TEXT,
    actor                   TEXT NOT NULL DEFAULT '',
    actor_role              TEXT NOT NULL DEFAULT '',
    action                  TEXT NOT NULL,
    slot_id                 TEXT NOT NULL DEFAULT '',
    target                  TEXT NOT NULL DEFAULT '',
    details                 JSONB NOT NULL DEFAULT '{}'::jsonb,
    ip                      TEXT NOT NULL DEFAULT '',
    mac_address             TEXT NOT NULL DEFAULT '',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_audit_tenant_time ON public.audit_log(tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_support_view ON public.audit_log(support_view_tenant_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_slot ON public.audit_log(slot_id);

-- -----------------------------------------------------------------------------
-- Legacy global system_settings (kept read/migration-compatible)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS public.system_settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- Immutability triggers on semester_billing_ledger (PostgreSQL)
-- -----------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION public.prevent_billing_ledger_mutation()
RETURNS TRIGGER LANGUAGE plpgsql
SET search_path = public, pg_temp AS $$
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

-- -----------------------------------------------------------------------------
-- Aggregation views (security_invoker so caller RLS applies if non-service role)
-- -----------------------------------------------------------------------------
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

-- -----------------------------------------------------------------------------
-- Row Level Security: lock all tables from anon/authenticated
-- (Reminder: service_role bypasses RLS — application layer enforces tenant_id!)
-- -----------------------------------------------------------------------------
ALTER TABLE public.tenants                 ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tenant_settings         ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.faculty_users           ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.academic_subjects       ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.academic_students       ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.exam_slots              ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.question_sets           ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.candidates              ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.semester_billing_ledger ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.code_drafts             ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.code_snapshots          ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.security_telemetry      ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.final_submissions       ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.broadcast_messages      ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_log               ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.system_settings         ENABLE ROW LEVEL SECURITY;

-- =============================================================================
-- Migration 003: GST Invoices & FY-Scoped Invoice Sequence
-- =============================================================================
CREATE TABLE IF NOT EXISTS public.invoice_sequences (
    financial_year  TEXT PRIMARY KEY,
    last_number     INTEGER NOT NULL DEFAULT 0 CHECK (last_number >= 0),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS public.tenant_invoices (
    id                      TEXT PRIMARY KEY,
    tenant_id               TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    invoice_number          TEXT NOT NULL UNIQUE,
    financial_year          TEXT NOT NULL,
    semester_code           TEXT NOT NULL,
    status                  TEXT NOT NULL DEFAULT 'DRAFT'
                            CHECK (status IN ('DRAFT', 'ISSUED', 'PARTIALLY_PAID', 'PAID', 'VOID')),
    seller_legal_name       TEXT NOT NULL DEFAULT '',
    seller_gstin            TEXT NOT NULL DEFAULT '',
    seller_state_code       TEXT NOT NULL DEFAULT '',
    seller_address          TEXT NOT NULL DEFAULT '',
    sac_code                TEXT NOT NULL DEFAULT '998315',
    reverse_charge          BOOLEAN NOT NULL DEFAULT FALSE,
    amount_in_words         TEXT NOT NULL DEFAULT '',
    authorized_signatory    TEXT NOT NULL DEFAULT '',
    credit_note_ref         TEXT NOT NULL DEFAULT '',
    seller_bank_account_name TEXT NOT NULL DEFAULT '',
    seller_bank_name        TEXT NOT NULL DEFAULT '',
    seller_bank_account_no  TEXT NOT NULL DEFAULT '',
    seller_bank_ifsc        TEXT NOT NULL DEFAULT '',
    seller_bank_branch      TEXT NOT NULL DEFAULT '',
    seller_bank_upi         TEXT NOT NULL DEFAULT '',
    buyer_legal_name        TEXT NOT NULL DEFAULT '',
    buyer_gstin             TEXT NOT NULL DEFAULT '',
    buyer_state_code        TEXT NOT NULL DEFAULT '',
    buyer_billing_address   TEXT NOT NULL DEFAULT '',
    billable_students       INTEGER NOT NULL DEFAULT 0 CHECK (billable_students >= 0),
    unit_price_paise        INTEGER NOT NULL DEFAULT 0 CHECK (unit_price_paise >= 0),
    gst_rate_bps            INTEGER NOT NULL DEFAULT 1800
                            CONSTRAINT tenant_invoices_gst_rate_bps_check
                            CHECK (gst_rate_bps >= 0 AND gst_rate_bps <= 10000),
    base_amount_paise       INTEGER NOT NULL DEFAULT 0 CHECK (base_amount_paise >= 0),
    cgst_paise              INTEGER NOT NULL DEFAULT 0 CHECK (cgst_paise >= 0),
    sgst_paise              INTEGER NOT NULL DEFAULT 0 CHECK (sgst_paise >= 0),
    igst_paise              INTEGER NOT NULL DEFAULT 0 CHECK (igst_paise >= 0),
    gst_amount_paise        INTEGER NOT NULL DEFAULT 0 CHECK (gst_amount_paise >= 0),
    total_amount_paise      INTEGER NOT NULL DEFAULT 0 CHECK (total_amount_paise >= 0),
    amount_paid_paise       INTEGER NOT NULL DEFAULT 0 CHECK (amount_paid_paise >= 0),
    tds_deducted_paise      INTEGER NOT NULL DEFAULT 0 CHECK (tds_deducted_paise >= 0),
    issued_at               TIMESTAMPTZ,
    due_date                TEXT NOT NULL DEFAULT '' CONSTRAINT tenant_invoices_due_date_fmt_check CHECK (due_date = '' OR due_date ~ '^\d{4}-\d{2}-\d{2}$'),
    paid_at                 TIMESTAMPTZ,
    payment_reference       TEXT NOT NULL DEFAULT '',
    voided_at               TIMESTAMPTZ,
    void_reason             TEXT NOT NULL DEFAULT '',
    notes                   TEXT NOT NULL DEFAULT '',
    created_by              TEXT NOT NULL DEFAULT '',
    created_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at              TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT tenant_invoices_total_math_check
        CHECK (base_amount_paise + gst_amount_paise = total_amount_paise),
    CONSTRAINT tenant_invoices_gst_split_check
        CHECK (cgst_paise + sgst_paise + igst_paise = gst_amount_paise)
);

CREATE INDEX IF NOT EXISTS idx_tenant_invoices_tenant_sem
    ON public.tenant_invoices (tenant_id, semester_code);
CREATE INDEX IF NOT EXISTS idx_tenant_invoices_status
    ON public.tenant_invoices (status, financial_year);
CREATE UNIQUE INDEX IF NOT EXISTS uq_tenant_invoices_active_semester
    ON public.tenant_invoices (tenant_id, semester_code)
    WHERE status IN ('DRAFT', 'ISSUED', 'PARTIALLY_PAID', 'PAID');

CREATE TABLE IF NOT EXISTS public.invoice_payments (
    id                      TEXT PRIMARY KEY,
    tenant_id               TEXT NOT NULL REFERENCES public.tenants(id) ON DELETE RESTRICT,
    invoice_id              TEXT NOT NULL REFERENCES public.tenant_invoices(id) ON DELETE RESTRICT,
    utr_reference           TEXT NOT NULL UNIQUE,
    payment_mode            TEXT NOT NULL CHECK (payment_mode IN ('NEFT', 'RTGS', 'IMPS', 'CHEQUE', 'OTHER')),
    payment_date            TEXT NOT NULL CONSTRAINT invoice_payments_payment_date_fmt_check CHECK (payment_date ~ '^\d{4}-\d{2}-\d{2}$'),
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

DROP TRIGGER IF EXISTS trg_invoice_payments_append_only ON public.invoice_payments;
CREATE TRIGGER trg_invoice_payments_append_only
    BEFORE UPDATE OR DELETE ON public.invoice_payments
    FOR EACH ROW EXECUTE FUNCTION public.trg_fn_invoice_payments_append_only();

CREATE OR REPLACE FUNCTION public.trg_fn_tenant_invoices_no_delete()
RETURNS TRIGGER LANGUAGE plpgsql
SET search_path = public, pg_temp AS $$
BEGIN
    RAISE EXCEPTION 'tenant_invoices rows cannot be deleted; void the invoice instead.';
END;
$$;

DROP TRIGGER IF EXISTS trg_tenant_invoices_no_delete ON public.tenant_invoices;
CREATE TRIGGER trg_tenant_invoices_no_delete
    BEFORE DELETE ON public.tenant_invoices
    FOR EACH ROW EXECUTE FUNCTION public.trg_fn_tenant_invoices_no_delete();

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

DROP TRIGGER IF EXISTS trg_tenant_invoices_protect_issued ON public.tenant_invoices;
CREATE TRIGGER trg_tenant_invoices_protect_issued
    BEFORE UPDATE ON public.tenant_invoices
    FOR EACH ROW EXECUTE FUNCTION public.trg_fn_tenant_invoices_protect_issued();

-- Append-only immutability trigger on public.audit_log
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

ALTER TABLE public.invoice_sequences       ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.tenant_invoices         ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.invoice_payments        ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM anon, authenticated;
GRANT ALL ON ALL TABLES IN SCHEMA public TO service_role;
GRANT ALL ON ALL SEQUENCES IN SCHEMA public TO service_role;

-- Pin trigger function search_path and revoke EXECUTE from PUBLIC/anon/authenticated
REVOKE EXECUTE ON FUNCTION public.prevent_billing_ledger_mutation() FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.prevent_billing_ledger_mutation() SET search_path = public, pg_temp;

REVOKE EXECUTE ON FUNCTION public.trg_fn_tenant_invoices_no_delete() FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.trg_fn_tenant_invoices_no_delete() SET search_path = public, pg_temp;

REVOKE EXECUTE ON FUNCTION public.trg_fn_tenant_invoices_protect_issued() FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.trg_fn_tenant_invoices_protect_issued() SET search_path = public, pg_temp;

REVOKE EXECUTE ON FUNCTION public.trg_fn_audit_log_append_only() FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.trg_fn_audit_log_append_only() SET search_path = public, pg_temp;

REVOKE EXECUTE ON FUNCTION public.trg_fn_invoice_payments_append_only() FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.trg_fn_invoice_payments_append_only() SET search_path = public, pg_temp;

-- Default privileges for role `postgres` in `public` (objects created by `supabase_admin`
-- still require explicit ENABLE ROW LEVEL SECURITY & REVOKE in every future migration).
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    REVOKE ALL ON TABLES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    REVOKE ALL ON SEQUENCES FROM anon, authenticated;
ALTER DEFAULT PRIVILEGES FOR ROLE postgres IN SCHEMA public
    REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC, anon, authenticated;

-- Optional defense-in-depth policy template if ever connecting via a non-BYPASSRLS role:
-- ALTER TABLE public.exam_slots FORCE ROW LEVEL SECURITY;
-- CREATE POLICY tenant_iso_exam_slots ON public.exam_slots
--   USING (tenant_id = current_setting('app.current_tenant_id', true));

CREATE INDEX IF NOT EXISTS idx_audit_log_tenant_slot_created
    ON public.audit_log (tenant_id, slot_id, created_at DESC, id DESC);
CREATE INDEX IF NOT EXISTS idx_tenant_invoices_tenant_created_id
    ON public.tenant_invoices (tenant_id, created_at DESC, id DESC);

CREATE OR REPLACE FUNCTION public.merge_mcq_response(
    p_slot_id TEXT,
    p_roll TEXT,
    p_qid TEXT,
    p_entry JSONB
)
RETURNS JSONB
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_updated JSONB;
BEGIN
    IF p_entry IS NULL THEN
        UPDATE public.candidates
        SET mcq_responses = COALESCE(mcq_responses, '{}'::jsonb) - p_qid,
            updated_at = NOW()
        WHERE slot_id = p_slot_id
          AND roll_number = UPPER(p_roll);
        RETURN NULL;
    END IF;
    UPDATE public.candidates
    SET mcq_responses = jsonb_set(
            COALESCE(mcq_responses, '{}'::jsonb),
            ARRAY[p_qid],
            p_entry,
            TRUE
        ),
        updated_at = NOW()
    WHERE slot_id = p_slot_id
      AND roll_number = UPPER(p_roll)
    RETURNING mcq_responses -> p_qid INTO v_updated;
    RETURN v_updated;
END;
$$;

CREATE OR REPLACE FUNCTION public.increment_candidate_keystrokes(
    p_slot_id TEXT,
    p_roll TEXT,
    p_delta INTEGER,
    p_last_seen TIMESTAMPTZ
)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_total INTEGER;
BEGIN
    UPDATE public.candidates
    SET keystrokes = COALESCE(keystrokes, 0) + GREATEST(0, LEAST(COALESCE(p_delta, 0), 20000)),
        last_seen_at = COALESCE(p_last_seen, NOW()),
        updated_at = NOW()
    WHERE slot_id = p_slot_id
      AND roll_number = UPPER(p_roll)
    RETURNING keystrokes INTO v_total;
    RETURN COALESCE(v_total, 0);
END;
$$;

CREATE OR REPLACE FUNCTION public.rename_candidate_draft(
    p_slot_id TEXT,
    p_roll TEXT,
    p_old_prefix TEXT,
    p_new_prefix TEXT,
    p_moves JSONB
)
RETURNS INTEGER
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = public, pg_temp
AS $$
DECLARE
    v_item JSONB;
    v_count INTEGER := 0;
    v_prefix TEXT := BTRIM(COALESCE(p_old_prefix, ''));
BEGIN
    IF v_prefix = '' THEN
        RAISE EXCEPTION 'old_prefix must not be empty';
    END IF;

    DELETE FROM public.code_drafts
    WHERE slot_id = p_slot_id
      AND roll_number = UPPER(p_roll)
      AND (file_path = v_prefix OR starts_with(file_path, v_prefix || '/'));

    FOR v_item IN SELECT * FROM jsonb_array_elements(COALESCE(p_moves, '[]'::jsonb))
    LOOP
        INSERT INTO public.code_drafts (
            id, tenant_id, slot_id, roll_number, file_path, file_content, is_directory, updated_at
        )
        VALUES (
            v_item->>'id',
            v_item->>'tenant_id',
            p_slot_id,
            UPPER(p_roll),
            v_item->>'file_path',
            COALESCE(v_item->>'file_content', ''),
            COALESCE((v_item->>'is_directory')::boolean, FALSE),
            NOW()
        )
        ON CONFLICT (slot_id, roll_number, file_path) DO UPDATE SET
            file_content = EXCLUDED.file_content,
            is_directory = EXCLUDED.is_directory,
            updated_at = NOW();
        v_count := v_count + 1;
    END LOOP;

    RETURN v_count;
END;
$$;

REVOKE EXECUTE ON FUNCTION public.merge_mcq_response(TEXT, TEXT, TEXT, JSONB) FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.merge_mcq_response(TEXT, TEXT, TEXT, JSONB) SET search_path = public, pg_temp;
GRANT EXECUTE ON FUNCTION public.merge_mcq_response(TEXT, TEXT, TEXT, JSONB) TO service_role;

REVOKE EXECUTE ON FUNCTION public.increment_candidate_keystrokes(TEXT, TEXT, INTEGER, TIMESTAMPTZ) FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.increment_candidate_keystrokes(TEXT, TEXT, INTEGER, TIMESTAMPTZ) SET search_path = public, pg_temp;
GRANT EXECUTE ON FUNCTION public.increment_candidate_keystrokes(TEXT, TEXT, INTEGER, TIMESTAMPTZ) TO service_role;

REVOKE EXECUTE ON FUNCTION public.rename_candidate_draft(TEXT, TEXT, TEXT, TEXT, JSONB) FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.rename_candidate_draft(TEXT, TEXT, TEXT, TEXT, JSONB) SET search_path = public, pg_temp;
GRANT EXECUTE ON FUNCTION public.rename_candidate_draft(TEXT, TEXT, TEXT, TEXT, JSONB) TO service_role;

NOTIFY pgrst, 'reload schema';
