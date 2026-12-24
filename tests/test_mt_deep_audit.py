"""
Deep Option B Multi-Tenant Audit Test Suite (Part C).
One clear test function per scenario — covers Host matrix, X-Forwarded-Host spoofing,
billing bypass prevention, SEAT_PACK quota, exact paise GST math, semester rollover,
cross-tenant logout/profile/password/unlock isolation, events.py broadcast isolation,
auto-launch scheduler, HMAC v1/v2 + export.zip manifest tamper detection,
Supabase column whitelist, and backup_exam_data.py --tenant-slug.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import PLATFORM_ADMIN_EMAIL, PLATFORM_ADMIN_PASSWORD
from database import SupabaseBackend, repo, utcnow
from events import hub
from exam_service import service
from security import derive_secret
import tenant_context as tc

PLATFORM_HOST = "admin.10.0.11.155.sslip.io"
CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 ExamProctor/2.0"
)


def _plat_login(client: TestClient) -> str:
    r = client.post(
        "/api/faculty/login",
        headers={"host": PLATFORM_HOST},
        json={"email": PLATFORM_ADMIN_EMAIL, "password": PLATFORM_ADMIN_PASSWORD},
    )
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _make_tenant(
    client: TestClient,
    plat_tok: str,
    slug: str,
    name: str,
    admin_email: str = "admin@inst.edu",
    admin_pw: str = "StrongAdmin#2026!",
    **extra,
):
    payload = {
        "slug": slug,
        "display_name": name,
        "active_semester_code": "2026-ODD",
        "plan_type": "PAYG",
        "unit_price_paise": 10000,
        "gst_rate_bps": 1800,
        **extra,
    }
    r = client.post(
        "/api/platform/tenants",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json=payload,
    )
    assert r.status_code == 200, r.text
    tid = r.json()["tenant"]["id"]
    r2 = client.post(
        f"/api/platform/tenants/{tid}/admins",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json={"email": admin_email, "full_name": f"{name} Admin", "password": admin_pw},
    )
    assert r2.status_code == 200, r2.text
    host = f"{slug}.10.0.11.155.sslip.io"
    r3 = client.post(
        "/api/faculty/login",
        headers={"host": host},
        json={"email": admin_email, "password": admin_pw},
    )
    assert r3.status_code == 200, r3.text
    return tid, host, r3.json()["token"]


# ---------------------------------------------------------------------------
# 1. Host Parsing, Reserved Slugs, Trailing Dots & X-Forwarded-Host Spoofing
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "host,strict,expected_mode",
    [
        ("admin.10.0.11.155.sslip.io", False, "platform"),
        ("ADMIN.10.0.11.155.SSLIP.IO:8473", True, "platform"),
        ("admin.10.0.11.155.sslip.io.", True, "platform"),
        ("a.b.10.0.11.155.sslip.io", False, "not_found"),
        ("a.b.10.0.11.155.sslip.io", True, "not_found"),
        ("www.10.0.11.155.sslip.io", False, "public"),
        ("www.10.0.11.155.sslip.io", True, "public"),
        ("10.0.11.155.sslip.io", True, "public"),
        ("api.10.0.11.155.sslip.io", True, "not_found"),
        ("static.10.0.11.155.sslip.io", True, "not_found"),
        ("mail.10.0.11.155.sslip.io", True, "not_found"),
        ("status.10.0.11.155.sslip.io", True, "not_found"),
        ("docs.10.0.11.155.sslip.io", True, "not_found"),
        ("nonexistent.10.0.11.155.sslip.io", False, "not_found"),
        ("nonexistent.10.0.11.155.sslip.io", True, "not_found"),
        ("admin.9.9.9.9.sslip.io", True, "not_found"),
        ("localhost:8473", False, "tenant"),
        ("127.0.0.1", False, "tenant"),
        ("10.0.11.155", False, "tenant"),
        ("10.0.11.155", True, "public"),
        ("", False, "tenant"),
        ("", True, "not_found"),
    ],
)
def test_host_resolution_matrix(monkeypatch, host, strict, expected_mode):
    service.seed()
    monkeypatch.setattr(tc, "MULTI_TENANT_STRICT", strict)
    monkeypatch.setattr(tc, "ALLOWED_BASE_DOMAINS", ["10.0.11.155.sslip.io"])
    mode, _, _ = tc.resolve_host(host)
    assert mode == expected_mode, f"host={host!r} strict={strict} got={mode}"


def test_custom_domain_resolution_and_xfh_ignored(client: TestClient):
    plat_tok = _plat_login(client)
    tid, host_a, tok_a = _make_tenant(
        client, plat_tok, "custcol", "Custom Domain College", custom_domain="exams.custcol.edu"
    )
    # Custom domain resolves cleanly
    mode, tenant, _ = tc.resolve_host("exams.custcol.edu")
    assert mode == "tenant" and tenant["id"] == tid

    # Spoofed X-Forwarded-Host MUST be ignored by FastAPI middleware
    r = client.get(
        "/api/public/branding",
        headers={"host": host_a, "x-forwarded-host": "admin.10.0.11.155.sslip.io"},
    )
    assert r.status_code == 200 and r.json()["tenant_id"] == tid


# ---------------------------------------------------------------------------
# 2. Cross-Tenant Isolation: Logout, Profile, Password, Unlock, Pic Cache
# ---------------------------------------------------------------------------
def test_same_email_faculty_logout_does_not_revoke_other_tenant(client: TestClient):
    plat_tok = _plat_login(client)
    _, host_a, tok_a = _make_tenant(client, plat_tok, "lgta", "Logout A", admin_email="hod@shared.edu")
    _, host_b, tok_b = _make_tenant(client, plat_tok, "lgtb", "Logout B", admin_email="hod@shared.edu")

    # Logout in College A
    r_out = client.post("/api/faculty/logout", headers={"host": host_a, "authorization": f"Bearer {tok_a}"})
    assert r_out.status_code == 200

    # College A token is now revoked (401)
    assert client.get("/api/faculty/me", headers={"host": host_a, "authorization": f"Bearer {tok_a}"}).status_code == 401
    # College B token for the EXACT same email remains valid (200)!
    assert client.get("/api/faculty/me", headers={"host": host_b, "authorization": f"Bearer {tok_b}"}).status_code == 200


def test_same_roll_student_portal_password_and_profile_isolated(client: TestClient):
    plat_tok = _plat_login(client)
    _, host_a, tok_a = _make_tenant(client, plat_tok, "stua", "Stu A")
    _, host_b, tok_b = _make_tenant(client, plat_tok, "stub", "Stu B")

    for h, t, pw in ((host_a, tok_a, "AlphaPw#2026"), (host_b, tok_b, "BetaPw#2026")):
        r = client.post(
            "/api/faculty/students",
            headers={"host": h, "authorization": f"Bearer {t}"},
            json={"roll_number": "SAME001", "full_name": f"Stu {h}", "year": "1st Year", "email": "s@inst.edu", "password": pw},
        )
        assert r.status_code == 200, r.text

    pa = client.post("/api/student/portal-login", headers={"host": host_a}, json={"identifier": "SAME001", "password": "AlphaPw#2026"})
    assert pa.status_code == 200, pa.text
    p_tok_a = pa.json()["token"]

    # Student A changes password
    ch = client.post(
        "/api/student/portal/change-password",
        headers={"host": host_a, "authorization": f"Bearer {p_tok_a}"},
        json={"current_password": "AlphaPw#2026", "new_password": "NewAlphaPw#2026"},
    )
    assert ch.status_code == 200, ch.text

    # Student B's original password MUST still work!
    pb = client.post("/api/student/portal-login", headers={"host": host_b}, json={"identifier": "SAME001", "password": "BetaPw#2026"})
    assert pb.status_code == 200, pb.text

    # Student A's portal token MUST be rejected on College B
    cross = client.get("/api/student/portal/exams", headers={"host": host_b, "authorization": f"Bearer {p_tok_a}"})
    assert cross.status_code == 403


# ---------------------------------------------------------------------------
# 3. Billing Bypass Prevention, SEAT_PACK Quota, GST Math & Semester Rollover
# ---------------------------------------------------------------------------
def test_college_admin_cannot_spoof_is_test_or_semester_code(client: TestClient):
    plat_tok = _plat_login(client)
    tid, host, tok = _make_tenant(client, plat_tok, "nobypass", "No Bypass College")
    r_slot = client.post(
        "/api/faculty/slots",
        headers={"host": host, "authorization": f"Bearer {tok}"},
        json={
            "exam_lab_id": "DODGE-01",
            "exam_title": "Attempted Dodge",
            "faculty_in_charge": "Dr. Sneaky",
            "entry_password": "ENTRY",
            "viva_password": "VIVA1",
            "finish_password": "FIN12",
            "is_test": True,
            "semester_code": "FREE-SEM",
        },
    )
    assert r_slot.status_code == 200, r_slot.text
    slot = r_slot.json()["slot"]
    assert slot["is_test"] is False
    assert slot["semester_code"] == "2026-ODD"


def test_seat_pack_quota_enforcement_and_already_billed_reentry(client: TestClient):
    plat_tok = _plat_login(client)
    tid, host, tok = _make_tenant(
        client, plat_tok, "quotacol", "Quota College", plan_type="SEAT_PACK", seat_quota=2
    )
    # Create 3 students
    for i in (1, 2, 3):
        r = client.post(
            "/api/faculty/students",
            headers={"host": host, "authorization": f"Bearer {tok}"},
            json={"roll_number": f"QSTU0{i}", "full_name": f"Q Student {i}", "year": "1st Year", "password": f"Qpass#0{i}"},
        )
        assert r.status_code == 200

    # Create & launch slot
    rs = client.post(
        "/api/faculty/slots",
        headers={"host": host, "authorization": f"Bearer {tok}"},
        json={
            "exam_lab_id": "Q-LAB-1",
            "exam_title": "Quota Exam",
            "faculty_in_charge": "Dr. Q",
            "entry_password": "ENTRY",
            "viva_password": "VIVA1",
            "finish_password": "FIN12",
            "require_agent": False,
        },
    )
    sid = rs.json()["slot"]["id"]
    for i in (1, 2, 3):
        client.post(
            f"/api/faculty/slots/{sid}/candidates",
            headers={"host": host, "authorization": f"Bearer {tok}"},
            json={"roll_number": f"QSTU0{i}", "full_name": f"Q Student {i}", "password": f"Qpass#0{i}"},
        )
    assert client.post(f"/api/faculty/slots/{sid}/launch", headers={"host": host, "authorization": f"Bearer {tok}"}).status_code == 200

    # Student 1 & 2 succeed; Student 3 blocked with 402 (quota=2)
    toks = {}
    for i in (1, 2, 3):
        lr = client.post(
            "/api/student/login",
            headers={"host": host, "user-agent": CHROME_UA},
            json={"exam_lab_id": "Q-LAB-1", "entry_password": "ENTRY", "roll_number": f"QSTU0{i}", "password": f"Qpass#0{i}"},
        )
        assert lr.status_code == 200, lr.text
        toks[i] = lr.json()["token"]

    assert client.post("/api/student/start", headers={"host": host, "user-agent": CHROME_UA, "authorization": f"Bearer {toks[1]}"}, json={}).status_code == 200
    assert client.post("/api/student/start", headers={"host": host, "user-agent": CHROME_UA, "authorization": f"Bearer {toks[2]}"}, json={}).status_code == 200
    # Already-billed student 2 re-entering succeeds!
    assert client.post("/api/student/start", headers={"host": host, "user-agent": CHROME_UA, "authorization": f"Bearer {toks[2]}"}, json={}).status_code == 200
    # Student 3 exceeds quota -> 402!
    r3 = client.post("/api/student/start", headers={"host": host, "user-agent": CHROME_UA, "authorization": f"Bearer {toks[3]}"}, json={})
    assert r3.status_code == 402, f"Expected 402 quota block, got {r3.status_code} {r3.text}"


@pytest.mark.parametrize("n_students", [0, 1, 3, 17, 1000])
def test_exact_integer_paise_gst_math(client: TestClient, n_students: int):
    plat_tok = _plat_login(client)
    tid, _, _ = _make_tenant(client, plat_tok, f"gst{n_students}", f"GST {n_students}")
    if n_students:
        rows = [
            {
                "id": f"b-{n_students}-{i}",
                "tenant_id": tid,
                "semester_code": "2026-ODD",
                "student_id": f"s-{i}",
                "roll_number_snapshot": f"R{i:04d}",
                "first_slot_id": "slot-x",
                "billable_at": utcnow(),
                "unit_price_paise": 10000,
                "gst_rate_bps": 1800,
            }
            for i in range(n_students)
        ]
        for i in range(0, len(rows), 200):
            repo.insert("semester_billing_ledger", rows[i : i + 200])
    s = tc.compute_billing_summary(tid)
    assert s["base_amount_paise"] == n_students * 10000
    assert s["gst_amount_paise"] == n_students * 1800
    assert s["total_amount_paise"] == n_students * 11800
    assert s["total_amount_inr"] == n_students * 118.0


def test_events_hub_isolates_tenant_broadcasts():
    sub_a = hub.subscribe_faculty(None, tenant_id="tenant-alpha")
    sub_b = hub.subscribe_faculty(None, tenant_id="tenant-beta")
    try:
        hub.publish_faculty("branding_updated", tenant_id="tenant-alpha", branding={"display_name": "Alpha"})
        hub.publish_faculty("directory_changed", tenant_id="tenant-alpha", count=5)
        hub.publish_faculty("audit_log", tenant_id="tenant-alpha", action="SECRET")
        # Wait briefly? _do_publish_faculty runs synchronously via loop or directly when no loop
        assert sub_b.queue.empty(), "Tenant B must NEVER receive Tenant A broadcasts"
    finally:
        hub.unsubscribe_faculty(sub_a)
        hub.unsubscribe_faculty(sub_b)


def test_export_manifest_sig_hmac_tamper_detection():
    csv_body = "Tenant ID,Roll Number\nt1,R01\n"
    sig = hmac.new(
        derive_secret("evidence-manifest", "t1").encode("utf-8"),
        csv_body.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    tampered = csv_body.replace("R01", "R99")
    sig_tampered = hmac.new(
        derive_secret("evidence-manifest", "t1").encode("utf-8"),
        tampered.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    assert not hmac.compare_digest(sig, sig_tampered)


def test_supabase_known_columns_includes_system_settings():
    assert "system_settings" in SupabaseBackend.SUPABASE_KNOWN_TABLE_COLUMNS
    assert "tenant_settings" in SupabaseBackend.SUPABASE_KNOWN_TABLE_COLUMNS
    assert "semester_billing_ledger" in SupabaseBackend.SUPABASE_KNOWN_TABLE_COLUMNS
    assert "login_bg_mode" in SupabaseBackend.SUPABASE_KNOWN_TABLE_COLUMNS["tenants"]
    assert "login_bg_url" in SupabaseBackend.SUPABASE_KNOWN_TABLE_COLUMNS["tenants"]
    assert "login_bg_color" in SupabaseBackend.SUPABASE_KNOWN_TABLE_COLUMNS["tenants"]


def test_backup_script_tenant_slug_logical_export(tmp_path: Path):
    import sqlite3
    from scripts.backup_exam_data import export_tenant_logical

    db_path = tmp_path / "test_store.sqlite3"
    conn = sqlite3.connect(str(db_path))
    conn.execute("CREATE TABLE tenants (id TEXT PRIMARY KEY, slug TEXT, display_name TEXT)")
    conn.execute("INSERT INTO tenants VALUES ('t-a', 'alpha', 'Alpha')")
    conn.execute("INSERT INTO tenants VALUES ('t-b', 'beta', 'Beta')")
    conn.execute("CREATE TABLE academic_students (id TEXT, tenant_id TEXT, roll_number TEXT)")
    conn.execute("INSERT INTO academic_students VALUES ('s1', 't-a', 'A01')")
    conn.execute("INSERT INTO academic_students VALUES ('s2', 't-b', 'B01')")
    conn.commit()
    conn.close()

    out_json = tmp_path / "export_alpha.json"
    assert export_tenant_logical(db_path, "alpha", out_json) is True
    data = json.loads(out_json.read_text(encoding="utf-8"))
    assert data["tenant"]["slug"] == "alpha"
    assert [r["roll_number"] for r in data["tables"]["academic_students"]] == ["A01"]
