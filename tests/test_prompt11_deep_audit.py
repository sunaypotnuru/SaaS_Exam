import importlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))


def test_delete_slot_returns_archived_flag_and_preserves_billing(client, fac):
    res_draft = client.post(
        "/api/faculty/slots",
        headers=fac,
        json={
            "exam_lab_id": "P11DRF",
            "exam_title": "Draft Del Test",
            "subject_code": "CS1",
            "subject_name": "Lab",
            "faculty_in_charge": "Dr. Test",
            "duration_mins": 30,
            "num_sets": 1,
            "require_agent": False,
            "enable_camera_proctoring": False,
            "entry_password": "entry-p11d",
            "viva_password": "viva-p11d",
            "finish_password": "finish-p11d",
            "allowed_languages": ["python"],
        },
    )
    assert res_draft.status_code == 200, res_draft.text
    draft_id = res_draft.json()["slot"]["id"]
    del_draft = client.delete(f"/api/faculty/slots/{draft_id}", headers=fac)
    assert del_draft.status_code == 200
    assert del_draft.json() == {"success": True, "archived": False, "deleted": True}

    res_live = client.post(
        "/api/faculty/slots",
        headers=fac,
        json={
            "exam_lab_id": "P11ARC",
            "exam_title": "Archive Test",
            "subject_code": "CS1",
            "subject_name": "Lab",
            "faculty_in_charge": "Dr. Test",
            "duration_mins": 30,
            "num_sets": 1,
            "require_agent": False,
            "enable_camera_proctoring": False,
            "entry_password": "entry-p11a",
            "viva_password": "viva-p11a",
            "finish_password": "finish-p11a",
            "allowed_languages": ["python"],
        },
    )
    assert res_live.status_code == 200, res_live.text
    arc_id = res_live.json()["slot"]["id"]
    assert client.put(
        f"/api/faculty/slots/{arc_id}/papers/SET_A",
        headers=fac,
        json={"title": "P", "description": "D", "files": [{"file_path": "main.py", "file_content": "print(1)\n"}], "test_cases": []},
    ).status_code == 200
    assert client.post(
        f"/api/faculty/slots/{arc_id}/candidates",
        headers=fac,
        json={"roll_number": "R11A", "full_name": "Stu", "password": "StuPassword123!"},
    ).status_code == 200
    assert client.post(f"/api/faculty/slots/{arc_id}/launch", headers=fac).status_code == 200
    assert client.post(f"/api/faculty/slots/{arc_id}/complete", headers=fac).status_code == 200
    del_arc = client.delete(f"/api/faculty/slots/{arc_id}", headers=fac)
    assert del_arc.status_code == 200
    assert del_arc.json() == {"success": True, "archived": True, "deleted": False}


def test_invoice_no_serial_burn_cross_invoice_utr_and_void_credit_note(tmp_path, monkeypatch):
    db_mod = importlib.import_module("database")
    inv_mod = importlib.import_module("invoice_service")
    db_path = tmp_path / "p11_inv.sqlite3"
    backend = db_mod.SQLiteBackend(str(db_path))
    tc_mod = importlib.import_module("tenant_context")
    monkeypatch.setattr(db_mod, "repo", backend)
    monkeypatch.setattr(inv_mod, "repo", backend)
    monkeypatch.setattr(tc_mod, "repo", backend)
    monkeypatch.setattr(inv_mod, "SELLER_STATE_CODE", "27")
    monkeypatch.setattr(inv_mod, "SELLER_GSTIN", "27AABCU9603R1ZM")

    t1 = "tenant-p11-a"
    t2 = "tenant-p11-b"
    now = db_mod.utcnow()
    for tid, slug in ((t1, "p11a"), (t2, "p11b")):
        backend.insert(
            "tenants",
            {
                "id": tid,
                "slug": slug,
                "display_name": slug.upper(),
                "status": "ACTIVE",
                "plan_type": "PAYG",
                "unit_price_paise": 10000,
                "gst_rate_bps": 1800,
                "state_code": "27",
                "active_semester_code": "2026-ODD",
                "created_at": now,
                "updated_at": now,
            },
        )
        backend.insert(
            "semester_billing_ledger",
            {
                "id": f"bl-{slug}-1",
                "tenant_id": tid,
                "semester_code": "2026-ODD",
                "student_id": f"S-{slug}",
                "roll_number_snapshot": "R1",
                "first_slot_id": "SL1",
                "unit_price_paise": 12000,
                "gst_rate_bps": 1800,
                "billable_at": now,
            },
        )

    with pytest.raises(ValueError, match="due_date"):
        inv_mod.generate_draft_invoice(t1, "2026-ODD", "super@test", financial_year="2026-27", due_date="not-a-date")
    assert backend.select("invoice_sequences", {}) == []

    inv1 = inv_mod.generate_draft_invoice(t1, "2026-ODD", "super@test", financial_year="2026-27")
    assert inv1["unit_price_paise"] == 12000
    assert inv1["base_amount_paise"] == 12000
    inv2 = inv_mod.generate_draft_invoice(t2, "2026-ODD", "super@test", financial_year="2026-27")

    inv_mod.transition_invoice(inv1["id"], "ISSUED")
    inv_mod.transition_invoice(inv2["id"], "ISSUED")

    inv_mod.record_invoice_payment(
        inv1["id"],
        utr_reference="UTR-CROSS-001",
        payment_mode="NEFT",
        payment_date="2026-12-24",
        amount_received_paise=inv1["total_amount_paise"],
        recorded_by="super@test",
    )
    with pytest.raises(db_mod.ConflictError, match="another invoice"):
        inv_mod.record_invoice_payment(
            inv2["id"],
            utr_reference="UTR-CROSS-001",
            payment_mode="NEFT",
            payment_date="2026-12-24",
            amount_received_paise=1000,
            recorded_by="super@test",
        )

    with pytest.raises(ValueError, match="credit_note_ref"):
        inv_mod.transition_invoice(inv1["id"], "VOID", void_reason="No CN yet")
    voided = inv_mod.transition_invoice(
        inv1["id"], "VOID", void_reason="With CN", credit_note_ref="CN/26-27/0099"
    )
    assert voided["status"] == "VOID"
    assert voided["credit_note_ref"] == "CN/26-27/0099"


def test_invigilator_cannot_reset_locked_candidate_session(tmp_path, monkeypatch):
    from datetime import datetime, timezone

    db_mod = importlib.import_module("database")
    svc_mod = importlib.import_module("exam_service")
    db_path = tmp_path / "p11_rst.sqlite3"
    backend = db_mod.SQLiteBackend(str(db_path))
    monkeypatch.setattr(db_mod, "repo", backend)
    monkeypatch.setattr(svc_mod, "repo", backend)
    svc = svc_mod.ExamService()
    now = datetime.now(timezone.utc).isoformat()
    if not backend.select("tenants", {"slug": "default"}, limit=1):
        backend.insert(
            "tenants",
            {"id": "tenant-default", "slug": "default", "display_name": "Default", "status": "ACTIVE", "created_at": now, "updated_at": now},
        )
    fac_actor = {"email": "fac@t.test", "role": "FACULTY", "full_name": "Fac", "tenant_id": "tenant-default"}
    inv_actor = {"email": "inv@t.test", "role": "INVIGILATOR", "full_name": "Inv", "tenant_id": "tenant-default"}
    slot = svc.create_slot(
        {
            "exam_lab_id": "P11RST",
            "exam_title": "Reset Guard",
            "subject_code": "CS1",
            "subject_name": "Lab",
            "faculty_in_charge": "Fac",
            "duration_mins": 30,
            "num_sets": 1,
            "entry_password": "entry-1",
            "viva_password": "viva-1",
            "finish_password": "finish-1",
            "assigned_invigilators": ["inv@t.test"],
        },
        fac_actor,
    )
    svc.add_candidate(slot["id"], {"roll_number": "R1", "full_name": "Student One", "password": "StuPassword123!"}, fac_actor)
    backend.update("candidates", {"is_locked": True, "lock_reason": "Tab switch"}, {"slot_id": slot["id"], "roll_number": "R1"})
    with pytest.raises(svc_mod.ServiceError) as exc_info:
        svc.reset_session(slot["id"], "R1", inv_actor)
    assert exc_info.value.status == 403
    res = svc.reset_session(slot["id"], "R1", fac_actor)
    assert res["is_locked"] is False


def test_prompt11_frontend_and_backend_invariants():
    dsm = (ROOT / "frontend" / "src" / "components" / "Faculty" / "DeleteSlotModal.jsx").read_text(encoding="utf-8")
    assert "willArchive" in dsm
    assert "semester_billing_ledger" in dsm
    assert "audit_log" in dsm
    assert dsm.count("disabled={busy || dlBusy}") >= 4

    fb = (ROOT / "frontend" / "src" / "components" / "Faculty" / "FacultyBrowserPortal.jsx").read_text(encoding="utf-8")
    sp = (ROOT / "frontend" / "src" / "components" / "Faculty" / "pages" / "SettingsPage.jsx").read_text(encoding="utf-8")
    assert "from './facultyDefaults'" in fb
    assert "from '../facultyDefaults'" in sp
    assert "DEFAULT_YEARS" in sp

    tp = (ROOT / "frontend" / "src" / "components" / "Student" / "TerminalPanel.jsx").read_text(encoding="utf-8")
    assert "brightCyan: '#0e7490'" in tp
    assert "cyan: '#0369a1'" in tp

    main_src = (ROOT / "backend" / "main.py").read_text(encoding="utf-8")
    assert 'exports_tmp_dir.rglob("*.zip")' in main_src
    assert 'return service.delete_slot(slot["id"], user)' in main_src


def test_cross_worker_tenant_cache_sync_and_seed_idempotency(monkeypatch):
    tc_mod = importlib.import_module("tenant_context")
    ss_mod = importlib.import_module("shared_state")
    svc_src = (ROOT / "backend" / "exam_service.py").read_text(encoding="utf-8")
    assert "except ConflictError:" in svc_src

    gen = {"v": 5}
    monkeypatch.setattr(ss_mod, "cache_gen_get", lambda k: gen["v"] if k == "__tenant__" else 0)
    monkeypatch.setattr(ss_mod, "cache_gen_bump", lambda k: (gen.__setitem__("v", gen["v"] + 1) or gen["v"]) if k == "__tenant__" else 0)
    tc_mod._tenant_remote_epoch = 5
    tc_mod._tenant_by_id["tenant-sync-x"] = (9999999999.0, {"id": "tenant-sync-x", "slug": "syncx"})
    gen["v"] = 6
    tc_mod._sync_remote_tenant_epoch()
    assert "tenant-sync-x" not in tc_mod._tenant_by_id
    tc_mod.invalidate_tenant_cache("tenant-sync-x", "syncx")
    assert gen["v"] == 7
    assert tc_mod._tenant_remote_epoch == 7


def test_launch_and_bootstrap_tickets_shared_via_valkey(monkeypatch):
    ss_mod = importlib.import_module("shared_state")
    store = {}

    class FakeRedis:
        def set(self, k, v, ex=None):
            store[k] = v
            return True

        def getdel(self, k):
            return store.pop(k, None)

    monkeypatch.setattr(ss_mod, "get_redis_client", lambda: FakeRedis())
    assert ss_mod.ticket_set("launch", "tok-abc", {"slot_id": "s1", "roll_number": "R1"}, ttl_seconds=60) is True
    assert "ep:tkt:launch:tok-abc" in store
    got = ss_mod.ticket_pop("launch", "tok-abc")
    assert got == {"slot_id": "s1", "roll_number": "R1"}
    assert ss_mod.ticket_pop("launch", "tok-abc") is None


def test_evidence_reconstruct_hmac_survives_jsonb_key_reordering(tmp_path):
    ep = importlib.import_module("evidence_packager")
    pkg = ep.package_draft_files(
        [{"file_path": "main.py", "file_content": "print(42)\n"}],
        {
            "roll_number": "S1",
            "student_name": "Student One",
            "assigned_set": "SET_A",
            "exam_lab_id": "P11LAB",
            "exam_title": "Lab",
            "subject": "CS101",
            "faculty_in_charge": "Dr. One",
            "submit_mode": "MANUAL",
            "violation_points": 0,
            "tenant_id": "tenant-abc",
        },
        secret_key=b"test-secret-key-for-jsonb-order",
    )
    reversed_meta = dict(reversed(list(pkg["metadata_json"].items())))
    rebuilt = ep.reconstruct_raw_container(
        {
            "raw_container": "",
            "layer1_preview": pkg["layer1_preview"],
            "layer2_zip_b64": pkg["layer2_zip_b64"],
            "metadata_json": reversed_meta,
            "hmac_signature": pkg["hmac_signature"],
            "roll_number": "S1",
            "student_name": "Student One",
            "assigned_set": "SET_A",
            "exam_lab_id": "P11LAB",
            "total_files": pkg["total_files"],
        }
    )
    ok, meta, count = ep.verify_and_unpack(rebuilt, extract_dir=str(tmp_path / "ext"), secret_key=b"test-secret-key-for-jsonb-order")
    assert ok is True
    assert count == 1
    assert meta["roll_number"] == "S1"
    assert (tmp_path / "ext" / "main.py").read_text(encoding="utf-8") == "print(42)\n"
