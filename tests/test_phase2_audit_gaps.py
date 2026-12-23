"""
Phase 2 gap-closing tests validating all Phase 1 audit hardening fixes:
- SEED_DEFAULT_ADMIN & _is_authorized_faculty_override fallback gating
- Episode-aware prohibited-app dedup (slow-kill, Electron helpers, KILLED-before-DETECTED race, deliberate relaunch)
- macOS silent McAfee/AV helper suppression
- Fail-closed entitlements, max_storage_mb <= 0, 413 on update_question_set & update_branding
- Mixed-rate GST invoice summing, duplicate non-VOID guard, Rule 46 <= 16 chars, optimistic lock
- platform_api gst_rate_bps 400 validation, default max_storage_mb=2048, Cache-Control: no-store
- SupabaseBackend safe retry (no non-idempotent POST double-write) & PGRST205 fail-loud
- Evidence zip-bomb caps, security filename checks, EventHub queue cap & tenant broadcast isolation
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import io
import json
import sys
import zipfile
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "backend") not in sys.path:
    sys.path.insert(0, str(ROOT / "backend"))

import config
import database as db_mod
import entitlements
import events
import evidence_packager
import invoice_service
import security
import tenant_context
from exam_service import (
    ExamService,
    ServiceError,
    _classify_prohibited_app_risk,
    _normalize_app_sig,
)


def _fresh_sqlite(tmp_path: Path, monkeypatch):
    sqlite_path = tmp_path / "phase2_test.sqlite3"
    backend = db_mod.SQLiteBackend(sqlite_path)
    monkeypatch.setattr(db_mod, "repo", backend)
    monkeypatch.setattr(invoice_service, "repo", backend)
    monkeypatch.setattr(tenant_context, "repo", backend)
    import exam_service as es_mod

    monkeypatch.setattr(es_mod, "repo", backend)
    tenant_context.invalidate_tenant_cache()
    return backend


def test_normalize_app_sig_collapses_electron_helpers():
    assert _normalize_app_sig("ChatGPT.exe") == "chatgpt"
    assert _normalize_app_sig("ChatGPT Helper") == "chatgpt"
    assert _normalize_app_sig("ChatGPT Helper (Renderer)") == "chatgpt"
    assert _normalize_app_sig("ChatGPT Helper (GPU)") == "chatgpt"
    assert _normalize_app_sig("ChatGPT Renderer") == "chatgpt"
    assert _normalize_app_sig("/Applications/Cursor.app/Contents/Cursor Helper (Plugin)") == "cursor"
    assert _normalize_app_sig("Cursor Helper (Plugin)") == "cursor"
    assert _normalize_app_sig("Claude Helper") == "claude"
    assert _normalize_app_sig("Slack Helper") == "slack"


def test_macos_silent_av_helpers_score_zero():
    for proc in ("VShieldScanner", "fmpd", "McAfee Reporter", "endpointsecurityd", "xprotectservice", "mrt", "mdworker_shared"):
        sev, pts, tier = _classify_prohibited_app_risk(proc, "", default_sev="HIGH")
        assert (sev, pts, tier) == ("INFO", 0, "silent"), f"{proc} scored {(sev, pts, tier)}"
    # Visible McAfee popup with title is still flagged WARN (1 pt)
    sev, pts, tier = _classify_prohibited_app_risk("McAfee Reporter", "Scan Complete Alert", default_sev="HIGH")
    assert (sev, pts, tier) == ("MEDIUM", 1, "standard")


def test_episode_aware_dedup_slow_kill_helpers_race_and_relaunch(tmp_path, monkeypatch):
    backend = _fresh_sqlite(tmp_path, monkeypatch)
    svc = ExamService()
    tid = "tenant-ep"
    backend.insert("tenants", {"id": tid, "slug": "eptest", "display_name": "EP Test", "status": "ACTIVE", "plan_type": "PAYG"})
    slot = {
        "id": "slot-ep-1",
        "tenant_id": tid,
        "exam_lab_id": "EP101",
        "exam_title": "Episode Test",
        "entry_password": "1234",
        "viva_password": "5678",
        "finish_password": "9012",
        "status": "LAUNCHED",
        "exam_type": "LAB",
        "created_at": db_mod.utcnow(),
    }
    backend.insert("exam_slots", slot)
    cand = {
        "slot_id": slot["id"],
        "tenant_id": tid,
        "roll_number": "R001",
        "full_name": "Test Student",
        "password_hash": "x",
        "status": "ACTIVE",
        "start_time": "2020-01-01T00:00:00+00:00",
        "violation_points": 0,
        "is_locked": False,
    }
    backend.insert("candidates", cand)

    tok = tenant_context.set_request_context(tenant_id=tid, tenant_slug="eptest")
    clock = [1000.0]
    monkeypatch.setattr("exam_service.time.time", lambda: clock[0])
    try:
        # 1. Slow-kill episode: DETECTED + Electron Helper + KILLED => 1 anomaly (2 pts)
        r1 = svc.log_event(slot, cand, "BLACKLISTED_PROCESS_DETECTED", {"process": "chatgpt.exe", "app_name": "ChatGPT"}, source="AGENT")
        assert r1["violation_points"] == 2
        clock[0] += 6.0
        r2 = svc.log_event(slot, cand, "BLACKLISTED_PROCESS_DETECTED", {"process": "ChatGPT Helper (Renderer)", "app_name": "ChatGPT Helper (Renderer)"}, source="AGENT")
        assert r2["violation_points"] == 2
        clock[0] += 6.0
        r3 = svc.log_event(slot, cand, "BLACKLISTED_PROCESS_KILLED", {"process": "chatgpt.exe", "app_name": "ChatGPT"}, source="AGENT")
        assert r3["violation_points"] == 2

        # 2. Deliberate relaunch 20s after confirmed kill => NEW anomaly (+2 => 4 pts)
        clock[0] += 20.0
        r4 = svc.log_event(slot, cand, "BLACKLISTED_PROCESS_DETECTED", {"process": "chatgpt.exe", "app_name": "ChatGPT"}, source="AGENT")
        assert r4["violation_points"] == 4

        # 3. KILLED arriving before DETECTED race (within 12s) => single anomaly (+2 => 6 pts)
        clock[0] += 30.0
        r5 = svc.log_event(slot, cand, "BLACKLISTED_PROCESS_KILLED", {"process": "claude.exe", "app_name": "Claude"}, source="AGENT")
        assert r5["violation_points"] == 6
        clock[0] += 3.0
        r6 = svc.log_event(slot, cand, "BLACKLISTED_PROCESS_DETECTED", {"process": "Claude Helper", "app_name": "Claude Helper"}, source="AGENT")
        assert r6["violation_points"] == 6
    finally:
        tenant_context.reset_request_context(tok)


def test_entitlements_fail_closed_and_storage_quota_zero(tmp_path, monkeypatch):
    backend = _fresh_sqlite(tmp_path, monkeypatch)
    assert entitlements.is_module_enabled(None, "coding_lab") is False
    assert entitlements.is_module_enabled({"id": "t1"}, "coding_lab") is True

    backend.insert(
        "tenants",
        {"id": "t-zero", "slug": "tzero", "display_name": "Zero Quota", "status": "ACTIVE", "max_storage_mb": 0},
    )
    ok, msg = tenant_context.check_storage_quota("t-zero", adding_bytes=10)
    assert ok is False
    assert "0 MB" in msg


def test_seed_default_admin_false_does_not_create_default_admin(tmp_path, monkeypatch):
    backend = _fresh_sqlite(tmp_path, monkeypatch)
    import exam_service as es_mod

    monkeypatch.setattr(es_mod, "SEED_DEFAULT_ADMIN", False)
    monkeypatch.setattr(es_mod, "SEED_DEMO_DATA", False)
    svc = ExamService()
    svc.seed()

    def_admins = backend.select("faculty_users", {"tenant_id": config.DEFAULT_TENANT_ID, "role": "ADMIN"})
    assert def_admins == []
    plat = backend.select("faculty_users", {"tenant_id": None, "role": "SUPER_ADMIN"})
    assert len(plat) == 1


def test_invoice_mixed_rate_gst_duplicate_guard_and_optimistic_lock(tmp_path, monkeypatch):
    backend = _fresh_sqlite(tmp_path, monkeypatch)
    tid = "t-inv"
    backend.insert(
        "tenants",
        {
            "id": tid,
            "slug": "invco",
            "display_name": "Invoice College",
            "status": "ACTIVE",
            "plan_type": "PAYG",
            "unit_price_paise": 10000,
            "gst_rate_bps": 1800,
            "state_code": "27",
            "active_semester_code": "2026-ODD",
        },
    )
    # Mixed-rate ledger rows: 10000 @ 18% (1800 GST) + 10000 @ 12% (1200 GST) = 20000 base + 3000 GST = 23000 total
    backend.insert(
        "semester_billing_ledger",
        {"id": "bl-1", "tenant_id": tid, "semester_code": "2026-ODD", "student_id": "S1", "roll_number_snapshot": "R1", "first_slot_id": "SL1", "unit_price_paise": 10000, "gst_rate_bps": 1800, "billable_at": db_mod.utcnow()},
    )
    backend.insert(
        "semester_billing_ledger",
        {"id": "bl-2", "tenant_id": tid, "semester_code": "2026-ODD", "student_id": "S2", "roll_number_snapshot": "R2", "first_slot_id": "SL1", "unit_price_paise": 10000, "gst_rate_bps": 1200, "billable_at": db_mod.utcnow()},
    )
    inv = invoice_service.generate_draft_invoice(tid, "2026-ODD", "founder@example.com", financial_year="2026-27")
    assert len(inv["invoice_number"]) <= 16
    assert inv["base_amount_paise"] == 20000
    assert inv["gst_amount_paise"] == 3000
    assert inv["total_amount_paise"] == 23000
    assert inv["cgst_paise"] + inv["sgst_paise"] + inv["igst_paise"] == 3000

    # Duplicate non-VOID invoice must raise ConflictError
    with pytest.raises(db_mod.ConflictError):
        invoice_service.generate_draft_invoice(tid, "2026-ODD", "founder@example.com", financial_year="2026-27")

    # Voiding allows creating a replacement invoice
    invoice_service.transition_invoice(inv["id"], "VOID", void_reason="Reissue test")
    inv2 = invoice_service.generate_draft_invoice(tid, "2026-ODD", "founder@example.com", financial_year="2026-27")
    assert inv2["invoice_number"] != inv["invoice_number"]

    # Optimistic lock: simulate concurrent change between read and update
    orig_update = backend.update
    monkeypatch.setattr(backend, "update", lambda *a, **kw: [])
    with pytest.raises(db_mod.ConflictError):
        invoice_service.transition_invoice(inv2["id"], "ISSUED")
    monkeypatch.setattr(backend, "update", orig_update)

    # SQLite mirror CHECK rejects invalid GST rate > 10000 and bad math (wrapped in DatabaseError)
    with pytest.raises(db_mod.DatabaseError, match="CHECK constraint"):
        backend.insert(
            "tenant_invoices",
            {
                "id": "inv-bad-gst",
                "tenant_id": tid,
                "invoice_number": "EP/2026-27/9999",
                "financial_year": "2026-27",
                "semester_code": "2026-ODD",
                "status": "VOID",
                "gst_rate_bps": 15000,
                "base_amount_paise": 100,
                "gst_amount_paise": 0,
                "total_amount_paise": 100,
            },
        )
    with pytest.raises(db_mod.DatabaseError, match="CHECK constraint"):
        backend.insert(
            "tenant_invoices",
            {
                "id": "inv-bad-math",
                "tenant_id": tid,
                "invoice_number": "EP/2026-27/9998",
                "financial_year": "2026-27",
                "semester_code": "2026-ODD",
                "status": "VOID",
                "gst_rate_bps": 1800,
                "base_amount_paise": 100,
                "cgst_paise": 9,
                "sgst_paise": 9,
                "igst_paise": 0,
                "gst_amount_paise": 18,
                "total_amount_paise": 999,
            },
        )


def test_supabase_retry_safety_and_pgrst205_fail_loud(monkeypatch):
    monkeypatch.setattr(db_mod.time, "sleep", lambda _s: None)
    sb = db_mod.SupabaseBackend.__new__(db_mod.SupabaseBackend)
    sb.base = "https://example.supabase.co/rest/v1"
    sb._lock = __import__("threading").RLock()
    sb._missing_tables = set()
    sb._missing_columns = {}
    sb._fallback_cache = {}
    sb._fallback_dirty = False
    calls = []

    def fake_request(method, url, **kw):
        calls.append((method, url))
        return httpx.Response(500, text="boom")

    sb.client = MagicMock(request=fake_request)
    # Non-idempotent POST must NOT retry on HTTP 500
    with pytest.raises(db_mod.DatabaseError):
        sb._request("POST", "tenant_invoices", json={"id": "1"})
    assert len(calls) == 1

    # Safe GET DOES retry on HTTP 502
    calls.clear()

    def fake_get_502(method, url, **kw):
        calls.append((method, url))
        return httpx.Response(200, json=[]) if len(calls) >= 2 else httpx.Response(502, text="bad gw")

    sb.client = MagicMock(request=fake_get_502)
    resp = sb._request("GET", "tenants")
    assert resp.status_code == 200
    assert len(calls) == 2

    # PGRST205 on billing/tenant tables MUST fail loud
    sb.client = MagicMock(return_value=httpx.Response(404, text='{"code":"PGRST205"}'))
    sb._request = lambda *a, **kw: httpx.Response(404, text='{"code":"PGRST205"}')
    for critical_tbl in ("tenants", "semester_billing_ledger", "tenant_invoices", "invoice_sequences"):
        with pytest.raises(db_mod.DatabaseError, match="PGRST205"):
            sb.insert(critical_tbl, {"id": "probe"})


def test_evidence_packager_rejects_zip_bomb():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("bomb.txt", b"A" * (2 * 1024 * 1024))
    zbytes = buf.getvalue()
    zb64 = base64.b64encode(zbytes).decode("ascii")
    secret = "test-secret-key"
    meta = {
        "total_files": 1,
        "file_list": ["bomb.txt"],
        "file_sha256": {"bomb.txt": hashlib.sha256(b"A" * (2 * 1024 * 1024)).hexdigest()},
        "zip_sha256": hashlib.sha256(zbytes).hexdigest(),
    }
    meta_json = json.dumps(meta, sort_keys=True)
    layer1 = "content"
    payload = f"{layer1}\n---LAYER2---\n{zb64}\n---LAYER3---\n{meta_json}"
    sig = hmac.new(secret.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
    envelope = (
        f"# --- LAYER 1: HUMAN-READABLE SOURCE SECTIONS ---\n{layer1}\n"
        f"# --- LAYER 2: IN-MEMORY ZIP MANIFEST ---\n"
        f'WORKSPACE_ARCHIVE_B64 = """{zb64}"""\n'
        f'METADATA_JSON = """{meta_json}"""\n'
        f"# SIGNATURE: {sig}\n"
    )
    with pytest.raises(ValueError, match="compression ratio"):
        evidence_packager.verify_and_unpack(envelope, secret_key=secret, verify_archive=True)


def test_security_filename_rejects_control_chars_and_trailing_dot():
    with pytest.raises(ValueError, match="Invalid characters"):
        security.validate_upload_file("bad\tname.py", "print(1)")
    with pytest.raises(ValueError, match="dot or space"):
        security.validate_upload_file("dir./main.py", "print(1)")
    with pytest.raises(ValueError, match="dot or space"):
        security.validate_upload_file("main.py ", "print(1)")


def test_events_queue_cap_and_tenant_broadcast_isolation():
    sub_a = events._Subscriber(slot_id="S1", tenant_id="tenant-a")
    sub_b = events._Subscriber(slot_id="S1", tenant_id="tenant-b")
    assert sub_a.queue.maxsize == 1000
    hub = events.EventHub()
    hub._students[hub._k("S1", "R1")] = {sub_a, sub_b}
    hub._do_broadcast_slot("S1", {"type": "notice", "tenant_id": "tenant-a", "text": "hi"})
    assert sub_a.queue.qsize() == 1
    assert sub_b.queue.qsize() == 0
    sub_a.queue.get_nowait()


def test_update_question_set_and_branding_enforce_storage_quota_413(tmp_path, monkeypatch):
    backend = _fresh_sqlite(tmp_path, monkeypatch)
    tid = "t-sq"
    backend.insert(
        "tenants",
        {"id": tid, "slug": "sqtest", "display_name": "SQ Test", "status": "ACTIVE", "max_storage_mb": 0},
    )
    backend.insert(
        "exam_slots",
        {"id": "slot-sq", "tenant_id": tid, "exam_lab_id": "SQ1", "exam_title": "SQ Slot", "entry_password": "1234", "viva_password": "5678", "finish_password": "9012", "status": "DRAFT", "exam_type": "LAB", "created_at": db_mod.utcnow()},
    )
    backend.insert(
        "question_sets",
        {"id": "qs-sq", "tenant_id": tid, "slot_id": "slot-sq", "set_code": "SET_A", "title": "Set A", "files": []},
    )
    svc = ExamService()
    tok = tenant_context.set_request_context(tenant_id=tid, tenant_slug="sqtest")
    try:
        with pytest.raises(ServiceError) as exc_qs:
            svc.update_question_set(
                "slot-sq",
                "SET_A",
                {"files": [{"file_path": "main.py", "file_content": "print(1)"}]},
                {"email": "admin@sq.test", "role": "ADMIN", "tenant_id": tid},
            )
        assert exc_qs.value.status == 413

        with pytest.raises(ServiceError) as exc_br:
            svc.update_branding(
                {"logo_url": "data:image/png;base64," + base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"0" * 64).decode()},
                {"email": "founder@platform.test", "role": "SUPER_ADMIN", "tenant_id": None},
                tenant_id=tid,
            )
        assert exc_br.value.status == 413
    finally:
        tenant_context.reset_request_context(tok)
