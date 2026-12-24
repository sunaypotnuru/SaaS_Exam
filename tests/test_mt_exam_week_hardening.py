"""Comprehensive exam-week hardening tests for Migration 003, GST invoices,
remaining entitlements (`web_preview`, `gpu_cuda`, `audio_proctoring`, `max_storage_mb`),
per-tenant noisy-neighbor caps, staged branding notices, observability metrics,
and per-tenant filesystem + SHA-256 backup archives.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tarfile
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))


def _plat_headers(client):
    import config as _cfg

    res = client.post(
        "/api/faculty/login",
        headers={"host": "admin.127.0.0.1.sslip.io"},
        json={"email": _cfg.PLATFORM_ADMIN_EMAIL, "password": _cfg.PLATFORM_ADMIN_PASSWORD},
    )
    assert res.status_code == 200, res.text
    return {"host": "admin.127.0.0.1.sslip.io", "Authorization": f"Bearer {res.json()['token']}"}


def _create_tenant_with_admin(client, plat_hdr, slug, email, pw="CollegeAdmin123!", **extra):
    t = client.post(
        "/api/platform/tenants",
        headers=plat_hdr,
        json={"slug": slug, "display_name": f"College {slug}", **extra},
    )
    assert t.status_code in (200, 201), t.text
    tid = t.json()["tenant"]["id"]
    a = client.post(
        f"/api/platform/tenants/{tid}/admins",
        headers=plat_hdr,
        json={"email": email, "full_name": f"Admin {slug}", "password": pw},
    )
    assert a.status_code in (200, 201), a.text
    tok = client.post(
        "/api/faculty/login",
        headers={"host": f"{slug}.localhost"},
        json={"email": email, "password": pw},
    )
    assert tok.status_code == 200, tok.text
    return tid, {"host": f"{slug}.localhost", "Authorization": f"Bearer {tok.json()['token']}"}


def test_gstin_mod36_check_digit_validation():
    from entitlements import compute_gstin_check_digit, is_valid_gstin_checksum

    assert compute_gstin_check_digit("27AAECA1234F1Z") == "6"
    assert is_valid_gstin_checksum("27AAECA1234F1Z6") is True
    assert is_valid_gstin_checksum("27AAECA1234F1Z5") is False
    assert is_valid_gstin_checksum("27ABCDE1234F1Z0") is True
    assert is_valid_gstin_checksum("29AAECA1234F1Z2") is True


def test_ai_ml_python_runtime_note_exposed(client, fac):
    plat_hdr = _plat_headers(client)
    cat = client.get("/api/platform/entitlements/catalog", headers=plat_hdr)
    assert cat.status_code == 200
    assert "ai_ml_python" in cat.json().get("runtime_notes", {})
    assert "coding_lab" in cat.json()["runtime_notes"]["ai_ml_python"]

    fe = client.get("/api/faculty/entitlements", headers=fac)
    assert fe.status_code == 200
    assert "ai_ml_python" in fe.json().get("runtime_notes", {})


def test_web_preview_and_gpu_cuda_entitlements_fail_closed(client, monkeypatch):
    monkeypatch.setattr("tenant_context.ALLOWED_BASE_DOMAINS", ["localhost"])
    monkeypatch.setattr("config.ALLOWED_BASE_DOMAINS", ["localhost"])
    plat_hdr = _plat_headers(client)
    slug = "ew-prev"
    tid, admin_hdr = _create_tenant_with_admin(
        client, plat_hdr, slug, "adm@ew-prev.test",
        preset="full_suite",
    )
    # Disable web_preview & gpu_cuda
    r_ent = client.put(
        f"/api/platform/tenants/{tid}/entitlements",
        headers=plat_hdr,
        json={"entitlements": {"web_preview": False, "gpu_cuda": False}},
    )
    assert r_ent.status_code == 200, r_ent.text

    stu = client.post(
        "/api/faculty/students",
        headers=admin_hdr,
        json={"roll_number": "EWPREV01", "full_name": "Prev Student", "year": "1st Year", "password": "pw-test"},
    )
    assert stu.status_code == 200, stu.text
    slot_r = client.post(
        "/api/faculty/slots",
        headers=admin_hdr,
        json={
            "exam_lab_id": "EW-PREV-01",
            "exam_title": "Preview/GPU Gate",
            "faculty_in_charge": "Dr. Gate",
            "target_year": "1st Year",
            "entry_password": "enter-1",
            "viva_password": "viva-1",
            "finish_password": "finish-1",
            "duration_mins": 30,
            "rolls": ["EWPREV01"],
        },
    )
    assert slot_r.status_code == 200, slot_r.text
    slot = slot_r.json()["slot"]
    assert client.post(f"/api/faculty/slots/{slot['id']}/launch", headers=admin_hdr).status_code == 200

    lr = client.post(
        "/api/student/login",
        headers={"host": f"{slug}.localhost"},
        json={
            "exam_lab_id": slot["exam_lab_id"],
            "roll_number": "EWPREV01",
            "password": "pw-test",
            "entry_password": "enter-1",
        },
    )
    assert lr.status_code == 200, lr.text
    sh = {"host": f"{slug}.localhost", "Authorization": f"Bearer {lr.json()['token']}"}
    assert client.post("/api/student/start", headers=sh).status_code == 200

    # HTML preview blocked with 403 MODULE_DISABLED
    r_html = client.post(
        "/api/student/run",
        headers=sh,
        json={"entry_file": "index.html", "files": [{"file_path": "index.html", "file_content": "<h1>hi</h1>"}]},
    )
    assert r_html.status_code == 403
    assert r_html.headers.get("x-module-disabled") == "web_preview"

    # CUDA ML import blocked with 403 MODULE_DISABLED
    r_gpu = client.post(
        "/api/student/run",
        headers=sh,
        json={"entry_file": "train.py", "files": [{"file_path": "train.py", "file_content": "import torch\nprint(1)\n"}]},
    )
    assert r_gpu.status_code == 403
    assert r_gpu.headers.get("x-module-disabled") == "gpu_cuda"


def test_mcq_only_college_with_sqlite_disabled_and_audio_suppressed(client, monkeypatch):
    monkeypatch.setattr("tenant_context.ALLOWED_BASE_DOMAINS", ["localhost"])
    monkeypatch.setattr("config.ALLOWED_BASE_DOMAINS", ["localhost"])
    plat_hdr = _plat_headers(client)
    slug = "ew-mcq"
    tid, admin_hdr = _create_tenant_with_admin(
        client, plat_hdr, slug, "adm@ew-mcq.test",
        preset="mcq_only",
    )
    assert client.post(
        "/api/faculty/students",
        headers=admin_hdr,
        json={"roll_number": "EWMCQ01", "full_name": "MCQ Stu", "year": "1st Year", "password": "pw-test"},
    ).status_code == 200

    slot_r = client.post(
        "/api/faculty/slots",
        headers=admin_hdr,
        json={
            "exam_lab_id": "EW-MCQ-01",
            "exam_title": "Pure MCQ",
            "exam_type": "MCQ",
            "faculty_in_charge": "Dr. M",
            "target_year": "1st Year",
            "entry_password": "enter-1",
            "finish_password": "finish-1",
            "duration_mins": 30,
            "num_sets": 1,
            "rolls": ["EWMCQ01"],
        },
    )
    assert slot_r.status_code == 200, slot_r.text
    slot = slot_r.json()["slot"]
    # Author 1 MCQ question so launch satisfies the non-empty MCQ paper rule
    pq = client.put(
        f"/api/faculty/slots/{slot['id']}/papers/SET_A",
        headers=admin_hdr,
        json={
            "title": "MCQ Set A",
            "description": "Pick one.",
            "questions": [
                {
                    "id": "q1",
                    "prompt": "2 + 2 = ?",
                    "options": ["3", "4", "5", "6"],
                    "correct_option": "B",
                    "marks": 1,
                }
            ],
        },
    )
    assert pq.status_code == 200, pq.text
    lr_launch = client.post(f"/api/faculty/slots/{slot['id']}/launch", headers=admin_hdr)
    assert lr_launch.status_code == 200, lr_launch.text

    lr = client.post(
        "/api/student/login",
        headers={"host": f"{slug}.localhost"},
        json={
            "exam_lab_id": slot["exam_lab_id"],
            "roll_number": "EWMCQ01",
            "password": "pw-test",
            "entry_password": "enter-1",
        },
    )
    assert lr.status_code == 200, lr.text
    sh = {"host": f"{slug}.localhost", "Authorization": f"Bearer {lr.json()['token']}"}
    assert client.post("/api/student/start", headers=sh).status_code == 200

    # Audio anomaly suppressed cleanly (zero penalty)
    t_res = client.post(
        "/api/student/telemetry",
        headers=sh,
        json={"event_type": "VOICE_DETECTED", "details": {"level": 0.9}},
    )
    assert t_res.status_code == 200, t_res.text
    body = t_res.json()
    assert body.get("suppressed") is True
    assert body.get("reason") == "audio_proctoring_disabled"
    assert body.get("violation_points", 0) == 0


def test_staged_branding_notice_when_modules_disabled(client, monkeypatch):
    monkeypatch.setattr("tenant_context.ALLOWED_BASE_DOMAINS", ["localhost"])
    monkeypatch.setattr("config.ALLOWED_BASE_DOMAINS", ["localhost"])
    plat_hdr = _plat_headers(client)
    slug = "ew-stage"
    tid, _ = _create_tenant_with_admin(client, plat_hdr, slug, "adm@ew-stage.test", preset="mcq_only")
    client.put(
        f"/api/platform/tenants/{tid}/entitlements",
        headers=plat_hdr,
        json={"entitlements": {"custom_branding": False, "custom_login_bg": False}},
    )
    res = client.put(
        f"/api/platform/tenants/{tid}/branding",
        headers=plat_hdr,
        json={"login_bg_mode": "color", "login_bg_color": "#112233", "theme_colors": {"primary": "#224466"}},
    )
    assert res.status_code == 200, res.text
    b = res.json()
    assert "staged_notice" in b
    assert "custom_branding" in b["staged_hidden_modules"]
    assert "custom_login_bg" in b["staged_hidden_modules"]
    assert b["login_bg_mode"] == "color"
    assert b["theme_colors"] == {"primary": "#224466"}
    pub = client.get("/api/public/branding", headers={"Host": f"{slug}.localhost"})
    assert pub.status_code == 200, pub.text
    pb = pub.json()
    assert pb["login_bg_mode"] == "default"
    assert pb["theme_colors"] == {}


def test_per_tenant_noisy_neighbor_caps_isolate_tenants():
    import polyglot_sandbox as ps

    assert ps.try_acquire_tenant_run("tenant-cap-a", limit=1) is True
    assert ps.try_acquire_tenant_run("tenant-cap-a", limit=1) is False
    # Tenant B is completely unaffected!
    assert ps.try_acquire_tenant_run("tenant-cap-b", limit=1) is True
    ps.release_tenant_run("tenant-cap-a")
    ps.release_tenant_run("tenant-cap-b")

    assert ps.try_acquire_tenant_interactive("tenant-cap-a", limit=1) is True
    assert ps.try_acquire_tenant_interactive("tenant-cap-a", limit=1) is False
    assert ps.try_acquire_tenant_interactive("tenant-cap-b", limit=1) is True
    ps.release_tenant_interactive("tenant-cap-a")
    ps.release_tenant_interactive("tenant-cap-b")


def test_gst_invoice_lifecycle_split_immutability_and_idor(client, monkeypatch):
    import database as _db
    import invoice_service as _inv

    monkeypatch.setattr("tenant_context.ALLOWED_BASE_DOMAINS", ["localhost"])
    monkeypatch.setattr("config.ALLOWED_BASE_DOMAINS", ["localhost"])
    plat_hdr = _plat_headers(client)

    # Exact integer paise math: intra-state CGST+SGST vs inter-state IGST
    intra = _inv.compute_gst_split(10001, 1800, "27", "27")
    assert intra["cgst_paise"] + intra["sgst_paise"] == intra["gst_amount_paise"]
    assert intra["igst_paise"] == 0
    inter = _inv.compute_gst_split(10001, 1800, "27", "29")
    assert inter["cgst_paise"] == 0 and inter["sgst_paise"] == 0
    assert inter["igst_paise"] == inter["gst_amount_paise"]

    tid_a, hdr_a = _create_tenant_with_admin(
        client, plat_hdr, "ew-inva", "adm@ew-inva.test",
        legal_name="<script>alert(1)</script> Alpha Univ",
        gstin="27AAECA1234F1Z6",
        state_code="27",
    )
    tid_b, hdr_b = _create_tenant_with_admin(
        client, plat_hdr, "ew-invb", "adm@ew-invb.test",
        legal_name="Beta Univ",
        gstin="29AAECA1234F1Z2",
        state_code="29",
    )
    # Create draft invoice for A
    assert client.post(
        f"/api/platform/tenants/{tid_a}/invoices",
        headers=plat_hdr,
        json={"semester_code": "2026-ODD", "financial_year": "2026-27"},
    ).status_code == 400
    _db.repo.insert("semester_billing_ledger", {
        "id": f"led-ew-{tid_a}",
        "tenant_id": tid_a,
        "semester_code": "2026-ODD",
        "student_id": f"stu-ew-{tid_a}",
        "roll_number_snapshot": "EW001",
        "first_slot_id": "slot-ew",
        "unit_price_paise": 10000,
        "gst_rate_bps": 1800,
    })
    cr = client.post(
        f"/api/platform/tenants/{tid_a}/invoices",
        headers=plat_hdr,
        json={"semester_code": "2026-ODD", "financial_year": "2026-27"},
    )
    assert cr.status_code == 201, cr.text
    inv = cr.json()["invoice"]
    assert inv["invoice_number"].startswith("EP/2026-27/")
    assert inv["status"] == "DRAFT"

    # Issue -> Mark Paid -> Void blocked fields test
    iss = client.post(f"/api/platform/invoices/{inv['id']}/issue", headers=plat_hdr)
    assert iss.status_code == 200 and iss.json()["invoice"]["status"] == "ISSUED"

    # DB trigger blocks DELETE and financial field tampering once ISSUED
    with pytest.raises(Exception):
        _db.repo.delete("tenant_invoices", {"id": inv["id"], "tenant_id": tid_a})
    with pytest.raises(Exception):
        _db.repo.update(
            "tenant_invoices",
            {"total_amount_paise": 999999},
            {"id": inv["id"], "tenant_id": tid_a},
        )

    paid = client.post(
        f"/api/platform/invoices/{inv['id']}/mark-paid",
        headers=plat_hdr,
        json={"payment_reference": "UTR12345"},
    )
    assert paid.status_code == 200 and paid.json()["invoice"]["status"] == "PAID"

    # College A can read/print own invoice (XSS escaped!); College B gets 404 (IDOR blocked)
    la = client.get("/api/faculty/billing/invoices", headers=hdr_a)
    assert la.status_code == 200 and any(x["id"] == inv["id"] for x in la.json()["invoices"])
    pa = client.get(f"/api/faculty/billing/invoices/{inv['id']}/print", headers=hdr_a)
    assert pa.status_code == 200
    assert "<script>alert(1)</script>" not in pa.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in pa.text
    pb = client.get(f"/api/faculty/billing/invoices/{inv['id']}/print", headers=hdr_b)
    assert pb.status_code == 404


def test_platform_metrics_has_zero_pii(client):
    plat_hdr = _plat_headers(client)
    res = client.get("/api/platform/metrics", headers=plat_hdr)
    assert res.status_code == 200, res.text
    body = res.json()
    assert "http" in body and "websockets" in body and "tenants" in body
    raw = json.dumps(body).lower()
    assert "password" not in raw and "secret" not in raw and "@" not in raw


def test_backup_tenant_archive_and_verify_tamper_detection(tmp_path):
    import backup_exam_data as bk

    sq = tmp_path / "exam.sqlite3"
    conn = sqlite3.connect(str(sq))
    conn.execute("CREATE TABLE tenants (id TEXT PRIMARY KEY, slug TEXT, display_name TEXT)")
    conn.execute("INSERT INTO tenants VALUES ('t-bk-1', 'bkcol', 'Backup College')")
    conn.commit()
    conn.close()

    data_dir = tmp_path / "data"
    for rel, content in [
        ("workspaces/t-bk-1/slot1/R1/main.py", "print('ok')"),
        ("snapshots/t-bk-1/slot1/R1/R1.jpg", "fakejpg"),
        (".manifests/t-bk-1/slot1/R1.json", "[]"),
    ]:
        p = data_dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    out_json = tmp_path / "bk.json"
    out_tgz = tmp_path / "bk.tar.gz"
    assert bk.export_tenant_logical(sq, "bkcol", out_json, data_dir=data_dir, archive_out=out_tgz) is True
    ok, msg = bk.verify_tenant_archive(out_tgz)
    assert ok is True, msg
    assert "4 file(s)" in msg

    # Tamper with one file inside a copy and verify checksum detection fails
    tampered = tmp_path / "tampered.tar.gz"
    with tarfile.open(str(out_tgz), "r:gz") as src, tarfile.open(str(tampered), "w:gz") as dst:
        for m in src.getmembers():
            data = src.extractfile(m).read()
            if m.name.endswith("main.py"):
                data = b"print('tampered')"
            import io as _io
            ti = tarfile.TarInfo(name=m.name)
            ti.size = len(data)
            dst.addfile(ti, _io.BytesIO(data))
    ok2, msg2 = bk.verify_tenant_archive(tampered)
    assert ok2 is False
    assert "SHA-256 mismatch" in msg2


def test_max_storage_mb_quota_enforced_on_branding(client, monkeypatch):
    monkeypatch.setattr("tenant_context.ALLOWED_BASE_DOMAINS", ["localhost"])
    monkeypatch.setattr("config.ALLOWED_BASE_DOMAINS", ["localhost"])
    plat_hdr = _plat_headers(client)
    tid, _ = _create_tenant_with_admin(
        client, plat_hdr, "ew-stor", "adm@ew-stor.test",
        max_storage_mb=1,
    )
    # 1.2 MB valid-looking PNG data URL base64 exceeds 1 MB max_storage_mb quota
    import base64
    big_png = b"\x89PNG\r\n\x1a\n" + (b"\x00" * (950 * 1024))
    data_url = "data:image/png;base64," + base64.b64encode(big_png).decode("ascii")
    res = client.put(
        f"/api/platform/tenants/{tid}/branding",
        headers=plat_hdr,
        json={"logo_url": data_url},
    )
    assert res.status_code == 413, res.text
    assert "storage quota exceeded" in res.text.lower()


def test_snapshot_dir_permissions_posix(tmp_path):
    if os.name == "nt":
        pytest.skip("POSIX permission bits checked on Linux container run")
    from snapshot_manager import SnapshotManager

    sm = SnapshotManager()
    sm.snapshots_dir = tmp_path
    cdir = sm.get_snapshot_dir("slot1", "R1", create=True, tenant_id="t-perm-1")
    assert (os.stat(tmp_path).st_mode & 0o777) == 0o700
    assert (os.stat(tmp_path / "t-perm-1").st_mode & 0o777) == 0o700
    assert (os.stat(tmp_path / "t-perm-1" / "slot1").st_mode & 0o777) == 0o700
    assert (os.stat(cdir).st_mode & 0o777) == 0o700
