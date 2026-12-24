"""
Comprehensive Option B multi-tenant SaaS verification suite (Phases 2, 3, and 4).
Runs strictly against isolated temporary SQLite DBs — never touches live Docker or Supabase.
"""

from __future__ import annotations

import base64
import io
import os
import sys
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from database import DatabaseError, repo
from evidence_packager import package_draft_files, verify_and_unpack
from polyglot_sandbox import _manifest_path, workspace_dir
from security import agent_key
from snapshot_manager import snapshot_manager
from sql_engines import _names as sql_names
import tenant_context as tc

PLATFORM_HOST = "admin.10.0.11.155.sslip.io"
COL_A_HOST = "collegea.10.0.11.155.sslip.io"
COL_B_HOST = "collegeb.10.0.11.155.sslip.io"

PLATFORM_EMAIL = os.environ.get("PLATFORM_ADMIN_EMAIL", "founder@examproctor.local")
PLATFORM_PW = os.environ.get("PLATFORM_ADMIN_PASSWORD", "FounderStrong#2026!")

PNG_1X1_DATA_URL = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)

CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36 ExamProctor/2.0"
)


def _ensure_platform_admin(client: TestClient) -> str:
    import main as _main
    from config import PLATFORM_ADMIN_EMAIL, PLATFORM_ADMIN_PASSWORD

    # Seed platform SUPER_ADMIN credentials if test env differed from default
    email = PLATFORM_ADMIN_EMAIL.strip().lower()
    pw = PLATFORM_ADMIN_PASSWORD
    res = client.post(
        "/api/faculty/login",
        headers={"host": PLATFORM_HOST},
        json={"email": email, "password": pw},
    )
    assert res.status_code == 200, f"Platform login failed: {res.status_code} {res.text}"
    return res.json()["token"]


def _create_tenant_and_admin(
    client: TestClient,
    plat_tok: str,
    slug: str,
    display_name: str,
    admin_email: str,
    admin_pw: str = "CollegeAdmin#2026!",
    is_sandbox: bool = False,
):
    r = client.post(
        "/api/platform/tenants",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json={
            "slug": slug,
            "display_name": display_name,
            "active_semester_code": "2026-ODD",
            "plan_type": "PAYG",
            "unit_price_paise": 10000,
            "gst_rate_bps": 1800,
            "is_sandbox": is_sandbox,
        },
    )
    assert r.status_code in (200, 201), r.text
    tid = r.json()["tenant"]["id"]

    r2 = client.post(
        f"/api/platform/tenants/{tid}/admins",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json={
            "email": admin_email,
            "full_name": f"{display_name} Admin",
            "password": admin_pw,
        },
    )
    assert r2.status_code in (200, 201), r2.text

    host = f"{slug}.10.0.11.155.sslip.io"
    r3 = client.post(
        "/api/faculty/login",
        headers={"host": host},
        json={"email": admin_email, "password": admin_pw},
    )
    assert r3.status_code == 200, r3.text
    return tid, host, r3.json()["token"]


def test_host_resolution_and_strict_mode(monkeypatch):
    # Ensure default tenant exists
    import main  # noqa: F401
    from exam_service import service

    service.seed()
    monkeypatch.setattr(tc, "ALLOWED_BASE_DOMAINS", ["10.0.11.155.sslip.io"])
    monkeypatch.setattr(tc, "MULTI_TENANT_STRICT", False)

    mode, tenant, _ = tc.resolve_host(PLATFORM_HOST)
    assert mode == "platform" and tenant is None

    mode_def, t_def, _ = tc.resolve_host("localhost:8473")
    assert mode_def == "tenant" and t_def["slug"] == "default"

    mode_res, _, _ = tc.resolve_host("www.10.0.11.155.sslip.io")
    assert mode_res == "public"

    mode_bare, _, _ = tc.resolve_host("10.0.11.155.sslip.io")
    assert mode_bare == "public"

    mode_nested, _, _ = tc.resolve_host("a.b.10.0.11.155.sslip.io")
    assert mode_nested == "not_found"

    monkeypatch.setattr(tc, "MULTI_TENANT_STRICT", True)
    mode_unknown, _, _ = tc.resolve_host("evil.example.com")
    assert mode_unknown == "not_found"
    mode_local_strict, _, _ = tc.resolve_host("localhost")
    assert mode_local_strict == "public"


def test_namespace_helpers_do_not_collide():
    n1 = sql_names("slot-1", "ROLL01", tenant_id="tenant-a")
    n2 = sql_names("slot-1", "ROLL01", tenant_id="tenant-b")
    assert n1 != n2

    assert "tenant-a" in str(workspace_dir("slot-1", "ROLL01", tenant_id="tenant-a"))
    assert "tenant-b" in str(workspace_dir("slot-1", "ROLL01", tenant_id="tenant-b"))
    assert "tenant-a" in str(_manifest_path("slot-1", "ROLL01", tenant_id="tenant-a"))

    sd_a = snapshot_manager.get_snapshot_dir("slot-1", "ROLL01", tenant_id="tenant-a")
    sd_b = snapshot_manager.get_snapshot_dir("slot-1", "ROLL01", tenant_id="tenant-b")
    assert sd_a != sd_b

    assert agent_key("slot-1", "ROLL01", tenant_id="tenant-a") != agent_key(
        "slot-1", "ROLL01", tenant_id="tenant-b"
    )


def test_full_option_b_isolation_rbac_branding_billing_and_support_view(client: TestClient):
    plat_tok = _ensure_platform_admin(client)

    # 1. Public /api/health hides internals; /api/platform/health shows full diagnostics
    h_pub = client.get("/api/health", headers={"host": COL_A_HOST if False else "localhost"})
    assert h_pub.status_code == 200
    body_pub = h_pub.json()
    assert body_pub["status"] == "ok"
    assert "database" not in body_pub
    assert "dropped_events" not in body_pub

    h_plat = client.get(
        "/api/platform/health",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
    )
    assert h_plat.status_code == 200
    assert "database" in h_plat.json()

    # 2. Provision two colleges with the SAME admin email, roll numbers, subjects, and exam lab IDs
    shared_admin_email = "controller@college.edu"
    tid_a, host_a, tok_a = _create_tenant_and_admin(
        client, plat_tok, "collegea", "College Alpha", shared_admin_email
    )
    tid_b, host_b, tok_b = _create_tenant_and_admin(
        client, plat_tok, "collegeb", "College Beta", shared_admin_email
    )
    assert tid_a != tid_b

    # 3. Cross-tenant token rejection
    r_cross = client.get(
        "/api/faculty/dashboard",
        headers={"host": host_b, "authorization": f"Bearer {tok_a}"},
    )
    assert r_cross.status_code == 403

    r_plat_deny = client.get(
        "/api/platform/tenants",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
    )
    assert r_plat_deny.status_code == 403

    # College ADMIN blocked from system health and SUPER_ADMIN role creation
    r_sys = client.get(
        "/api/faculty/system",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
    )
    assert r_sys.status_code == 403

    r_esc = client.post(
        "/api/faculty/users",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
        json={
            "email": "hack@college.edu",
            "full_name": "Evil Admin",
            "password": "StrongPassword#2026!",
            "role": "SUPER_ADMIN",
        },
    )
    assert r_esc.status_code == 403

    # 4. Duplicate subject_code, student roll_number, and exam_lab_id across tenants
    for host, tok, label in ((host_a, tok_a, "Alpha"), (host_b, tok_b, "Beta")):
        rs = client.post(
            "/api/faculty/subjects",
            headers={"host": host, "authorization": f"Bearer {tok}"},
            json={"subject_code": "CS101", "subject_name": f"Intro CS {label}", "department": "CSE"},
        )
        assert rs.status_code == 200, rs.text

        rst = client.post(
            "/api/faculty/students",
            headers={"host": host, "authorization": f"Bearer {tok}"},
            json={
                "roll_number": "ROLL2026001",
                "full_name": f"Alice {label}",
                "year": "1st Year",
                "department": "CSE",
                "password": f"Pass{label}#2026",
            },
        )
        assert rst.status_code == 200, rst.text
        assert rst.json()["initial_password"] == f"Pass{label}#2026"
        assert "password_plain" not in rst.json()["student"]

    # Confirm College A's student directory does NOT contain College B's student
    list_a = client.get(
        "/api/faculty/students",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
    ).json()["students"]
    assert [s["full_name"] for s in list_a if s["roll_number"] == "ROLL2026001"] == ["Alice Alpha"]

    # 5. Per-tenant branding & login background lockdown + validation
    def_brand_a = client.get("/api/public/branding", headers={"host": host_a})
    assert def_brand_a.status_code == 200
    assert def_brand_a.json()["login_bg_mode"] == "default"
    assert "default-src 'none'" in def_brand_a.headers.get("content-security-policy", "")

    # College ADMIN gets 403 trying to edit branding or login background
    r_b_deny = client.put(
        "/api/faculty/settings/branding",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
        json={"display_name": "Hacked", "login_bg_mode": "color", "login_bg_color": "#112233"},
    )
    assert r_b_deny.status_code == 403

    # SUPER_ADMIN rejects SVG & bad hex
    r_svg = client.put(
        f"/api/platform/tenants/{tid_a}/branding",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json={"login_bg_mode": "image", "login_bg_url": "data:image/svg+xml;base64,PHN2Zz4="},
    )
    assert r_svg.status_code == 400

    r_hex = client.put(
        f"/api/platform/tenants/{tid_a}/branding",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json={"login_bg_mode": "color", "login_bg_color": "red"},
    )
    assert r_hex.status_code == 400

    # SUPER_ADMIN sets valid PNG image background on College A
    r_img = client.put(
        f"/api/platform/tenants/{tid_a}/branding",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json={
            "display_name": "Alpha Institute",
            "login_bg_mode": "image",
            "login_bg_url": PNG_1X1_DATA_URL,
            "theme_colors": {"primary": "#1E40AF"},
        },
    )
    assert r_img.status_code == 200, r_img.text
    assert r_img.json()["login_bg_mode"] == "image"

    # Tenant A sees custom image; Tenant B remains completely untouched ('default')
    ba = client.get("/api/public/branding", headers={"host": host_a}).json()
    bb = client.get("/api/public/branding", headers={"host": host_b}).json()
    assert ba["login_bg_mode"] == "image" and ba["login_bg_url"] == PNG_1X1_DATA_URL
    assert bb["login_bg_mode"] == "default" and not bb["login_bg_url"]

    # Reset College A to default
    r_rst = client.put(
        f"/api/platform/tenants/{tid_a}/branding",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json={"login_bg_mode": "default", "login_bg_url": ""},
    )
    assert r_rst.status_code == 200 and r_rst.json()["login_bg_mode"] == "default"

    # 6. Audited Read-Only Support View
    r_sv_get = client.get(
        "/api/faculty/students",
        headers={
            "host": PLATFORM_HOST,
            "authorization": f"Bearer {plat_tok}",
            "X-Support-Tenant-Id": tid_a,
        },
    )
    assert r_sv_get.status_code == 200
    assert any(s["full_name"] == "Alice Alpha" for s in r_sv_get.json()["students"])

    # Mutating call under Support View MUST return 403
    r_sv_mut = client.post(
        "/api/faculty/students",
        headers={
            "host": PLATFORM_HOST,
            "authorization": f"Bearer {plat_tok}",
            "X-Support-Tenant-Id": tid_a,
        },
        json={"roll_number": "SVBLOCK01", "full_name": "Should Fail"},
    )
    assert r_sv_mut.status_code == 403

    # Verify audit log recorded support_view_tenant_id
    plat_aud = client.get(
        "/api/platform/audit?limit=100",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
    ).json()["audit"]
    assert any(
        a.get("action") == "SUPPORT_VIEW_READ" and a.get("support_view_tenant_id") == tid_a
        for a in plat_aud
    )

    # 7. Immutable Billing Ledger & Soft-Archive Revenue Protection
    r_slot = client.post(
        "/api/faculty/slots",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
        json={
            "exam_lab_id": "LAB-MT-101",
            "exam_title": "Alpha Midterm",
            "subject_code": "CS101",
            "subject_name": "Intro CS Alpha",
            "faculty_in_charge": "Dr. Alpha",
            "entry_password": "ENTRY",
            "viva_password": "VIVA1",
            "finish_password": "FIN12",
            "duration_mins": 60,
            "require_agent": False,
        },
    )
    assert r_slot.status_code == 200, r_slot.text
    slot_a_id = r_slot.json()["slot"]["id"]

    # Create a separate slot in College B with the exact SAME exam_lab_id!
    r_slot_b = client.post(
        "/api/faculty/slots",
        headers={"host": host_b, "authorization": f"Bearer {tok_b}"},
        json={
            "exam_lab_id": "LAB-MT-101",
            "exam_title": "Beta Midterm",
            "subject_code": "CS101",
            "subject_name": "Intro CS Beta",
            "faculty_in_charge": "Dr. Beta",
            "entry_password": "ENTRY",
            "viva_password": "VIVA1",
            "finish_password": "FIN12",
            "duration_mins": 60,
            "require_agent": False,
        },
    )
    assert r_slot_b.status_code == 200, r_slot_b.text

    # Add an unused typo student and verify hard delete works
    r_typo = client.post(
        "/api/faculty/students",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
        json={"roll_number": "TYPO001", "full_name": "Typo Student", "year": "1st Year", "password": "TempPassword#1"},
    )
    assert r_typo.status_code == 200, r_typo.text
    r_del_typo = client.delete(
        "/api/faculty/students/TYPO001",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
    )
    assert r_del_typo.status_code == 200 and r_del_typo.json()["archived"] is False

    # Enroll ROLL2026001 into slot_a, launch slot, login student, start exam twice -> billed ONCE
    enr = client.post(
        f"/api/faculty/slots/{slot_a_id}/candidates",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
        json={"roll_number": "ROLL2026001", "full_name": "Alice Alpha", "password": "PassAlpha#2026"},
    )
    assert enr.status_code == 200, enr.text

    launch = client.post(
        f"/api/faculty/slots/{slot_a_id}/launch",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
    )
    assert launch.status_code == 200, launch.text

    s_login = client.post(
        "/api/student/login",
        headers={"host": host_a, "user-agent": CHROME_UA},
        json={
            "exam_lab_id": "LAB-MT-101",
            "entry_password": "ENTRY",
            "roll_number": "ROLL2026001",
            "password": "PassAlpha#2026",
        },
    )
    assert s_login.status_code == 200, s_login.text
    s_tok = s_login.json()["token"]

    # College B token/host cannot use College A's student token
    s_cross = client.get(
        "/api/student/state",
        headers={"host": host_b, "user-agent": CHROME_UA, "authorization": f"Bearer {s_tok}"},
    )
    assert s_cross.status_code == 403

    # Start exam twice -> idempotent single billing row
    st1 = client.post(
        "/api/student/start",
        headers={"host": host_a, "user-agent": CHROME_UA, "authorization": f"Bearer {s_tok}"},
        json={},
    )
    assert st1.status_code == 200, st1.text
    st2 = client.post(
        "/api/student/start",
        headers={"host": host_a, "user-agent": CHROME_UA, "authorization": f"Bearer {s_tok}"},
        json={},
    )
    assert st2.status_code == 200

    # Billing summary: 1 student * INR 100 + 18% GST = INR 118.00
    bill_a = client.get(
        "/api/faculty/billing",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
    ).json()
    assert bill_a["billable_students"] == 1
    assert bill_a["base_amount_inr"] == 100.0
    assert bill_a["gst_amount_inr"] == 18.0
    assert bill_a["total_amount_inr"] == 118.0

    # SQLite immutability trigger blocks UPDATE/DELETE on semester_billing_ledger
    ledger_rows = repo.select("semester_billing_ledger", {"tenant_id": tid_a})
    assert len(ledger_rows) == 1
    with pytest.raises((DatabaseError, Exception)):
        repo.update("semester_billing_ledger", {"unit_price_paise": 0}, {"id": ledger_rows[0]["id"]})
    with pytest.raises((DatabaseError, Exception)):
        repo.delete("semester_billing_ledger", {"id": ledger_rows[0]["id"]})

    # Deleting enrolled/billed student soft-archives only; billing row persists!
    r_del_billed = client.delete(
        "/api/faculty/students/ROLL2026001",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
    )
    assert r_del_billed.status_code == 200 and r_del_billed.json()["archived"] is True
    assert len(repo.select("semester_billing_ledger", {"tenant_id": tid_a})) == 1

    # Conclude then delete started/billed slot -> soft-archives only; billing row persists!
    r_conclude = client.post(
        f"/api/faculty/slots/{slot_a_id}/complete",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
    )
    assert r_conclude.status_code == 200, r_conclude.text
    r_del_slot = client.delete(
        f"/api/faculty/slots/{slot_a_id}",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
    )
    assert r_del_slot.status_code == 200, r_del_slot.text
    assert len(repo.select("semester_billing_ledger", {"tenant_id": tid_a})) == 1

    # 8. READ_ONLY and SUSPENDED tenant status enforcement
    client.patch(
        f"/api/platform/tenants/{tid_a}",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json={"status": "READ_ONLY"},
    )
    r_ro_slot = client.post(
        "/api/faculty/slots",
        headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
        json={
            "exam_lab_id": "BLOCKED-RO",
            "exam_title": "Blocked",
            "faculty_in_charge": "Dr. A",
            "entry_password": "E1234",
            "viva_password": "V1234",
            "finish_password": "F1234",
        },
    )
    assert r_ro_slot.status_code == 403
    # Existing billing still readable
    assert (
        client.get(
            "/api/faculty/billing",
            headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
        ).status_code
        == 200
    )

    client.patch(
        f"/api/platform/tenants/{tid_a}",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json={"status": "SUSPENDED"},
    )
    assert (
        client.get(
            "/api/faculty/dashboard",
            headers={"host": host_a, "authorization": f"Bearer {tok_a}"},
        ).status_code
        == 403
    )
    assert client.get("/api/public/branding", headers={"host": host_a}).status_code == 200
    assert client.get("/api/health", headers={"host": host_a}).status_code == 200

    # 9. Evidence v2 HMAC sealing + cross-tenant verify-evidence rejection
    ev_pkg = package_draft_files(
        [{"file_path": "main.py", "file_content": "print('hi')"}],
        {
            "tenant_id": tid_a,
            "roll_number": "ROLL2026001",
            "student_name": "Alice Alpha",
            "exam_lab_id": "LAB-MT-101",
            "assigned_set": "SET_A",
            "submit_mode": "MANUAL",
        },
    )
    raw_ev = ev_pkg["raw_container"]
    ok_ev, meta_ev, cnt = verify_and_unpack(raw_ev)
    assert ok_ev and cnt == 1 and meta_ev["schema_version"] == 2 and meta_ev["tenant_id"] == tid_a

    # College B uploading College A's evidence bundle is rejected
    rv_b = client.post(
        "/api/faculty/verify-evidence",
        headers={"host": host_b, "authorization": f"Bearer {tok_b}"},
        files={"file": ("ev.py", io.BytesIO(raw_ev.encode("utf-8")), "text/plain")},
    )
    assert rv_b.status_code == 200
    assert rv_b.json()["valid"] is False

    # Platform SUPER_ADMIN in Support View CAN verify College A's bundle
    rv_plat = client.post(
        "/api/faculty/verify-evidence",
        headers={
            "host": PLATFORM_HOST,
            "authorization": f"Bearer {plat_tok}",
            "X-Support-Tenant-Id": tid_a,
        },
        files={"file": ("ev.py", io.BytesIO(raw_ev.encode("utf-8")), "text/plain")},
    )
    assert rv_plat.status_code == 200
    assert rv_plat.json()["valid"] is True
