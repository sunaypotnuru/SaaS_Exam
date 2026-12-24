ALTER TABLE public.exam_slots
    ALTER COLUMN enable_camera_proctoring SET DEFAULT FALSE;

ALTER TABLE public.candidates
    ADD COLUMN IF NOT EXISTS workspace_initialized BOOLEAN NOT NULL DEFAULT FALSE;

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
BEGIN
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

    DELETE FROM public.code_drafts
    WHERE slot_id = p_slot_id
      AND roll_number = UPPER(p_roll)
      AND (file_path = p_old_prefix OR starts_with(file_path, p_old_prefix || '/'));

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
