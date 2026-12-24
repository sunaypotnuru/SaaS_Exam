import base64
import io
import zipfile
from pathlib import Path
import sys

import openpyxl
import pytest
from fastapi.testclient import TestClient

BACKEND_DIR = Path(__file__).resolve().parent.parent / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

PNG_1X1 = (
    "data:image/png;base64,"
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
)
PLATFORM_HOST = "admin.10.0.11.155.sslip.io"


@pytest.fixture()
def p12_ctx(client: TestClient):
    import config
    import main
    import tenant_context as tc

    with main._support_view_audit_lock:
        main._support_view_audit_ts.clear()
    tc.invalidate_tenant_cache()
    r_login = client.post(
        "/api/faculty/login",
        headers={"host": PLATFORM_HOST},
        json={"email": config.PLATFORM_ADMIN_EMAIL.strip().lower(), "password": config.PLATFORM_ADMIN_PASSWORD},
    )
    assert r_login.status_code == 200, r_login.text
    return client, r_login.json()["token"], config.PLATFORM_ADMIN_EMAIL.strip().lower(), config.PLATFORM_ADMIN_PASSWORD


def _create_college_and_admin(client, plat_tok, slug="p12alpha"):
    rt = client.post(
        "/api/platform/tenants",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json={"slug": slug, "display_name": "P12 Alpha College", "short_name": "P12", "active_semester_code": "2026-ODD"},
    )
    assert rt.status_code == 200, rt.text
    tid = rt.json()["tenant"]["id"]
    ra = client.post(
        f"/api/platform/tenants/{tid}/admins",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"},
        json={"email": f"admin@{slug}.edu", "full_name": "Alpha Admin", "password": "AlphaStrong#2026!"},
    )
    assert ra.status_code == 200, ra.text
    host = f"{slug}.10.0.11.155.sslip.io"
    rl = client.post(
        "/api/faculty/login",
        headers={"host": host},
        json={"email": f"admin@{slug}.edu", "password": "AlphaStrong#2026!"},
    )
    assert rl.status_code == 200, rl.text
    return tid, host, rl.json()["token"]


def test_platform_branding_isolation_and_xss_rejection(p12_ctx):
    client, plat_tok, _em, _pw = p12_ctx
    tid, col_host, _admin_tok = _create_college_and_admin(client, plat_tok, "p12brand")
    hdr = {"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"}

    assert client.put(
        "/api/platform/branding",
        headers=hdr,
        json={"logo_url": "data:image/svg+xml;base64,PHN2Zz48L3N2Zz4="},
    ).status_code == 400

    assert client.put(
        "/api/platform/branding",
        headers=hdr,
        json={"platform_name": "<script>alert(1)</script>"},
    ).status_code == 400

    r_ok = client.put(
        "/api/platform/branding",
        headers=hdr,
        json={
            "platform_name": "NovaExam",
            "console_subtitle": "Control HQ",
            "logo_url": PNG_1X1,
            "favicon_url": PNG_1X1,
        },
    )
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json()["branding"]["platform_name"] == "NovaExam"

    pb = client.get("/api/public/branding", headers={"host": PLATFORM_HOST}).json()
    assert pb["platform_name"] == "NovaExam"
    assert pb["console_subtitle"] == "Control HQ"
    assert pb["logo_url"] == PNG_1X1

    cb = client.get("/api/public/branding", headers={"host": col_host}).json()
    assert cb["display_name"] == "P12 Alpha College"
    assert cb["logo_url"] == ""
    assert "console_subtitle" not in cb

    assert client.post(
        f"/api/platform/tenants/{tid}/invoices",
        headers=hdr,
        json={"semester_code": "2026-ODD"},
    ).status_code == 400
    from database import repo
    repo.insert("semester_billing_ledger", {
        "id": f"led-p12-{tid}",
        "tenant_id": tid,
        "semester_code": "2026-ODD",
        "student_id": f"stu-p12-{tid}",
        "roll_number_snapshot": "P12001",
        "first_slot_id": "slot-p12",
        "unit_price_paise": 10000,
        "gst_rate_bps": 1800,
    })
    r_inv = client.post(
        f"/api/platform/tenants/{tid}/invoices",
        headers=hdr,
        json={"semester_code": "2026-ODD"},
    )
    assert r_inv.status_code == 201, r_inv.text
    inv_id = r_inv.json()["invoice"]["id"]
    r_print = client.get(f"/api/platform/invoices/{inv_id}/print", headers=hdr)
    assert r_print.status_code == 200
    assert "NovaExam" in r_print.text
    assert "Supplier &amp; Bank Details" in r_print.text
    assert "default-src 'none'" in r_print.headers.get("Content-Security-Policy", "")
    assert "img-src data:" in r_print.headers.get("Content-Security-Policy", "")


def test_sole_super_admin_guard_and_token_revocation(p12_ctx):
    client, plat_tok, em, _pw = p12_ctx
    hdr = {"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"}

    r_list = client.get("/api/platform/admins", headers=hdr)
    assert r_list.status_code == 200
    all_active = [a for a in r_list.json()["admins"] if a["is_active"]]
    others_to_restore = [a["id"] for a in all_active if a["email"] != em]
    try:
        for oid in others_to_restore:
            assert client.patch(f"/api/platform/admins/{oid}", headers=hdr, json={"is_active": False}).status_code == 200

        r_sole = client.get("/api/platform/admins", headers=hdr)
        admins = [a for a in r_sole.json()["admins"] if a["is_active"]]
        assert len(admins) == 1
        assert admins[0]["is_sole_active"] is True
        first_id = admins[0]["id"]

        assert client.patch(f"/api/platform/admins/{first_id}", headers=hdr, json={"is_active": False}).status_code == 409

        r_second = client.post(
            "/api/platform/admins",
            headers=hdr,
            json={"email": "co@platform.test", "full_name": "Co Founder", "password": "CoFounder#2026Strong!"},
        )
        assert r_second.status_code == 200, r_second.text
        second_id = r_second.json()["admin"]["id"]

        assert client.patch(f"/api/platform/admins/{first_id}", headers=hdr, json={"is_active": False}).status_code == 200
        assert client.get("/api/platform/admins", headers=hdr).status_code == 401

        r_co = client.post(
            "/api/faculty/login",
            headers={"host": PLATFORM_HOST},
            json={"email": "co@platform.test", "password": "CoFounder#2026Strong!"},
        )
        assert r_co.status_code == 200
        co_hdr = {"host": PLATFORM_HOST, "authorization": f"Bearer {r_co.json()['token']}"}
        assert client.patch(f"/api/platform/admins/{first_id}", headers=co_hdr, json={"is_active": True}).status_code == 200
        assert client.patch(f"/api/platform/admins/{second_id}", headers=co_hdr, json={"is_active": False}).status_code == 200
        for oid in others_to_restore:
            client.patch(f"/api/platform/admins/{oid}", headers=co_hdr, json={"is_active": True})
    finally:
        pass


def test_audit_super_admin_login_logout_and_sv_debounce(p12_ctx):
    client, plat_tok, em, pw = p12_ctx
    tid, _col_host, _admin_tok = _create_college_and_admin(client, plat_tok, "p12aud")
    hdr = {"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"}
    sv_hdr = {**hdr, "X-Support-Tenant-Id": tid}

    assert client.get("/api/faculty/dashboard", headers=sv_hdr).status_code == 200
    assert client.get("/api/faculty/students", headers=sv_hdr).status_code == 200
    assert client.get("/api/faculty/slots", headers=sv_hdr).status_code == 200
    assert client.get("/api/faculty/audit", headers=sv_hdr).status_code == 200

    aud = client.get("/api/platform/audit?limit=100", headers=hdr).json()["audit"]
    assert any(a["action"] == "SUPER_ADMIN_LOGIN" for a in aud)
    assert any(a["action"] == "FACULTY_LOGIN" and a["actor_role"] == "ADMIN" for a in aud)
    sv_rows = [a for a in aud if a["action"] == "SUPPORT_VIEW_READ" and a["support_view_tenant_id"] == tid]
    assert len(sv_rows) == 1

    r_health = client.get("/api/platform/health", headers=hdr)
    assert r_health.status_code == 200
    assert "redis" in r_health.json()
    assert isinstance(r_health.json()["dropped_events"], int)

    assert client.post("/api/faculty/logout", headers=hdr).status_code == 200
    r_relog = client.post(
        "/api/faculty/login",
        headers={"host": PLATFORM_HOST},
        json={"email": em, "password": pw},
    )
    assert r_relog.status_code == 200
    aud2 = client.get(
        "/api/platform/audit?limit=50",
        headers={"host": PLATFORM_HOST, "authorization": f"Bearer {r_relog.json()['token']}"},
    ).json()["audit"]
    assert any(a["action"] == "PLATFORM_ADMIN_LOGOUT" for a in aud2)


def test_import_export_sweep_key_checks(p12_ctx):
    client, plat_tok, _em, _pw = p12_ctx
    tid, col_host, admin_tok = _create_college_and_admin(client, plat_tok, "p12io")
    ahdr = {"host": col_host, "authorization": f"Bearer {admin_tok}"}
    phdr = {"host": PLATFORM_HOST, "authorization": f"Bearer {plat_tok}"}

    r_tpl = client.get("/api/faculty/students/template", headers=ahdr)
    assert r_tpl.status_code == 200
    tpl_wb = openpyxl.load_workbook(io.BytesIO(r_tpl.content))
    assert len(tpl_wb.sheetnames) >= 1

    csv_body = (
        "roll_number,full_name,year,section,email\n"
        "R101,First,FY,A,r101@p12.edu\n"
        "R101,Dup,FY,A,dup@p12.edu\n"
        "R102,=SUM(1+1),FY,A,r102@p12.edu\n"
    )
    r_up = client.post(
        "/api/faculty/students/upload",
        headers=ahdr,
        files={"file": ("students.csv", csv_body.encode("utf-8"), "text/csv")},
    )
    assert r_up.status_code == 200, r_up.text
    assert r_up.json().get("enrolled_count") == 2

    r_bad_ext = client.post(
        "/api/faculty/students/upload",
        headers=ahdr,
        files={"file": ("evil.exe", b"MZ", "application/octet-stream")},
    )
    assert r_bad_ext.status_code == 400

    r_exp = client.get("/api/faculty/students/export.csv", headers=ahdr)
    assert r_exp.status_code == 200
    assert r_exp.content.startswith(b"\xef\xbb\xbf")
    assert "'=SUM(1+1)" in r_exp.content.decode("utf-8-sig")

    r_dpdp = client.get("/api/faculty/students/R101/dpdp-export", headers=ahdr)
    assert r_dpdp.status_code == 200
    assert r_dpdp.json().get("profile", {}).get("roll_number") == "R101"

    assert client.get(f"/api/platform/tenants/{tid}/billing.csv", headers=phdr).status_code == 200

    r_slot = client.post(
        "/api/faculty/slots",
        headers=ahdr,
        json={
            "exam_lab_id": "LAB-IE-01",
            "exam_title": "IO Sweep",
            "subject_code": "CS101",
            "subject_name": "CS",
            "faculty_in_charge": "Alpha Admin",
            "entry_password": "ENTRY",
            "viva_password": "VIVA1",
            "finish_password": "FIN12",
            "duration_mins": 30,
            "require_agent": False,
        },
    )
    assert r_slot.status_code == 200, r_slot.text
    sid = r_slot.json()["slot"]["id"]

    r_bi = client.post(
        f"/api/faculty/slots/{sid}/candidates/bulk-import",
        headers=ahdr,
        json={"students": [{"roll_number": "R101", "full_name": "Student One", "password": "StuPass123!"}]},
    )
    assert r_bi.status_code == 200, r_bi.text

    r_spoof = client.put(
        f"/api/faculty/slots/{sid}/papers/SET_A",
        headers=ahdr,
        json={
            "title": "Bad PDF",
            "description": "d",
            "paper_mode": "pdf",
            "question_paper_pdf_b64": base64.b64encode(b"NOT_A_PDF_HEADER").decode(),
            "question_paper_pdf_name": "fake.pdf",
            "files": [{"file_path": "main.py", "file_content": "print(1)\n"}],
        },
    )
    assert r_spoof.status_code == 400

    r_ok_pdf = client.put(
        f"/api/faculty/slots/{sid}/papers/SET_A",
        headers=ahdr,
        json={
            "title": "OK PDF",
            "description": "d",
            "paper_mode": "pdf",
            "question_paper_pdf_b64": base64.b64encode(b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF").decode(),
            "question_paper_pdf_name": "ok.pdf",
            "files": [{"file_path": "main.py", "file_content": "print(1)\n"}],
        },
    )
    assert r_ok_pdf.status_code == 200, r_ok_pdf.text

    r_rcsv = client.get(f"/api/faculty/slots/{sid}/results.csv", headers=ahdr)
    assert r_rcsv.status_code == 200
    assert r_rcsv.content.startswith(b"\xef\xbb\xbf")

    r_xlsx = client.get(f"/api/faculty/slots/{sid}/results.xlsx", headers=ahdr)
    assert r_xlsx.status_code == 200
    wb = openpyxl.load_workbook(io.BytesIO(r_xlsx.content))
    assert len(wb.sheetnames) >= 1

    r_zip = client.get(f"/api/faculty/slots/{sid}/export.zip", headers=ahdr)
    assert r_zip.status_code == 200
    with zipfile.ZipFile(io.BytesIO(r_zip.content)) as zf:
        assert len(zf.namelist()) >= 1

    r_job = client.post(f"/api/faculty/slots/{sid}/export-job", headers=ahdr)
    assert r_job.status_code in (200, 202)
    jid = r_job.json()["job_id"]
    for _ in range(25):
        rj = client.get(f"/api/faculty/slots/{sid}/export-job/{jid}", headers=ahdr)
        if rj.json().get("status") in ("completed", "done", "ready"):
            break
    r_jdl = client.get(f"/api/faculty/slots/{sid}/export-job/{jid}/download", headers=ahdr)
    if r_jdl.status_code == 200:
        with zipfile.ZipFile(io.BytesIO(r_jdl.content)) as zf:
            assert len(zf.namelist()) >= 1

    r_ev_bad = client.post(
        "/api/faculty/verify-evidence",
        headers=ahdr,
        files={"file": ("bad.zip", b"not-a-zip", "application/zip")},
    )
    assert r_ev_bad.status_code in (400, 422) or (r_ev_bad.status_code == 200 and r_ev_bad.json().get("valid") is False)

    assert client.put(
        f"/api/platform/tenants/{tid}/branding",
        headers=phdr,
        json={"logo_url": "data:image/svg+xml;base64," + base64.b64encode(b"<svg/>").decode()},
    ).status_code == 400

    assert client.patch(
        "/api/faculty/profile",
        headers=ahdr,
        json={"profile_pic_b64": PNG_1X1},
    ).status_code == 403
