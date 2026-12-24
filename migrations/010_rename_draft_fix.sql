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

REVOKE EXECUTE ON FUNCTION public.rename_candidate_draft(TEXT, TEXT, TEXT, TEXT, JSONB) FROM PUBLIC, anon, authenticated;
ALTER FUNCTION public.rename_candidate_draft(TEXT, TEXT, TEXT, TEXT, JSONB) SET search_path = public, pg_temp;
GRANT EXECUTE ON FUNCTION public.rename_candidate_draft(TEXT, TEXT, TEXT, TEXT, JSONB) TO service_role;

NOTIFY pgrst, 'reload schema';
