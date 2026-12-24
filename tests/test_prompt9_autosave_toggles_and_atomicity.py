import threading
import uuid
from pathlib import Path

from config import HMAC_SECRET_KEY
from database import repo
from entitlements import (
    NEW_TENANT_DEFAULT_FALSE_KEYS,
    default_entitlements_all_enabled,
    default_entitlements_for_new_tenant,
)
from evidence_packager import package_draft_files, reconstruct_raw_container, verify_and_unpack
from exam_service import service
from shared_state import candidate_lock
from tenant_context import get_tenant_storage_bytes, invalidate_tenant_cache

EXAMPROCTOR_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 ExamProctor/2.0"
)
ROOT = Path(__file__).resolve().parent.parent


def _mk_slot(client, fac, suffix, **extra):
    payload = {
        "exam_lab_id": f"P9{suffix}",
        "exam_title": f"Prompt 9 {suffix}",
        "subject_code": "CS901",
        "subject_name": "Systems",
        "faculty_in_charge": "Dr. P9",
        "duration_mins": 60,
        "num_sets": 1,
        "require_agent": False,
        "entry_password": "enter-p9",
        "viva_password": "viva-p9",
        "finish_password": "finish-p9",
        **extra,
    }
    r = client.post("/api/faculty/slots", headers=fac, json=payload)
    assert r.status_code == 200, r.text
    return r.json()["slot"]


def _mk_student_and_login(client, fac, slot, roll):
    assert client.post(
        "/api/faculty/students",
        headers=fac,
        json={"roll_number": roll, "full_name": f"Stu {roll}", "year": "1st Year", "password": "pw-p9"},
    ).status_code == 200
    assert client.post(
        f"/api/faculty/slots/{slot['id']}/candidates",
        headers=fac,
        json={"roll_number": roll, "full_name": f"Stu {roll}"},
    ).status_code == 200
    if slot.get("exam_type") == "MCQ":
        pr = client.put(
            f"/api/faculty/slots/{slot['id']}/papers/SET_A",
            headers=fac,
            json={
                "title": "MCQ Paper",
                "questions": [
                    {"id": "q1", "prompt": "1+1=?", "options": ["1", "2", "3", "4"], "correct_option": "B", "marks": 1},
                    {"id": "q2", "prompt": "2+2=?", "options": ["2", "4", "6", "8"], "correct_option": "B", "marks": 1},
                    {"id": "q3", "prompt": "3+3=?", "options": ["3", "6", "9", "12"], "correct_option": "B", "marks": 1},
                ],
            },
        )
        assert pr.status_code == 200, pr.text
    lr_launch = client.post(f"/api/faculty/slots/{slot['id']}/launch", headers=fac)
    assert lr_launch.status_code == 200, lr_launch.text
    lr = client.post(
        "/api/student/login",
        json={
            "roll_number": roll,
            "password": "pw-p9",
            "exam_lab_id": slot["exam_lab_id"],
            "entry_password": "enter-p9",
        },
        headers={"User-Agent": EXAMPROCTOR_UA},
    )
    assert lr.status_code == 200, lr.text
    hdr = {"Authorization": f"Bearer {lr.json()['token']}", "User-Agent": EXAMPROCTOR_UA}
    assert client.post("/api/student/start", headers=hdr, json={"vm_hint": ""}).status_code == 200
    return hdr


def test_new_tenant_default_false_media_entitlements():
    nt = default_entitlements_for_new_tenant()
    all_on = default_entitlements_all_enabled()
    for k in NEW_TENANT_DEFAULT_FALSE_KEYS:
        assert nt[k] is False, f"expected {k} default False"
        assert all_on[k] is True
    for k in ("camera_proctoring", "code_history_snapshots", "student_avatars", "store_info_telemetry"):
        assert k in NEW_TENANT_DEFAULT_FALSE_KEYS


def test_merge_mcq_response_atomic_and_concurrent(client, fac):
    sfx = uuid.uuid4().hex[:6].upper()
    slot = _mk_slot(client, fac, sfx, exam_type="MCQ")
    roll = f"P9MCQ{sfx}"
    hdr = _mk_student_and_login(client, fac, slot, roll)
    errs = []

    def save_q(qid, choice):
        try:
            r = client.post(
                "/api/student/mcq/response",
                headers=hdr,
                json={"question_id": qid, "selected_option": choice},
            )
            if r.status_code != 200:
                errs.append((qid, r.status_code, r.text))
        except Exception as exc:
            errs.append((qid, exc))

    t1 = threading.Thread(target=save_q, args=("q1", "A"))
    t2 = threading.Thread(target=save_q, args=("q2", "B"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()
    assert not errs, errs
    st = client.get("/api/student/state", headers=hdr)
    assert st.status_code == 200
    mcq = st.json()["mcq_responses"]
    assert mcq.get("q1", {}).get("selected") == "A"
    assert mcq.get("q2", {}).get("selected") == "B"

    merged = repo.merge_mcq_response(slot["id"], roll, "q3", {"selected": "C"})
    assert merged.get("selected") == "C"
    merged2 = repo.merge_mcq_response(slot["id"], roll, "q3", None)
    assert merged2 is None


def test_atomic_keystrokes_rename_and_empty_workspace_reload(client, fac):
    sfx = uuid.uuid4().hex[:6].upper()
    slot = _mk_slot(client, fac, sfx, allow_file_create=True, allowed_languages=["python"])
    roll = f"P9WS{sfx}"
    hdr = _mk_student_and_login(client, fac, slot, roll)

    st = client.get("/api/student/state", headers=hdr)
    assert st.status_code == 200
    assert st.json()["slot"]["enable_camera_proctoring"] is False
    assert 64 <= st.json()["slot"]["max_filename_length"] <= 255

    assert client.post(
        "/api/student/save",
        headers=hdr,
        json={"files": [{"file_path": "alpha.py", "file_content": "print(1)\n"}], "keystrokes": 10},
    ).status_code == 200
    assert client.post(
        "/api/student/save",
        headers=hdr,
        json={"files": [{"file_path": "alpha.py", "file_content": "print(2)\n"}], "keystrokes": 15},
    ).status_code == 200
    cand = service.get_candidate(slot["id"], roll, fresh=True)
    assert int(cand.get("keystrokes") or 0) >= 25
    assert bool(cand.get("workspace_initialized")) is True

    rn = client.post(
        "/api/student/files/rename",
        headers=hdr,
        json={"old_path": "alpha.py", "new_path": "beta.py"},
    )
    assert rn.status_code == 200, rn.text
    files_after = client.get("/api/student/files", headers=hdr).json()["files"]
    paths = [f["file_path"] for f in files_after]
    assert "beta.py" in paths and "alpha.py" not in paths

    for fp in list(paths):
        dl = client.post("/api/student/files/delete", headers=hdr, json={"file_path": fp})
        assert dl.status_code == 200, dl.text

    files_empty = client.get("/api/student/files", headers=hdr).json()["files"]
    assert files_empty == [], f"deleted starter files must not reappear: {files_empty}"


def test_camera_snapshot_uses_slot_flag_after_tenant_toggle_off(client, fac):
    sfx = uuid.uuid4().hex[:6].upper()
    slot = _mk_slot(client, fac, sfx, enable_camera_proctoring=True)
    roll = f"P9CAM{sfx}"
    hdr = _mk_student_and_login(client, fac, slot, roll)
    tid = slot.get("tenant_id") or "tenant-default"
    tenant_rows = repo.select("tenants", {"id": tid}, limit=1)
    orig_ent = tenant_rows[0].get("entitlements") if tenant_rows else None
    try:
        mods = default_entitlements_all_enabled()
        mods["camera_proctoring"] = False
        repo.update("tenants", {"entitlements": mods}, {"id": tid})
        invalidate_tenant_cache(tid)
        import io
        from PIL import Image
        buf = io.BytesIO()
        Image.new("RGB", (64, 64), color=(10, 20, 30)).save(buf, format="PNG")
        png_bytes = buf.getvalue()
        up = client.post(
            "/api/student/snapshot",
            headers=hdr,
            files={"file": ("snap.png", png_bytes, "image/png")},
        )
        assert up.status_code == 200, up.text
    finally:
        repo.update("tenants", {"entitlements": orig_ent}, {"id": tid})
        invalidate_tenant_cache(tid)


def test_storage_toggles_raw_container_dedup_and_b64_accounting(client, fac):
    sfx = uuid.uuid4().hex[:6].upper()
    slot = _mk_slot(client, fac, sfx, enable_camera_proctoring=False)
    roll = f"P9SUB{sfx}"
    hdr = _mk_student_and_login(client, fac, slot, roll)
    tid = slot.get("tenant_id") or "tenant-default"
    tenant_rows = repo.select("tenants", {"id": tid}, limit=1)
    orig_ent = tenant_rows[0].get("entitlements") if tenant_rows else None
    try:
        off_ent = default_entitlements_for_new_tenant()
        repo.update("tenants", {"entitlements": off_ent}, {"id": tid})
        invalidate_tenant_cache(tid)

        assert client.post(
            "/api/student/save",
            headers=hdr,
            json={"files": [{"file_path": "sol.py", "file_content": "print('hi')\n"}], "keystrokes": 4},
        ).status_code == 200
        t_chk = repo.select("tenants", {"id": tid}, limit=1)
        snaps = repo.select("code_snapshots", {"slot_id": slot["id"], "roll_number": roll})
        assert snaps == [], f"snaps={snaps} tenant_ent={t_chk[0].get('entitlements') if t_chk else None}"

        av_b64 = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
        av = client.post(
            "/api/faculty/students",
            headers=fac,
            json={"roll_number": roll, "full_name": "Stu Avatar", "year": "1st Year", "profile_pic_b64": av_b64},
        )
        assert av.status_code == 403, f"expected 403 when student_avatars off, got {av.status_code}: {av.text}"

        b_before = get_tenant_storage_bytes(tid, force=True)
        service._update_candidate(slot["id"], roll, {"first_snapshot_b64": "A" * 4096})
        b_after = get_tenant_storage_bytes(tid, force=True)
        assert b_after >= b_before + 4096

        sub = client.post(
            "/api/student/submit",
            headers=hdr,
            json={"password": "finish-p9", "files": [{"file_path": "sol.py", "file_content": "print('hi')\n"}]},
        )
        assert sub.status_code == 200, sub.text
        rows = repo.select("final_submissions", {"slot_id": slot["id"], "roll_number": roll}, limit=1)
        assert len(rows) == 1
        assert rows[0].get("raw_container") == ""
        rebuilt = reconstruct_raw_container(rows[0])
        ok, meta, count = verify_and_unpack(rebuilt, secret_key=HMAC_SECRET_KEY)
        assert ok is True
        assert count >= 1
        assert "sol.py" in meta["file_list"]

        legacy = package_draft_files(
            [{"file_path": "legacy.py", "file_content": "x = 1\n"}],
            {"roll_number": "LEG1", "full_name": "Legacy", "slot_id": slot["id"]},
            secret_key=HMAC_SECRET_KEY,
        )
        assert reconstruct_raw_container(legacy) == legacy["raw_container"]

        ev = client.get(f"/api/faculty/slots/{slot['id']}/candidates/{roll}/evidence", headers=fac)
        assert ev.status_code == 200, ev.text
        ok_ev, meta_ev, cnt_ev = verify_and_unpack(ev.text, secret_key=HMAC_SECRET_KEY)
        assert ok_ev is True and cnt_ev >= 1 and "sol.py" in meta_ev["file_list"]
    finally:
        repo.update("tenants", {"entitlements": orig_ent}, {"id": tid})
        invalidate_tenant_cache(tid)


def test_migration_009_and_schema_rpc_security():
    m009 = (ROOT / "migrations" / "009_db_toggles_and_atomic_ops.sql").read_text(encoding="utf-8")
    schema = (ROOT / "supabase_schema.sql").read_text(encoding="utf-8")
    for text in (m009, schema):
        assert "workspace_initialized" in text
        for fn in ("merge_mcq_response", "increment_candidate_keystrokes", "rename_candidate_draft"):
            assert fn in text
        assert "SET search_path = public, pg_temp" in text
        assert "REVOKE EXECUTE" in text
        assert "service_role" in text
    assert "enable_camera_proctoring BOOLEAN NOT NULL DEFAULT FALSE" in schema


def test_candidate_lock_context_manager_fallback():
    with candidate_lock("draft", "tenant-default", "s1", "r1") as acquired:
        assert isinstance(acquired, bool)
